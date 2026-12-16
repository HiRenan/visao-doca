import argparse
import shutil
import subprocess
import sys

from . import ErroProcessamento
from .processamento import processar


FERRAMENTAS = ("ffmpeg", "ffprobe")
LIMITE_SEGUNDOS = 5
AJUDA = """Uso
  python -m visao_doca verificar         Verifica as versões de FFmpeg e FFprobe no PATH.
  python -m visao_doca processar --help  Explica como gerar o vídeo e o JSON sincronizados.
  python -m visao_doca projetar --help   Confere os contornos da calibração em PNG.
  python -m visao_doca observar --help   Observa pessoas localmente com YOLOX-S em CPU.
  python -m visao_doca --help            Exibe esta ajuda (também aceita -h)."""

AJUDA_PROCESSAR = """Uso
  python -m visao_doca processar ENTRADA --camera ID --config ARQUIVO --saida PASTA
    [--modelo PESO.onnx]

  ENTRADA     Arquivo MP4 local com vídeo H.264 ou HEVC.
  --camera    Identificador da câmera na configuração.
  --config    JSON local em UTF-8, por exemplo {"cameras":{"cam-1":["d1","d2"]}}.
  --saida     Pasta nova para video.mp4 e resultado.json em um diretório existente.
  --modelo    Ativa a análise com YOLOX-S local verificado por SHA-256.
              Requer calibração em --config, NumPy, ONNX Runtime e Pillow.

A cópia em CPU tem relógio e não tem áudio. Sem --modelo, não há análise visual."""

AJUDA_PROJETAR = """Uso
  python -m visao_doca projetar ENTRADA --camera ID --config ARQUIVO --saida NOVO.png
    [--recorte X0 Y0 X1 Y1]

Projeta as áreas calibradas no primeiro quadro de um MP4 local. Requer Pillow.
Use frações do quadro original no recorte. Por padrão usa a área útil."""

AJUDA_OBSERVAR = """Uso
  python -m visao_doca observar ENTRADA --camera ID --config ARQUIVO --modelo PESO
    --saida ARQUIVO.jsonl [--recorte X0 Y0 X1 Y1] [--hz HZ] [--inicio S] [--fim S]
    [--confianca VALOR] [--iou VALOR] [--reutilizar]

Observa um MP4 local com YOLOX-S do OpenCV Zoo em CPU. Requer NumPy e ONNX Runtime.
  --modelo       Caminho local do ONNX conferido por SHA-256.
  --recorte      Frações do quadro original. Por padrão usa a área útil calibrada.
  --hz           Amostras por segundo (padrão 2).
  --inicio       Início incluído em segundos desde o primeiro quadro (padrão 0).
  --fim          Fim excluído em segundos (padrão até o fim do arquivo).
  --confianca    Escore mínimo de pessoa (padrão 0.3).
  --iou          Sobreposição máxima entre caixas (padrão 0.45).
  --reutilizar   Confere o JSONL existente em --saida sem executar inferência.

Gera apenas observações locais em arquivo novo, sem alertas ou rastreamento."""


def comando_visual(comando: str, argumentos: list[str]) -> int:
    ajuda = AJUDA_PROJETAR if comando == "projetar" else AJUDA_OBSERVAR
    if argumentos in (["-h"], ["--help"]):
        print(ajuda)
        return 0

    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("entrada")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--saida", required=True)
    parser.add_argument("--recorte", type=float, nargs=4)
    if comando == "observar":
        parser.add_argument("--modelo", required=True)
        parser.add_argument("--hz", type=float, default=2.0)
        parser.add_argument("--inicio", type=float, default=0.0)
        parser.add_argument("--fim", type=float)
        parser.add_argument("--confianca", type=float, default=0.3)
        parser.add_argument("--iou", type=float, default=0.45)
        parser.add_argument("--reutilizar", action="store_true")
    try:
        opcoes = parser.parse_args(argumentos)
    except argparse.ArgumentError:
        print(ajuda, file=sys.stderr)
        return 2

    from .observacao import etapa_visual

    try:
        print(etapa_visual(comando, opcoes))
    except ErroProcessamento as erro:
        print(f"Erro ao {comando}. {erro}", file=sys.stderr)
        return 1
    return 0


def comando_processar(argumentos: list[str]) -> int:
    if argumentos in (["-h"], ["--help"]):
        print(AJUDA_PROCESSAR)
        return 0

    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("entrada")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--saida", required=True)
    parser.add_argument("--modelo")
    try:
        opcoes = parser.parse_args(argumentos)
    except argparse.ArgumentError:
        print(AJUDA_PROCESSAR, file=sys.stderr)
        return 2

    try:
        video_id = processar(opcoes.entrada, opcoes.camera, opcoes.config, opcoes.saida,
                             modelo=opcoes.modelo)
    except ErroProcessamento as erro:
        print(f"Erro ao processar o vídeo. {erro}", file=sys.stderr)
        return 1
    modo = "sem" if opcoes.modelo is None else "com"
    print(f"Vídeo e JSON gerados {modo} análise visual. Identificador {video_id}.")
    return 0


def consultar_versao(nome: str) -> tuple[bool, str]:
    executavel = shutil.which(nome)
    if executavel is None:
        return False, "ausente no PATH. Instale o FFmpeg e inclua a pasta dos executáveis no PATH."

    try:
        resultado = subprocess.run(
            [executavel, "-version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=LIMITE_SEGUNDOS,
        )
    except subprocess.TimeoutExpired:
        return False, (
            f"excedeu o limite de {LIMITE_SEGUNDOS} s. "
            f"Confira se {nome} -version responde no terminal."
        )
    except OSError:
        return False, "falhou ao iniciar. Confira a instalação e as permissões do executável."

    if resultado.returncode != 0:
        return False, (
            f"falhou com código {resultado.returncode}. "
            f"Execute {nome} -version no terminal para ver o erro."
        )

    for linha in resultado.stdout.splitlines():
        campos = linha.split(maxsplit=3)
        if len(campos) >= 3 and campos[:2] == [nome, "version"]:
            return True, campos[2]
    return False, f"não informou sua versão. Confira a instalação com {nome} -version."


def main(argumentos: list[str]) -> int:
    if argumentos[:1] in (["projetar"], ["observar"]):
        return comando_visual(argumentos[0], argumentos[1:])
    if argumentos[:1] == ["processar"]:
        return comando_processar(argumentos[1:])
    if argumentos in (["-h"], ["--help"], ["verificar", "-h"], ["verificar", "--help"]):
        print(AJUDA)
        return 0
    if argumentos != ["verificar"]:
        print(AJUDA, file=sys.stderr)
        return 2

    disponiveis = 0
    for nome in FERRAMENTAS:
        sucesso, mensagem = consultar_versao(nome)
        print(f"{nome} {mensagem}")
        if sucesso:
            disponiveis += 1

    total = len(FERRAMENTAS)
    print(f"{disponiveis}/{total} ferramentas disponíveis.")
    return 0 if disponiveis == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
