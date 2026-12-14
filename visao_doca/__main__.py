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
  python -m visao_doca processar --help  Explica como gerar um vídeo com relógio e o JSON.
  python -m visao_doca --help            Exibe esta ajuda (também aceita -h)."""

AJUDA_PROCESSAR = """Uso
  python -m visao_doca processar ENTRADA --camera ID --config ARQUIVO --saida PASTA

  ENTRADA     Arquivo MP4 local com vídeo H.264 ou HEVC.
  --camera    Identificador da câmera na configuração.
  --config    JSON local em UTF-8, por exemplo {"cameras":{"cam-1":["d1","d2"]}}.
  --saida     Pasta nova para video.mp4 e resultado.json em um diretório existente.

A cópia em CPU tem relógio e não tem áudio. Ainda não há análise visual."""


def comando_processar(argumentos: list[str]) -> int:
    if argumentos in (["-h"], ["--help"]):
        print(AJUDA_PROCESSAR)
        return 0

    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("entrada")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--saida", required=True)
    try:
        opcoes = parser.parse_args(argumentos)
    except argparse.ArgumentError:
        print(AJUDA_PROCESSAR, file=sys.stderr)
        return 2

    try:
        video_id = processar(opcoes.entrada, opcoes.camera, opcoes.config, opcoes.saida)
    except ErroProcessamento as erro:
        print(f"Erro ao processar o vídeo. {erro}", file=sys.stderr)
        return 1
    print(f"Vídeo e JSON gerados sem análise visual. Identificador {video_id}.")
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
