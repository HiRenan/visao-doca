"""Medições da mesma faixa local para o resultado e a projeção das posições."""

from contextlib import closing
from types import SimpleNamespace

from . import ErroProcessamento, estados, intervalos, operacao, rastros
from .amostragem import Amostras, quadros_rgb
from .geometria import Transformacao
from .leitura_observacoes import Observacoes
from .observacao import observar
from .resultado import montar


def linhas(entrada, faixa, vista, t):
    try:
        from .fluxo import estimar
        from .sinais_doca import Grade
    except (ImportError, OSError):
        raise ErroProcessamento("Confira a instalação do NumPy. Consulte o README.") from None

    amostras = Amostras(faixa, faixa.pts)
    grades = {d: Grade(regiao["vao"], t) for d, regiao in vista["docas"].items()}
    leituras = {d: [] for d in grades}
    with closing(quadros_rgb(entrada, t, amostras)) as quadros:
        for _, rgb in quadros:
            for d, grade in grades.items():
                leituras[d].append(estados.decidir(grade.medir(rgb)))

    resultado = {}
    for d, regiao in vista["docas"].items():
        portas = intervalos.resumir(faixa, leituras.pop(d))["intervalos"]
        # O fluxo depende da abertura já estabilizada. Releia sem acumular os RGB.
        with closing(quadros_rgb(entrada, t, amostras)) as quadros:
            fluxos = estimar(faixa, t, regiao, quadros, portas)
        resultado[d] = operacao.linha_do_tempo(faixa, portas, fluxos)
    return resultado


def localizar(registros, posicoes):
    for item in registros:
        if item.get("cobertura") == "amostra":
            posicoes[item["pts"]] = {p["rastro_id"]: p["posicao"] for p in item["pessoas"]
                                     if p["rastro_id"] is not None}
        elif item.get("cobertura") == "lacuna":
            posicoes[item["pts"]] = None
        yield item


def analisar(entrada, camera, modelo, temporario, faixa, vista, video_id):
    t = Transformacao.criar(faixa.quadro, vista["area_util"], None)
    opcoes = SimpleNamespace(camera=camera, modelo=modelo, hz=2, inicio=0, fim=None,
                             confianca=0.3, iou=0.45, recorte=None, reutilizar=False)
    arquivo = temporario / "observacoes.jsonl"
    observar(entrada, arquivo, opcoes, faixa, vista, t)
    posicoes = {}
    with arquivo.open("rb") as fonte:
        registros = rastros.medir(Observacoes(fonte))
        visitas, incertas = operacao.presencas(localizar(registros, posicoes))
    linha = linhas(entrada, faixa, vista, t)
    dados = montar(video_id, faixa, linha, visitas, incertas, posicoes)
    return dados, posicoes
