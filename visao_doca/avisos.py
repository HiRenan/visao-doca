"""Espera e permanência sobre observações já delimitadas, sem ler vídeo ou gravar resultados."""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction

from .intervalos import ESTADOS, categoria


@dataclass(frozen=True)
class Trecho:
    inicio_s: Fraction
    fim_s: Fraction
    limite_inicio: str
    limite_fim: str
    sinais: tuple[str, ...] = ()


@dataclass
class Medicao:
    doca_id: str
    resumo: dict
    esperas: list[Trecho]
    permanencias: dict[str, list[Trecho]]


def segundos(valor):
    # Nos exemplos e em cortes entre PTS, conserve o valor decimal publicado.
    return Fraction(str(valor)) if isinstance(valor, float) else Fraction(valor)


def tempos(item, escala):
    def instante(campo):
        pts = item.get(campo + "_pts")
        if pts is None:
            return segundos(item[campo + "_s"])
        if not escala:
            raise ValueError("Informe a escala dos PTS.")
        return Fraction(pts, escala)

    return instante("inicio"), instante("fim")


def continuos(serie, condicao, inicio, fim, entrada="arquivo", saida="arquivo"):
    """Una apenas trechos elegíveis contíguos. None indica perda de evidência."""
    primeiro = None
    cursor = inicio
    for a, b, item in serie:
        if a != cursor or b <= a or b > fim:
            raise ValueError("Intervalos fora de ordem ou sem cobertura. Explicite as lacunas.")
        cursor = b
        valor = condicao(item)
        if valor:
            if primeiro is None:
                primeiro = a
        else:
            limite = "lacuna" if valor is None else "observado"
            if primeiro is not None:
                yield Trecho(primeiro, a, entrada, limite)
                primeiro = None
            entrada = limite
    if cursor != fim:
        raise ValueError("Falta o fim da cobertura das observações.")
    if primeiro is not None:
        yield Trecho(primeiro, fim, entrada, saida)


def sem_operacao(item):
    if item["porta"] == "inconclusiva" or item["fluxo"] in ("ambiguo", "nao_observavel"):
        return None
    return item["porta"] == "aberta" and item["fluxo"] == "sem_transferencia"


def espera(item):
    livre = sem_operacao(item)
    if livre and item["veiculo"] is None:
        return None
    return livre and item["veiculo"] is False


def pouco(item):
    return None if item["nivel"] == "inconclusivo" else item["nivel"] == "pouco"


def fora_da_mesa(mesas, duracao):
    inicio, limite = 0, "arquivo"
    for a, b, mesa in sorted(mesas, key=lambda t: t[0]):
        if inicio < a:
            yield Trecho(inicio, a, limite, mesa["limite_inicio"])
        if b > inicio:
            inicio, limite = b, mesa["limite_fim"]
    if inicio < duracao:
        yield Trecho(inicio, duracao, limite, "arquivo")


def limite_comum(a, b):
    for limite in ("arquivo", "lacuna", "recorte"):
        if limite in (a, b):
            return limite
    return "observado"


def intersecoes(trechos, janelas):
    """Recorte pelos sinais simultâneos, sem unir visitas nem transpor lacunas."""
    for t in trechos:
        i = bisect_right(janelas, t.inicio_s, key=lambda j: j.fim_s)
        while i < len(janelas) and janelas[i].inicio_s < t.fim_s:
            j = janelas[i]
            inicio = max(t.inicio_s, j.inicio_s)
            fim = min(t.fim_s, j.fim_s)
            entrada = t.limite_inicio if inicio == t.inicio_s else j.limite_inicio
            saida = t.limite_fim if fim == t.fim_s else j.limite_fim
            if t.inicio_s == j.inicio_s:
                entrada = limite_comum(t.limite_inicio, j.limite_inicio)
            if t.fim_s == j.fim_s:
                saida = limite_comum(t.limite_fim, j.limite_fim)
            yield Trecho(inicio, fim, entrada, saida)
            i += 1


def com_sinais(trechos, *series):
    # A mesa ou a visita pode recortar uma abertura muito mais longa.
    for t in trechos:
        sinais = {}
        for serie in series:
            i = bisect_right(serie, t.inicio_s, key=lambda intervalo: intervalo[1])
            while i < len(serie) and serie[i][0] < t.fim_s:
                sinais.update(dict.fromkeys(serie[i][2]["sinais"]))
                i += 1
        yield replace(t, sinais=tuple(sinais))


def ocupacao(visitas):
    # Conte o rastro uma vez na doca, inclusive em bordas e zonas sobrepostas.
    eventos = []
    for a, b, v in visitas:
        eventos.extend(((a, v["rastro_id"], 1), (b, v["rastro_id"], -1)))
    ativos = Counter()
    total = simultanea = anterior = 0
    for instante, rastro, delta in sorted(eventos):
        if ativos:
            total += instante - anterior
        if len(ativos) >= 2:
            simultanea += instante - anterior
        ativos[rastro] += delta
        if not ativos[rastro]:
            del ativos[rastro]
        anterior = instante
    return total, simultanea


def medir(doca_id, duracao_s, linha_do_tempo, visitas=(), *, escala_pts=None, deteccoes_incertas=()):
    """Receba a linha completa da doca e as visitas individuais, sem qualquer resumo."""
    duracao = segundos(duracao_s)
    linha = [(*tempos(t, escala_pts), t) for t in linha_do_tempo]
    esperas = list(com_sinais(continuos(linha, espera, 0, duracao), linha))
    livres = list(continuos(linha, sem_operacao, 0, duracao))
    estados = dict.fromkeys(ESTADOS, 0)
    pausa = operacao = incerto = 0
    for a, b, t in linha:
        estados[categoria(t["porta"], t["veiculo"])] += b - a
        if sem_operacao(t) and t["veiculo"] is True:
            pausa += b - a
        elif t["fluxo"] == "transferencia":
            operacao += b - a
        elif sem_operacao(t) is None:
            incerto += b - a

    locais = [(*tempos(v, escala_pts), v) for v in visitas if v["doca_id"] == doca_id]
    mesas = defaultdict(list)
    for a, b, v in locais:
        if not 0 <= a < b <= duracao:
            raise ValueError("Visita fora da duração do vídeo.")
        if v["zona"] == "mesa":
            mesas[v["rastro_id"]].append((a, b, v))
    fora = {r: list(fora_da_mesa(itens, duracao)) for r, itens in mesas.items()}
    permanencias = {}
    for a, b, v in locais:
        # Nos exemplos do contrato, a área crítica já vem delimitada.
        if v["zona"] not in ("proximidade", "critica"):
            continue
        if v["id"] in deteccoes_incertas:
            permanencias[v["id"]] = []
            continue
        movimento = [(*tempos(m, escala_pts), m) for m in v["movimento"]]
        trechos = continuos(movimento, pouco, a, b, v["limite_inicio"], v["limite_fim"])
        if v["rastro_id"] in fora:
            trechos = intersecoes(trechos, fora[v["rastro_id"]])
        permanencias[v["id"]] = list(com_sinais(intersecoes(trechos, livres), linha, movimento))

    total, simultanea = ocupacao(locais)
    resumo = {
        "estado_s": estados, "espera_s": sum(t.fim_s - t.inicio_s for t in esperas),
        "pausa_com_veiculo_s": pausa, "operacao_s": operacao, "fluxo_inconclusivo_s": incerto,
        "ocupacao_s": total, "ocupacao_simultanea_s": simultanea,
    }
    return Medicao(doca_id, resumo, esperas, permanencias)


def decidir(medidas, *, espera_doca_s=30, permanencia_s=20):
    """Aplique os limiares sem modificar as medições, inclusive no último instante."""
    espera_s, pessoa_s = segundos(espera_doca_s), segundos(permanencia_s)
    if min(espera_s, pessoa_s) <= 0:
        raise ValueError("Os tempos dos avisos devem ser positivos.")
    avisos = []
    for visita, trechos in [(None, medidas.esperas), *medidas.permanencias.items()]:
        if visita is None:
            tipo, limiar = "espera_doca", espera_s
            motivo = "Espera contínua com porta aberta, sem veículo nem transferência visível."
            ressalva = "A leitura depende da visibilidade do vão e da faixa do veículo."
        else:
            tipo, limiar = "permanencia", pessoa_s
            motivo = "Pouco movimento na área crítica com a porta aberta e sem operação visível."
            ressalva = "O vínculo e a posição são estimados. Uma pessoa parada pode estar trabalhando."
        for t in trechos:
            confirmacao = t.inicio_s + limiar
            if confirmacao <= t.fim_s:
                avisos.append({
                    "doca_id": medidas.doca_id, "tipo": tipo, "decisao": "aviso", "visita_id": visita,
                    "inicio_s": t.inicio_s, "confirmacao_s": confirmacao, "fim_s": t.fim_s,
                    "limite_inicio": t.limite_inicio, "limite_fim": t.limite_fim,
                    "motivo": motivo, "sinais": list(t.sinais),
                    "confianca": {"nivel": "media", "justificativa": "Estimativa heurística. " + ressalva},
                })
    return sorted(avisos, key=lambda a: a["inicio_s"])
