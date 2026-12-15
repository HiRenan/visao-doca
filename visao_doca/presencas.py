"""Diagnóstico experimental de presença a partir das observações locais."""

import argparse
import sys

from . import ErroProcessamento
from .leitura_observacoes import Observacoes
from .observacao import linha, novo_arquivo
from .processamento import caminho_local
from .rastros import medir, parametros


AJUDA = """Uso
  python -m visao_doca.presencas ENTRADA.jsonl --saida NOVO.jsonl

Mede visitas, deslocamento em pixels e ocupação por zona a partir do JSONL
local de observar com transformação 2. Usa apenas a biblioteca padrão.
Rastros temporários e tempos estimados por amostra, sem identificação ou alertas."""


def metadados(observacoes):
    meta = observacoes.meta
    return {
        "formato": "presencas-experimental-1", "camera": meta["camera"], "video": meta["video"],
        "amostragem": meta["amostragem"], "recorte_px": meta["transformacao"]["recorte_px"],
        "parametros": parametros(observacoes.amostragem),
        "sinais": [
            "Presença estimada por passo de amostragem. Uma zona sem detecções pode estar ocupada.",
            "O ponto inferior aproxima os pés. Não há sinal explícito de piso oculto.",
            "Caixas cortadas têm posição incerta e não sustentam visitas.",
            "Vínculos geométricos podem trocar ou fragmentar rastros. O escore é do detector.",
        ],
    }


def executar(entrada, saida):
    origem, destino = caminho_local(entrada), caminho_local(saida)
    if not origem.is_file():
        raise ErroProcessamento("Arquivo de observações indisponível. Confira o caminho e as permissões.")
    if not destino.parent.is_dir():
        raise ErroProcessamento("Escolha um arquivo de saída em um diretório existente.")
    with origem.open("rb") as fonte, novo_arquivo(destino) as temporario, temporario.open("wb") as arquivo:
        observacoes = Observacoes(fonte)
        arquivo.write(linha({"metadados": metadados(observacoes)}))
        for registro in medir(observacoes):
            arquivo.write(linha(registro))
        arquivo.write(linha({"origem": observacoes.origem}))


def main(argumentos):
    if argumentos in (["-h"], ["--help"]):
        print(AJUDA)
        return 0
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("entrada")
    parser.add_argument("--saida", required=True)
    try:
        opcoes = parser.parse_args(argumentos)
        executar(opcoes.entrada, opcoes.saida)
    except argparse.ArgumentError:
        print(AJUDA, file=sys.stderr)
        return 2
    except ErroProcessamento as erro:
        print(f"Erro ao medir as presenças. {erro}", file=sys.stderr)
        return 1
    except OverflowError:
        print("Valor numérico fora dos limites nas observações.", file=sys.stderr)
        return 1
    except OSError:
        print("Falha ao ler ou gravar arquivos locais. Confira permissões e espaço livre.", file=sys.stderr)
        return 1
    print("Visitas e ocupação experimentais gravadas sem alertas.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
