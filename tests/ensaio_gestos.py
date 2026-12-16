"""Comparação sintética por episódio e visita, com caixas controladas a 2 Hz."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

import numpy as np
from PIL import Image

from cenas_fluxo import FRENTE, INCLINADA
from cenas_gestos import cena, faixa
from cenas_presencas import DOCA, sintetizar
from visao_doca import analise, fluxo, gestos, operacao, rastros
from visao_doca.amostragem import amostrar
from visao_doca.geometria import Transformacao
from visao_doca.leitura_observacoes import Observacoes
from visao_doca.resultado import montar
from visao_doca.sinais_gesto import Regiao


# Tempos em décimos de segundo, conforme o desenho. A perda também conta.
BASE = ("base", 11, 14)
CASOS = {
    "base": [BASE], "esquerda": [("lateral esquerda", 11, 14)],
    "direita": [("lateral direita", 11, 14)], "canto": [("lateral esquerda e base", 11, 14)],
    "dois": [BASE, ("base", 15, 18)], "perspectiva": [BASE],
    "dupla": [BASE, ("lateral direita", 11, 14)],
    "sem aproximação": [BASE], "sem retorno": [("base", 11, 25)],
    "parada": [], "paralela": [], "objeto": [], "junto": [], "sem pessoa": [], "longe": [],
    "luz": [], "portão": [], "obstrução": [],
}


def proximidade(amostras, fim, t, local):
    """Um candidato até sair da vizinhança, sem consultar pixels ou trajetória."""
    ativos = {}
    for pts, amostra in [*amostras.items(), (fim, [])]:
        perto = {}
        for r, (((x, y), altura), continuo) in gestos.projetar(t, amostra).items():
            if np.hypot(local.x[local.alvo]-x, local.y[local.alvo]-y).min() <= 0.45 * altura:
                # A faixa mais próxima do eixo superior distingue lateral e base.
                distancias = np.hypot(local.x-x, local.y-y+0.7*altura)
                nome = min(local.faixas, key=lambda k: distancias[local.faixas[k]].min())
                perto[r] = ("base" if nome == "base" else "lateral " + nome, continuo)
        for r in list(ativos):
            if r not in perto or not perto[r][1]:
                nome, inicio = ativos.pop(r)
                yield gestos.Episodio("A", r, nome, inicio, pts)
        for r, (nome, _) in perto.items():
            ativos.setdefault(r, (nome, pts))


def medir(caso, f=None, **opcoes):
    f = f or faixa()
    doca = DOCA | (INCLINADA if caso == "perspectiva" else FRENTE)
    recorte = [0.05, 0.05, 0.95, 0.95] if caso == "perspectiva" else None
    t = Transformacao.criar(f.quadro, [0, 0, 1, 1], recorte)
    alvos = set(amostrar(f, 2, 0, None).pts)
    serie = [(p, pessoas) for p, (_, pessoas) in zip(f.pts, cena(caso, f, **opcoes)) if p in alvos]
    pontos, amostras = {}, {}
    with TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "caixas.jsonl"
        sintetizar(arquivo, serie, f.duracao, escala=f.escala, hz=2,
                   docas={"A": doca}, quadro=f.quadro, recorte=recorte)
        with arquivo.open("rb") as origem:
            registros = rastros.medir(Observacoes(origem))
            visitas, incertas = operacao.presencas(analise.localizar(registros, pontos, amostras))

    def imagens():
        for pts, (imagem, _) in zip(f.pts, cena(caso, f, **opcoes)):
            if recorte:
                imagem = imagem.crop(t.recorte).resize(t.tamanho, Image.Resampling.BILINEAR)
            yield pts, imagem.tobytes()

    local = Regiao(doca["vao"], t)
    seq = gestos.Sequencia("A", f.escala)
    for _ in gestos.observar(f, t, amostras, imagens(), local, seq):
        pass
    # Isole a interação. O ensaio de MP4 também mede porta e fluxo.
    linhas = {"A": [dict(inicio_pts=0, fim_pts=f.duracao, porta="inconclusiva",
                         veiculo=None, fluxo="nao_observavel", sinais=["Estado não fornecido."])]}
    controle = proximidade(amostras, f.duracao, t, local)
    return tuple(montar("teste", f, linhas, visitas, incertas, pontos, itens)
                 for itens in (seq.episodios, controle))


def contar(caso, dados):
    """Cada referência e candidato contam uma vez. O canto aceita as duas faixas."""
    referencias = []
    for nome, inicio, fim in CASOS[caso]:
        # Nesta matriz a segunda pessoa atua à direita, e a primeira ocupa a base.
        rastro = "r2" if caso == "dupla" and nome == "lateral direita" else "r1"
        zona = "mesa" if nome == "lateral direita" else "critica"
        visita, = [v["id"] for p in dados["presencas"] if p["rastro_id"] == rastro
                   and p["doca_id"] == "A" and p["zona"] == zona for v in p["visitas"]
                   if v["inicio_s"] * 10 <= inicio and fim <= v["fim_s"] * 10]
        referencias.append((visita, nome.split(" e "), inicio, fim))
    usados = set()
    falsos = duplicatas = 0
    for o in dados["ocorrencias"]:
        compativeis = {i for i, (v, nomes, a, b) in enumerate(referencias)
                       if o["doca_id"] == "A" and o["visita_id"] == v
                       and o["inicio_s"] * 10 < b and a < o["fim_s"] * 10
                       and any(nome in " ".join(o["sinais"]) for nome in nomes)}
        if compativeis - usados:
            usados.add(min(compativeis - usados))
        elif compativeis:
            duplicatas += 1
        else:
            falsos += 1
    previstas = {o["visita_id"] for o in dados["ocorrencias"]}
    esperadas = {ref[0] for ref in referencias}
    return (len(usados), len(referencias) - len(usados), falsos, duplicatas,
            len(previstas & esperadas), len(esperadas - previstas), len(previstas - esperadas))


def comparar():
    print("Episódios (acertos, perdas, falsos, duplicatas) e visitas (acertos, perdas, falsos)")
    totais = np.zeros((2, 7), dtype=int)
    for caso in CASOS:
        combinada, controle = medir(caso)
        resultado = [contar(caso, dados) for dados in (controle, combinada)]
        print(caso, *resultado)
        totais += resultado
    print("Proximidade e combinada", totais.tolist())


def custo():
    """Mesmo fluxo em memória, alternando a ordem após aquecimento."""
    f = faixa()
    t = Transformacao.criar(f.quadro, [0, 0, 1, 1], None)
    ciclo = list(cena("direita", f))
    imagens = [im.tobytes() for im, _ in ciclo]
    f.duracao *= 40
    f.pts = list(range(0, f.duracao, 3000))
    amostras = {p: [dict(ciclo[i % len(ciclo)][1][0], rastro_id="r1",
                          vinculo="continuo" if i else "novo")]
                for i, p in enumerate(f.pts) if i % 5 == 0}
    estados = [dict(inicio_pts=0, fim_pts=f.duracao, porta="aberta")]

    def executar(medir_gestos):
        pares = ((p, imagens[i % len(ciclo)]) for i, p in enumerate(f.pts))
        inicio, cpu = perf_counter(), process_time()
        if medir_gestos:
            seq = gestos.Sequencia("A", f.escala)
            pares = gestos.observar(f, t, amostras, pares, Regiao(FRENTE["vao"], t), seq)
        resultado = fluxo.estimar(f, t, FRENTE, pares, estados)
        return resultado, perf_counter() - inicio, process_time() - cpu

    referencia = executar(False)[0]
    executar(True)
    series = {False: [], True: []}
    for i in range(6):
        for incluir in (bool(i % 2), not i % 2):
            leitura, decorrido, cpu = executar(incluir)
            assert leitura == referencia
            series[incluir].append((decorrido, cpu))
    for incluir, serie in series.items():
        print("Com gestos" if incluir else "Só fluxo", "decorrido e CPU do Python (s)",
              [round(median(v), 4) for v in zip(*serie)])
