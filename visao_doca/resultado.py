"""Converte medições locais no contrato 1.0 comum ao JSON e ao vídeo."""

from bisect import bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import groupby

from . import avisos


def picos(dados):
    eventos = {d["id"]: [] for d in dados["docas"]}
    for p in dados["presencas"]:
        for v in p["visitas"]:
            for t, delta in ((v["inicio_s"], 1), (v["fim_s"], -1)):
                eventos[p["doca_id"]].append((t, p["rastro_id"], delta))

    resultado = {}
    for doca, serie in eventos.items():
        ativos = Counter()
        pico = 0
        # Fins e inícios juntos não formam um intervalo de simultaneidade.
        for _, grupo in groupby(sorted(serie), key=lambda item: item[0]):
            for _, rastro, delta in grupo:
                ativos[rastro] += delta
                if not ativos[rastro]:
                    del ativos[rastro]
            pico = max(pico, len(ativos))
        resultado[doca] = pico
    return resultado


def zonas_publicas(visitas, escala, duracao):
    mesas = defaultdict(list)
    for v in visitas:
        if v["zona"] == "mesa":
            mesas[v["doca_id"], v["rastro_id"]].append((*avisos.tempos(v, escala), v))
    fora = {chave: list(avisos.fora_da_mesa(itens, duracao)) for chave, itens in mesas.items()}
    for v in visitas:
        trecho = avisos.Trecho(*avisos.tempos(v, escala), v["limite_inicio"], v["limite_fim"])
        if v["zona"] == "proximidade":
            janela = fora.get((v["doca_id"], v["rastro_id"]), [trecho])
            for parte in avisos.intersecoes([trecho], janela):
                yield v, "critica", parte
        else:
            yield v, "circulacao" if v["zona"] == "trabalho" else v["zona"], trecho


def movimentos(visita, escala, trecho, ressalva):
    serie = visita["movimento"]
    primeiro = bisect_right(serie, trecho.inicio_s, key=lambda m: avisos.tempos(m, escala)[1])
    for i in range(primeiro, len(serie)):
        m = serie[i]
        inicio, fim = avisos.tempos(m, escala)
        if inicio >= trecho.fim_s:
            break
        inicio, fim = max(inicio, trecho.inicio_s), min(fim, trecho.fim_s)
        sinais = list(m["sinais"])
        if visita["zona"] == "trabalho":
            sinais.append("Área de trabalho calibrada, inclusive em repouso.")
        if ressalva:
            sinais.append(ressalva)
        yield {"inicio_s": inicio, "fim_s": fim, "nivel": m["nivel"], "sinais": sinais}


def presencas(visitas, escala, duracao, incertas):
    grupos = []
    individuais = []
    impedidas = set()
    for i, (v, zona, trecho) in enumerate(zonas_publicas(visitas, escala, duracao), 1):
        chave = {"doca_id": v["doca_id"], "rastro_id": v["rastro_id"], "zona": zona}
        ressalva = incertas.get(v["id"])
        visita = {
            "id": f"v{i}", "inicio_s": trecho.inicio_s, "fim_s": trecho.fim_s,
            "limite_inicio": trecho.limite_inicio, "limite_fim": trecho.limite_fim,
            "movimento": list(movimentos(v, escala, trecho, ressalva)),
        }
        if ressalva:
            impedidas.add(visita["id"])
        # Com pausa nula, cada retorno abre outro grupo.
        grupos.append({**chave, "visitas": [visita], "duracao_ativa_s": trecho.fim_s - trecho.inicio_s})
        individuais.append({**chave, **visita})
    return grupos, individuais, impedidas


def com_lacunas(linha, mudancas):
    """A perda de amostras de pessoas não interrompe a medição da doca."""
    indice = 0
    lacuna = False
    for t in linha:
        inicio = t["inicio_s"]
        while inicio < t["fim_s"]:
            fim = t["fim_s"]
            if indice < len(mudancas):
                instante, valor = mudancas[indice]
                if instante <= inicio:
                    lacuna = valor
                    indice += 1
                    continue
                fim = min(fim, instante)
            sinais = t["sinais"]
            if lacuna:
                sinais = sinais + ["Lacuna na amostragem de pessoas."]
            yield dict(t, inicio_s=inicio, fim_s=fim, sinais=sinais)
            inicio = fim


def interacoes(episodios, escala, visitas):
    if not episodios:
        return
    por_zona = defaultdict(list)
    for v in visitas:
        por_zona[v["doca_id"], v["rastro_id"], v["zona"]].append(v)
    for serie in por_zona.values():
        serie.sort(key=lambda v: v["inicio_s"])
    for e in episodios:
        inicio, fim = Fraction(e.inicio, escala), Fraction(e.fim, escala)
        visita = None
        for zona in ("critica", "mesa", "circulacao"):
            serie = por_zona.get((e.doca, e.rastro, zona), ())
            i = bisect_right(serie, inicio, key=lambda v: v["inicio_s"]) - 1
            if i >= 0 and fim <= serie[i]["fim_s"]:
                visita = serie[i]["id"]
                break
        ressalva = "A posição do corpo é amostrada. A extensão é estimada por contraste local."
        if visita is None:
            ressalva += " Sem visita que cubra todo o trecho."
        yield {
            "doca_id": e.doca, "tipo": "interacao", "decisao": "revisao", "visita_id": visita,
            "inicio_s": inicio, "fim_s": fim, "confirmacao_s": None,
            "limite_inicio": "observado", "limite_fim": "observado",
            "motivo": "Rever a extensão e o recuo de uma região móvel junto à porta.",
            "sinais": [f"O ponto inferior do rastro {e.rastro} se aproximou da região.",
                       f"Mudança de pixels na {e.regiao} e retorno à referência local."],
            "confianca": {"nivel": "media", "justificativa": "Estimativa heurística. " + ressalva},
        }


def montar(video_id, faixa, linhas, visitas, incertas, posicoes=None, episodios=()):
    """Conserve frações até gravar o JSON ou formatar o texto de um quadro."""
    duracao = Fraction(faixa.duracao, faixa.escala)
    grupos, individuais, impedidas = presencas(visitas, faixa.escala, duracao, incertas)
    mudancas = []
    lacuna = False
    for pts, pontos in (posicoes or {}).items():
        if (pontos is None) != lacuna:
            lacuna = pontos is None
            mudancas.append((Fraction(pts, faixa.escala), lacuna))
    limiares = {"espera_doca_s": 30, "permanencia_s": 20}
    docas = []
    ocorrencias = []
    for nome, intervalos in linhas.items():
        linha = []
        for item in intervalos:
            inicio, fim = avisos.tempos(item, faixa.escala)
            linha.append({
                "inicio_s": inicio, "fim_s": fim, "porta": item["porta"],
                "veiculo": item["veiculo"], "fluxo": item["fluxo"], "sinais": item["sinais"],
            })
        medidas = avisos.medir(nome, duracao, linha, individuais, deteccoes_incertas=impedidas)
        docas.append({"id": nome, "linha_do_tempo": list(com_lacunas(linha, mudancas)),
                      "resumo": medidas.resumo})
        ocorrencias.extend(avisos.decidir(medidas, **limiares))
    ocorrencias.extend(interacoes(episodios, faixa.escala, individuais))
    ocorrencias.sort(key=lambda o: o["inicio_s"])
    for i, ocorrencia in enumerate(ocorrencias, 1):
        ocorrencia["id"] = f"o{i}"
    return {
        "versao": "1.0", "video_id": video_id, "duracao_s": duracao,
        "parametros": {**limiares, "pausa_entre_visitas_s": None},
        "docas": docas, "presencas": grupos, "ocorrencias": ocorrencias,
    }
