"""Ensaio local de estados das docas. Independente de processar e observar."""

import argparse
import sys

from . import ErroProcessamento
from .amostragem import Amostras, quadros_rgb
from .geometria import Transformacao, calibracao
from .intervalos import INTERVALO_MAXIMO, PERSISTENCIA, Leitura, resumir
from .observacao import linha, novo_arquivo
from .processamento import caminho_local, ler_config
from .video import inspecionar


AJUDA = """Uso
  python -m visao_doca.estados ENTRADA --camera ID --config ARQUIVO --saida NOVO.jsonl

Ensaio de estados em CPU para MP4 local e docas calibradas. Requer NumPy,
FFmpeg e FFprobe. Grava medições e intervalos em um arquivo local novo.
Sem alertas. Os estados são estimativas heurísticas experimentais."""


def juntas_distribuidas(juntas):
    return len(juntas) >= 3 and juntas[0] < 45 <= juntas[-1] and juntas[-1] - juntas[0] >= 35


def decidir(medidas: dict) -> Leitura:
    if medidas["menor_borda_px"] < 48:
        return Leitura("inconclusiva", None, "Vão com menos de 48 px em uma borda.")
    if not medidas["grade_completa"]:
        return Leitura("inconclusiva", None, "A área útil não cobre a grade interna do vão.")
    if medidas["contraste"] < 24:
        return Leitura("inconclusiva", None, "Contraste insuficiente no vão.")
    if max(medidas["densidade_bordas"]) > 0.5:
        return Leitura("inconclusiva", None, "Bordas densas demais para isolar a estrutura do vão.")
    extremos = [nome for nome, r in medidas["regioes"].items() if r["extremos"] > 0.25]
    if any(nome.startswith("painel") for nome in extremos):
        return Leitura("inconclusiva", None, "Excesso de luz ou sombra no painel.")

    painel = medidas["painel"]
    continuo = juntas_distribuidas(painel["juntas_y"])
    principal = medidas["par_principal_valido"]
    profundidade = principal or "par_alternativo" in medidas
    if continuo and profundidade:
        return Leitura("inconclusiva", None, "Conflito entre juntas do painel e profundidade.")
    if continuo:
        if extremos or not painel["base_continua"]:
            return Leitura("inconclusiva", None, "Painel sem fechamento visível na base.")
        return Leitura("fechada", None, "Juntas contínuas nos dois lados e no centro até a base.")
    if not profundidade:
        return Leitura("inconclusiva", None, "Faltam evidências de painel ou profundidade.")
    if painel["base_continua"] and juntas_distribuidas(painel["juntas_laterais_y"]):
        return Leitura("inconclusiva", None,
                       "Conflito entre arestas convergentes e juntas laterais com fechamento na base.")
    if not principal:
        return Leitura("inconclusiva", None, "Arestas principais próximas demais para sustentar abertura.")
    if extremos:
        return Leitura("aberta", None, "Arestas convergentes, mas a base está escura ou saturada.")

    esq, direita = medidas["esquerda"], medidas["direita"]
    quadro = medidas["contorno"]
    laterais = sum(v >= 0.8 for v in quadro["laterais"])
    travessas = sum(v >= 0.8 for v in quadro["travessas"])
    encontro = all(
        abs(lado["x82"] + lado["inclinacao"] * (quadro["y1"] - 82) - x) <= 8
        for lado, x in ((esq, quadro["x0"]), (direita, quadro["x1"]))
    )
    compartimento = (
        laterais == travessas == 2 and quadro["x1"] - quadro["x0"] >= 55
        and quadro["cantos"] and encontro and quadro["borda_oposta_soleira"] >= 0.8
        and medidas["regioes"]["base_centro"]["contraste"] >= 10
    )
    piso_visivel = (
        min(esq["apoio_base"], direita["apoio_base"]) >= 0.75
        and min(medidas["detalhe_fundo"]) >= 0.04
    )
    # O piso visível ainda põe em dúvida o compartimento, mesmo quando
    # não há contornos independentes suficientes para concluir ausência.
    if compartimento and piso_visivel:
        return Leitura("aberta", None, "Conflito entre compartimento e piso livre em perspectiva.")
    if compartimento:
        return Leitura("aberta", True, "Arestas convergentes ligadas ao contorno do compartimento.")
    if laterais == 2 or (laterais and travessas):
        return Leitura("aberta", None, "Arestas convergentes com contorno interno parcial.")
    if piso_visivel:
        if min(medidas["detalhe_independente"]) < 0.04:
            return Leitura("aberta", None, "Piso visível sem contornos independentes ao fundo.")
        return Leitura("aberta", False, "Piso em perspectiva até a base e detalhes ao fundo.")
    return Leitura("aberta", None, "Arestas convergentes sem contexto para avaliar veículo.")


def estimar(opcoes):
    entrada = caminho_local(opcoes.entrada)
    destino = caminho_local(opcoes.saida)
    vista = calibracao(ler_config(caminho_local(opcoes.config)), opcoes.camera)
    if not entrada.is_file():
        raise ErroProcessamento("Arquivo de entrada indisponível. Confira o caminho e as permissões.")
    if not destino.parent.is_dir():
        raise ErroProcessamento("Escolha um arquivo de saída em um diretório existente.")
    try:
        from .sinais_doca import Grade
    except (ImportError, OSError):
        raise ErroProcessamento("Confira a instalação do NumPy. Consulte o README.") from None

    faixa = inspecionar(entrada)
    t = Transformacao.criar(faixa.quadro, vista["area_util"], None)
    vaos = {nome: doca["vao"] for nome, doca in vista["docas"].items()}
    grades = {nome: Grade(vao, t) for nome, vao in vaos.items()}
    amostras = Amostras(faixa, faixa.pts)
    leituras = {nome: [] for nome in vaos}
    with novo_arquivo(destino) as caminho, caminho.open("wb") as arquivo:
        arquivo.write(linha({"metadados": {
            "formato": "estados-experimental-1", "camera": opcoes.camera,
            "vaos": vaos, "area_util": vista["area_util"], "quadro_px": t.quadro,
            "recorte_px": t.recorte, "redimensionado_px": t.tamanho,
            "primeiro_pts": faixa.inicio, "escala_pts": faixa.escala,
            "duracao_pts": faixa.duracao, "duracao_s": faixa.duracao / faixa.escala,
            "quadros": len(faixa.pts), "persistencia_s": float(PERSISTENCIA),
            "intervalo_maximo_s": float(INTERVALO_MAXIMO),
        }}))
        for pts, rgb in quadros_rgb(entrada, t, amostras):
            docas = {}
            for nome, grade in grades.items():
                medidas = grade.medir(rgb)
                leitura = decidir(medidas)
                leituras[nome].append(leitura)
                docas[nome] = {"medidas": medidas, "candidato": leitura._asdict()}
            arquivo.write(linha({
                "pts": pts, "pts_original": faixa.inicio + pts,
                "tempo_s": pts / faixa.escala, "docas": docas,
            }))
        for nome, serie in leituras.items():
            arquivo.write(linha({"doca": nome, **resumir(faixa, serie)}))


def main(argumentos):
    if argumentos in (["-h"], ["--help"]):
        print(AJUDA)
        return 0
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("entrada")
    parser.add_argument("--camera", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--saida", required=True)
    try:
        estimar(parser.parse_args(argumentos))
    except argparse.ArgumentError:
        print(AJUDA, file=sys.stderr)
        return 2
    except ErroProcessamento as erro:
        print(f"Erro ao estimar os estados. {erro}", file=sys.stderr)
        return 1
    except OSError:
        print("Falha ao ler ou gravar arquivos locais. Confira permissões e espaço livre.", file=sys.stderr)
        return 1
    print("Medições e estados experimentais gravados sem alertas.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
