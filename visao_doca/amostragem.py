"""Amostras por PTS, com conferência dos tempos efetivamente decodificados."""

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryFile

from . import ErroProcessamento
from .geometria import Transformacao
from .video import Faixa


@dataclass
class Amostras:
    escala: int
    pts: list[int]
    filtro: str


def amostrar(faixa: Faixa, hz: float, inicio: float, fim: float | None) -> Amostras:
    if not isfinite(hz) or hz <= 0:
        raise ErroProcessamento("Informe uma frequência --hz positiva e finita.")
    if not isfinite(inicio) or (fim is not None and not isfinite(fim)):
        raise ErroProcessamento("Informe segundos finitos em --inicio e --fim.")
    escala = faixa.escala
    primeiro = Fraction(str(inicio)) * escala
    limite = faixa.duracao if fim is None else Fraction(str(fim)) * escala
    if not 0 <= primeiro < limite <= faixa.duracao:
        raise ErroProcessamento("Use 0 <= início < fim <= duração do vídeo.")

    # O primeiro quadro de cada período atende também aos alvos vencidos na lacuna.
    # Compare antes de arredondar, inclusive quando o início cai entre dois PTS.
    taxa = Fraction(str(hz)) / escala
    a = primeiro.denominator * taxa.numerator
    b = primeiro.numerator * taxa.numerator
    divisor = primeiro.denominator * taxa.denominator
    pts = []
    anterior = -1
    for p in faixa.pts:
        if primeiro <= p < limite:
            indice = (p * a - b) // divisor
            if indice != anterior:
                pts.append(p)
                anterior = indice
    if not pts:
        raise ErroProcessamento("O intervalo não contém quadros. Confira --inicio e --fim.")

    # Filtrar antes de transferir RGB reduz o tráfego entre FFmpeg e Python.
    def periodo(t):
        return f"floor(({t}*{a}-{b})/{divisor})"

    filtro = (
        f"select='between(pts,{pts[0]},{pts[-1]})*"
        f"if(isnan(prev_selected_pts),1,gt({periodo('pts')},{periodo('prev_selected_pts')}))'"
    )
    return Amostras(escala, pts, filtro)


def conferir_pts(registro, amostras):
    registro.seek(0)
    base = f"#tb 0: 1/{amostras.escala}".encode()
    base_correta = False
    pts = []
    for linha in registro:
        if linha.startswith(b"#"):
            if linha.strip() == base:
                base_correta = True
        else:
            try:
                pts.append(int(linha.split(b",")[2]))
            except (IndexError, ValueError):
                raise ErroProcessamento("Falha ao decodificar os quadros do MP4.") from None
    if not base_correta or pts != amostras.pts:
        raise ErroProcessamento("Os PTS decodificados não correspondem às amostras selecionadas.")


def quadros_rgb(entrada: Path, t: Transformacao, amostras: Amostras):
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise ErroProcessamento("ffmpeg ausente no PATH. Execute python -m visao_doca verificar.")
    x, y, direita, base = t.recorte
    largura, altura = t.tamanho
    filtros = (
        f"setpts=PTS-STARTPTS,{amostras.filtro},"
        f"crop={direita-x}:{base-y}:{x}:{y}:exact=1,scale={largura}:{altura}:flags=bilinear"
    )
    # A mesma saída alimenta o leitor RGB e um índice temporário dos PTS.
    # framecrc usa o segundo descritor. Uma mensagem de erro também invalida o índice.
    comando = [
        ffmpeg, "-nostdin", "-v", "error", "-xerror", "-err_detect", "explode",
        "-protocol_whitelist", "file", "-f", "mov", "-noautorotate", "-i", str(entrada),
        "-map", "0:V:0", "-vf", filtros, "-frames:v", str(len(amostras.pts)),
        "-fps_mode", "passthrough", "-enc_time_base:v", "demux",
        "-c:v", "rawvideo", "-pix_fmt", "rgb24", "-threads:v", "1",
        "-f", "tee", "[f=rawvideo]pipe:1|[f=framecrc]pipe:2",
    ]
    falha = "Falha ao decodificar as amostras. Confira o MP4 e o FFmpeg."
    with TemporaryFile() as registro:
        try:
            processo = subprocess.Popen(
                comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=registro,
            )
        except OSError:
            raise ErroProcessamento("Falha ao iniciar ffmpeg. Confira a instalação.") from None
        with processo:
            try:
                tamanho = largura * altura * 3
                for pts in amostras.pts:
                    quadro = processo.stdout.read(tamanho)
                    if len(quadro) != tamanho:
                        raise ErroProcessamento(falha)
                    yield pts, quadro
                if processo.stdout.read(1) or processo.wait():
                    raise ErroProcessamento(falha)
                conferir_pts(registro, amostras)
            finally:
                if processo.poll() is None:
                    processo.kill()
