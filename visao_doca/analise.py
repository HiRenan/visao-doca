"""Medições da mesma faixa local para o resultado e a projeção das posições."""

from contextlib import closing
from types import SimpleNamespace

from . import ErroProcessamento, estados, gestos, intervalos, operacao, rastros
from .amostragem import Amostras, quadros_rgb
from .geometria import Transformacao
from .leitura_observacoes import Observacoes
from .observacao import observar
from .resultado import montar


def linhas(entrada, faixa, vista, t, pessoas):
    try:
        from .fluxo import estimar
        from .sinais_doca import Grade
        from .sinais_gesto import Regiao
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
    episodios = []
    for d, regiao in vista["docas"].items():
        portas = intervalos.resumir(faixa, leituras.pop(d))["intervalos"]
        sequencia = gestos.Sequencia(d, faixa.escala)
        local = Regiao(regiao["vao"], t)
        # O fluxo depende da abertura já estabilizada. Releia sem acumular os RGB.
        with closing(quadros_rgb(entrada, t, amostras)) as quadros:
            imagens = gestos.observar(faixa, t, pessoas, quadros, local, sequencia)
            fluxos = estimar(faixa, t, regiao, imagens, portas)
        episodios.extend(sequencia.episodios)
        resultado[d] = operacao.linha_do_tempo(faixa, portas, fluxos)
    return resultado, list(gestos.sem_disputa(episodios))


def localizar(registros, posicoes, pessoas=None):
    for item in registros:
        if item.get("cobertura") == "amostra":
            posicoes[item["pts"]] = {p["rastro_id"]: p["posicao"] for p in item["pessoas"]
                                     if p["rastro_id"] is not None}
        elif item.get("cobertura") == "lacuna":
            posicoes[item["pts"]] = None
        if pessoas is not None and "cobertura" in item:
            pessoas[item["pts"]] = item["pessoas"] if item["cobertura"] == "amostra" else []
        yield item


def analisar(entrada, camera, modelo, temporario, faixa, vista, video_id):
    t = Transformacao.criar(faixa.quadro, vista["area_util"], None)
    opcoes = SimpleNamespace(camera=camera, modelo=modelo, hz=2, inicio=0, fim=None,
                             confianca=0.3, iou=0.45, recorte=None, reutilizar=False)
    arquivo = temporario / "observacoes.jsonl"
    observar(entrada, arquivo, opcoes, faixa, vista, t)
    posicoes = {}
    pessoas = {}
    with arquivo.open("rb") as fonte:
        registros = rastros.medir(Observacoes(fonte))
        visitas, incertas = operacao.presencas(localizar(registros, posicoes, pessoas))
    linha, episodios = linhas(entrada, faixa, vista, t, pessoas)
    dados = montar(video_id, faixa, linha, visitas, incertas, posicoes, episodios)
    return dados, posicoes
