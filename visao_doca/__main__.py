import shutil
import subprocess
import sys


FERRAMENTAS = ("ffmpeg", "ffprobe")
LIMITE_SEGUNDOS = 5
AJUDA = """Uso
  python -m visao_doca verificar    Verifica as versões de FFmpeg e FFprobe no PATH.
  python -m visao_doca --help       Exibe esta ajuda (também aceita -h)."""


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
