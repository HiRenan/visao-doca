"""Amostras por PTS, com conferência dos tempos efetivamente decodificados."""

from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from pathlib import Path
import re
import shutil
import subprocess

from . import ErroProcessamento
from .geometria import Transformacao
from .video import Faixa


@dataclass
class Amostras:
    faixa: Faixa
    pts: list[int]
    filtro: str = ""

    def candidatos(self) -> list[int]:
        if self.filtro:
            return self.pts
        # Sem seleção de períodos no FFmpeg, receba o intervalo contínuo.
        todos = self.faixa.pts
        return todos[bisect_left(todos, self.pts[0]):bisect_right(todos, self.pts[-1])]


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

    # O filtro usa ponto flutuante de 53 bits. Reserve um bit de margem
    # para a divisão não arredondar até o próximo período.
    if max(a, pts[-1] * a, b, divisor) >= 2**52:
        return Amostras(faixa, pts)

    def periodo(t):
        return f"floor((({t}-({faixa.inicio}))*{a}-{b})/{divisor})"

    filtro = f"if(isnan(prev_selected_pts),1,gt({periodo('pts')},{periodo('prev_selected_pts')}))"
    return Amostras(faixa, pts, filtro)


ETAPA = re.compile(rb"^\[showinfo@(fonte|amostra) @ [^]]+\] (.*)")
QUADRO = re.compile(rb"n:\s*\d+ pts:\s*(-?\d+) .*?fmt:(\S+) .*? s:(\d+)x(\d+)")
ERRO_PTS = "Os PTS decodificados não correspondem aos da faixa original."


def conferir_decodificacao(processo, faixa, candidatos, tamanho):
    """Leia somente os dados técnicos de showinfo, sem salvar ou exibir o diagnóstico."""
    formato = None
    ultimo = candidatos[-1]
    contagens = {b"fonte": 0, b"amostra": 0}
    esperados = {b"fonte": faixa.pts, b"amostra": candidatos}
    bases = set()
    try:
        for linha in processo.stderr:
            trecho = ETAPA.match(linha)
            if not trecho:
                continue
            etapa, info = trecho.groups()
            if info.startswith(b"config in time_base:"):
                if not info.startswith(f"config in time_base: 1/{faixa.escala},".encode()):
                    raise ErroProcessamento(ERRO_PTS)
                bases.add(etapa)
            if not info.startswith(b"n:"):
                continue
            dados = QUADRO.match(info)
            if not dados:
                raise ErroProcessamento("Falha ao conferir os quadros com showinfo do FFmpeg.")
            tempo, pixel, largura, altura = dados.groups()
            pts = int(tempo) - faixa.inicio
            dimensoes = int(largura), int(altura)
            if etapa == b"fonte":
                if pts > ultimo:
                    continue
                if dimensoes != faixa.quadro:
                    raise ErroProcessamento("As dimensões mudaram. Use um vídeo com resolução constante.")
                if formato is not None and pixel != formato:
                    raise ErroProcessamento("O formato de pixels mudou. Use um vídeo com formato constante.")
                formato = pixel
            elif dimensoes != tamanho or pixel != b"rgb24":
                raise ErroProcessamento("As dimensões ou o formato de pixels da amostra RGB divergiram.")
            i = contagens[etapa]
            if i >= len(esperados[etapa]) or esperados[etapa][i] != pts:
                raise ErroProcessamento(ERRO_PTS)
            contagens[etapa] += 1
        # Se o novo quadro for menor que o recorte, a reconfiguração pode
        # falhar antes que showinfo consiga descrever esse quadro.
        if len(bases) != 2 or contagens[b"fonte"] != bisect_right(faixa.pts, ultimo):
            raise ErroProcessamento(
                "O FFmpeg não confirmou os PTS até a última amostra. Confira se as dimensões "
                "e o formato de pixels são constantes e se o FFmpeg oferece showinfo."
            )
        if contagens[b"amostra"] != len(candidatos):
            raise ErroProcessamento(ERRO_PTS)
    except Exception:
        # Libere o leitor de RGB mesmo se o filtro parar antes da primeira amostra.
        processo.kill()
        raise


def quadros_rgb(entrada: Path, t: Transformacao, amostras: Amostras):
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise ErroProcessamento("ffmpeg ausente no PATH. Execute python -m visao_doca verificar.")
    x, y, direita, base = t.recorte
    largura, altura = t.tamanho
    faixa = amostras.faixa
    candidatos = amostras.candidatos()
    primeiro = faixa.inicio + amostras.pts[0]
    ultimo = faixa.inicio + amostras.pts[-1]
    selecao = f"between(pts,{primeiro},{ultimo})"
    if amostras.filtro:
        selecao += "*" + amostras.filtro
    filtros = (
        f"showinfo@fonte=checksum=0,select='{selecao}',"
        f"crop={direita-x}:{base-y}:{x}:{y}:exact=1,scale={largura}:{altura}:flags=bilinear,"
        "format=rgb24,showinfo@amostra=checksum=0"
    )
    # Preserve os PTS absolutos mesmo se o FFmpeg recriar a cadeia de filtros.
    comando = [
        ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-v", "info", "-copyts",
        "-xerror", "-err_detect", "explode",
        "-protocol_whitelist", "file", "-f", "mov", "-noautorotate", "-i", str(entrada),
        "-map", "0:V:0", "-vf", filtros, "-frames:v", str(len(candidatos)),
        "-fps_mode", "passthrough", "-enc_time_base:v", "demux",
        "-c:v", "rawvideo", "-pix_fmt", "rgb24", "-threads:v", "1",
        "-f", "rawvideo", "pipe:1",
    ]
    falha = "Falha ao decodificar as amostras. Confira o MP4 e o FFmpeg."
    try:
        processo = subprocess.Popen(
            comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
    except OSError:
        raise ErroProcessamento("Falha ao iniciar ffmpeg. Confira a instalação.") from None
    # Drenar os dois canais em paralelo evita que um deles bloqueie o FFmpeg.
    with processo, ThreadPoolExecutor(max_workers=1) as executor:
        conferencia = executor.submit(conferir_decodificacao, processo, faixa, candidatos, t.tamanho)
        try:
            tamanho = largura * altura * 3
            alvos = iter(amostras.pts)
            proximo = next(alvos)
            for pts in candidatos:
                quadro = processo.stdout.read(tamanho)
                if len(quadro) != tamanho:
                    break
                if pts == proximo:
                    yield pts, quadro
                    proximo = next(alvos, None)
            if processo.stdout.read(1):
                raise ErroProcessamento(falha)
            codigo = processo.wait()
            conferencia.result()
            if codigo or proximo is not None:
                raise ErroProcessamento(falha)
        finally:
            if processo.poll() is None:
                processo.kill()
