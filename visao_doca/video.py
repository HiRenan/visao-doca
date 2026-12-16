"""Tempos de apresentação e cópia de conferência em CPU."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
import json
from pathlib import Path
import shutil
import subprocess

from . import ErroProcessamento


@dataclass
class Faixa:
    # Todos os tempos estão em passos de 1/escala segundo.
    escala: int
    inicio: int
    pts: list[int]
    duracao: int
    quadro: tuple[int, int] = (0, 0)


def executar(nome: str, argumentos: list[str], falha: str) -> bytes:
    executavel = shutil.which(nome)
    if executavel is None:
        raise ErroProcessamento(f"{nome} ausente no PATH. Execute python -m visao_doca verificar.")
    try:
        processo = subprocess.run(
            [executavel, "-v", "error", *argumentos],
            stdin=subprocess.DEVNULL, capture_output=True,
        )
    except OSError:
        raise ErroProcessamento(f"Falha ao iniciar {nome}. Confira a instalação e as permissões.") from None
    # FFprobe pode encerrar com código zero mesmo após ler um pacote truncado.
    if processo.returncode or (nome == "ffprobe" and processo.stderr):
        raise ErroProcessamento(falha)
    return processo.stdout


def tempos(faixa: dict, pacotes: list[dict]) -> Faixa:
    base = Fraction(faixa["time_base"])
    if base.numerator != 1 or not pacotes:
        raise ValueError
    if int(faixa.get("nb_frames", len(pacotes))) != len(pacotes):
        raise ErroProcessamento("Contagem de quadros incompleta. Confira a integridade do MP4.")

    # Em MP4, a ordem dos pacotes pode ser de decodificação. Ignore os
    # descartados pela lista de edição e ordene pelos tempos de apresentação.
    visiveis = [p for p in pacotes if "D" not in p["flags"]]
    if not visiveis or any("C" in p["flags"] for p in visiveis):
        raise ValueError
    visiveis.sort(key=lambda p: p["pts"])
    inicio = visiveis[0]["pts"]
    pts = [p["pts"] - inicio for p in visiveis]
    if any(a >= b for a, b in pairwise(pts)):
        raise ValueError

    ultimo = pts[-1]
    fim = faixa.get("duration_ts", 0)
    if fim:
        fim += faixa.get("start_pts", inicio) - inicio
    duracao_final = visiveis[-1].get("duration", 0)
    # Com quadros B, a duração do pacote pode se referir à ordem de
    # decodificação. O fim da faixa tem precedência se cobrir o último PTS.
    if not faixa["has_b_frames"] and duracao_final > 0:
        if fim and abs(fim - ultimo - duracao_final) > 1:
            raise ValueError
        fim = ultimo + duracao_final
    elif fim <= ultimo:
        fim = ultimo + duracao_final
    if fim <= ultimo:
        raise ValueError
    return Faixa(base.denominator, inicio, pts, fim, (faixa.get("width", 0), faixa.get("height", 0)))


def inspecionar(arquivo: Path) -> Faixa:
    # Ler os índices e pacotes evita uma segunda decodificação de todo o vídeo.
    saida = executar("ffprobe", [
        "-protocol_whitelist", "file", "-f", "mov", "-select_streams", "V:0",
        "-show_entries", "stream=codec_name,width,height,time_base,start_pts,duration_ts,nb_frames,has_b_frames"
        ":packet=pts,duration,flags",
        "-of", "json=compact=1", str(arquivo),
    ], "Falha ao ler o MP4. Confira o formato e a integridade do arquivo.")
    try:
        dados = json.loads(saida)
        if not dados["streams"]:
            raise ErroProcessamento("O arquivo não contém faixa de vídeo. Use MP4 H.264 ou HEVC.")
        faixa = dados["streams"][0]
        if faixa["codec_name"] not in ("h264", "hevc"):
            raise ErroProcessamento("Codec de vídeo incompatível. Use MP4 H.264 ou HEVC.")
        return tempos(faixa, dados["packets"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        raise ErroProcessamento("Tempos de vídeo inválidos ou incompletos. Confira o MP4.") from None


ESTILO = "fontcolor=white:box=1:boxcolor=black:boxborderw=3:x=w/40"
TAMANHO_RELOGIO = "min(52,min(w/10,h/8))"
FILTRO = (
    "setpts=PTS-STARTPTS,pad=ceil(iw/2)*2:ceil(ih/2)*2,"
    r"drawtext=text='%{pts\:hms}':"
    f"fontsize='{TAMANHO_RELOGIO}':{ESTILO}:y=h/20,"
    "drawtext=text='Sem análise visual':fontsize='min(32,min(w/13,h/10))':"
    f"{ESTILO}:y='h/20+{TAMANHO_RELOGIO}+8'"
)


def codificacao(fonte, destino, video_id):
    escala = str(fonte.escala)
    ultimo = fonte.pts[-1]
    # Sem reordenação, o MP4 usa a diferença entre PTS consecutivos.
    # Para o último quadro não há PTS seguinte e o encoder pode estimar errado.
    duracao = rf"setts=duration=if(eq(PTS\,{ultimo})\,{fonte.duracao - ultimo}\,DURATION)"
    return [
        "-map_metadata", "-1", "-map_metadata:s:v", "-1",
        "-map_chapters", "-1", "-metadata", f"title={video_id}",
        "-fps_mode", "passthrough", "-enc_time_base:v", f"1:{escala}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "18",
        "-bf", "0", "-bsf:v", duracao,
        "-video_track_timescale", escala, "-movie_timescale", escala, str(destino),
    ]


def conferir_copia(fonte, destino):
    copia = inspecionar(destino)
    if (
        copia.inicio != 0
        or copia.escala != fonte.escala
        or copia.pts != fonte.pts
        or abs(copia.duracao - fonte.duracao) > 1
    ):
        raise ErroProcessamento("A cópia não preservou os quadros ou a duração do vídeo.")


def gerar_video(origem: Path, destino: Path, video_id: str) -> float:
    fonte = inspecionar(origem)
    executar("ffmpeg", [
        "-nostdin", "-n", "-xerror", "-err_detect", "explode",
        "-protocol_whitelist", "file", "-f", "mov", "-i", str(origem),
        "-map", "0:V:0", "-vf", FILTRO, *codificacao(fonte, destino, video_id),
    ], "Falha ao decodificar ou gravar o vídeo. Confira o MP4, o espaço livre e o suporte "
       "do FFmpeg a drawtext e libx264.")
    conferir_copia(fonte, destino)
    return fonte.duracao / fonte.escala


def anotar(origem, destino, fonte, video_id, tamanho, camadas):
    """Sobreponha uma camada RGBA por quadro sem converter a fonte em taxa fixa."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ErroProcessamento("ffmpeg ausente no PATH. Execute python -m visao_doca verificar.")
    largura, altura = tamanho
    # Na janela [N*D, (N+1)*D) só existe a camada N e um quadro da fonte.
    # overlay mantém o PTS desse quadro. Remova o deslocamento antes de codificar.
    d = fonte.duracao
    if d * len(fonte.pts) >= 2**53:
        raise ErroProcessamento("A escala e a duração excedem a precisão da composição do vídeo.")
    filtro = (
        f"[0:V:0]setpts=PTS-STARTPTS+N*{d},pad={largura}:{altura}[base];"
        f"[1:v]settb=1/{fonte.escala},setpts=N*{d}[camada];"
        f"[base][camada]overlay,setpts=PTS-N*{d}[video]"
    )
    comando = [
        ffmpeg, "-v", "error", "-nostdin", "-n", "-xerror", "-err_detect", "explode",
        # Preserve os pixels calibrados e impeça o player de girar a composição.
        "-protocol_whitelist", "file", "-f", "mov", "-noautorotate",
        "-display_rotation:V:0", "0", "-i", str(origem),
        "-f", "rawvideo", "-pixel_format", "rgba", "-video_size", f"{largura}x{altura}",
        "-framerate", "1", "-i", "pipe:0", "-filter_complex", filtro,
        "-map", "[video]", *codificacao(fonte, destino, video_id),
    ]
    falha = ("Falha ao compor o MP4 anotado. Confira o vídeo, o espaço livre e o suporte "
             "do FFmpeg a display_rotation e overlay.")
    try:
        with subprocess.Popen(comando, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as processo:
            try:
                for _, camada in zip(fonte.pts, camadas, strict=True):
                    if len(camada) != largura * altura * 4:
                        raise ErroProcessamento("Tamanho inesperado da camada de anotação.")
                    processo.stdin.write(camada)
                processo.stdin.close()
                if processo.wait():
                    raise ErroProcessamento(falha)
            finally:
                if processo.poll() is None:
                    processo.kill()
    except (OSError, ValueError):
        raise ErroProcessamento(falha) from None
    conferir_copia(fonte, destino)
