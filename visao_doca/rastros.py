"""Associação geométrica e intervalos de presença nas zonas físicas calibradas."""

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import chain, pairwise
from math import dist, fsum, isclose

from .geometria import ZONAS, dentro


FALHA_S = Fraction(1, 2)
RAIO = 0.5
RAIO_RETOMADA = 0.2
BLOCO_S = Fraction(1, 2)
POUCO = 0.05
DESLOCAMENTO = 0.15


def intervalo_maximo(a):
    return min(a.escala, a.periodo * Fraction(3, 2))


def parametros(a):
    return {
        "intervalo_maximo_s": float(intervalo_maximo(a) / a.escala),
        "falha_maxima_s": float(FALHA_S), "raio_alturas": RAIO,
        "raio_retomada_alturas": RAIO_RETOMADA, "bloco_movimento_s": float(BLOCO_S),
        "pouco_ate_alturas": POUCO, "deslocamento_desde_alturas": DESLOCAMENTO,
        "pausa_entre_visitas_s": None,
    }


def ate_px(valor, limite):
    # A volta das coordenadas normalizadas pode deslocar uma igualdade em ponto flutuante.
    return valor <= limite or isclose(valor, limite, rel_tol=1e-12)


def tem_duracao(inicio, fim, escala):
    # Compare na precisão dos segundos publicados, sem um tempo mínimo artificial.
    return float(inicio / escala) < float(fim / escala)


def intervalo(inicio, fim, escala):
    # Um recorte decimal pode terminar entre PTS. Não o arredonde para um quadro.
    return {
        "inicio_pts": inicio, "fim_pts": int(fim) if fim.denominator == 1 else None,
        "inicio_s": inicio / escala, "fim_s": float(fim / escala),
    }


@dataclass(slots=True)
class Ponto:
    pts: int
    fim: int | Fraction
    xy: tuple[float, float]
    altura: float
    zonas: set[tuple[str, str]]


@dataclass
class Rastro:
    id: str
    pontos: list[Ponto] = field(default_factory=list)

    def candidato(self, ponto):
        ultimo = self.pontos[-1]
        raio = RAIO if ultimo.fim == ponto.pts else RAIO_RETOMADA
        return ate_px(dist(ultimo.xy, ponto.xy), raio * min(ultimo.altura, ponto.altura))

    def resumo(self):
        passos = [dist(a.xy, b.xy) for a, b in pairwise(self.pontos) if a.fim == b.pts]
        return {
            "id": self.id, "amostras": len(self.pontos), "passos": len(passos),
            "deslocamento_px": fsum(passos) if passos else None,
        }


def associar(ativos, rastros, pts, pontos, tolerancia):
    # O fim do último passo sustentado é a primeira falha, se o rastro sumiu.
    disponiveis = [r for r in ativos if pts - r.pontos[-1].fim <= tolerancia]
    candidatos = [[r for r in disponiveis if r.candidato(p)] for p in pontos]
    usos = Counter(r.id for opcoes in candidatos for r in opcoes)
    # Quem disputou uma associação não pode reaparecer após o cruzamento.
    ativos = [r for r in disponiveis if not usos[r.id]]
    vinculos = []
    for ponto, opcoes in zip(pontos, candidatos):
        if len(opcoes) == 1 and usos[opcoes[0].id] == 1:
            rastro = opcoes[0]
            motivo = "continuo" if rastro.pontos[-1].fim == pts else "retomado"
        else:
            rastro = Rastro(f"r{len(rastros) + 1}")
            rastros.append(rastro)
            motivo = "ambiguo" if opcoes else "novo"
        rastro.pontos.append(ponto)
        ativos.append(rastro)
        vinculos.append((rastro.id, motivo))
    return ativos, iter(vinculos)


def acompanhar(observacoes, rastros):
    a = observacoes.amostragem
    largura, altura = observacoes.meta["video"]["quadro_px"]
    maximo = intervalo_maximo(a)
    tolerancia = FALHA_S * a.escala
    ativos = []
    amostras = chain(observacoes.amostras(), [(a.fim, [])])
    for (pts, pessoas), (proximo, _) in pairwise(amostras):
        lacuna = proximo - pts > maximo
        fim = pts if lacuna else proximo
        pessoas.sort(key=lambda p: p["caixa"])
        pontos = [
            Ponto(pts, fim, (p["posicao"][0] * largura, p["posicao"][1] * altura),
                  p["altura"] * altura, {(d, z) for d, nomes in p["zonas"].items() for z in nomes})
            for p in pessoas if not p["cortada"]
        ]
        ativos, vinculos = associar(ativos, rastros, pts, pontos, tolerancia)
        sinais = []
        for p in pessoas:
            identificador, motivo = (None, "posicao_incerta") if p["cortada"] else next(vinculos)
            sinais.append({
                "rastro_id": identificador, "vinculo": motivo, "escore": p["escore"],
                "posicao": p["posicao"], "altura": p["altura"],
                "cortada": p["cortada"], "zonas": p["zonas"],
            })
        yield {
            "pts": pts, "tempo_s": pts / a.escala, "fim_s": float(proximo / a.escala),
            "cobertura": "lacuna" if lacuna else "amostra", "pessoas": sinais,
        }
        if lacuna:
            ativos.clear()


def movimento(pontos, escala):
    # Compartilhe o ponto de fronteira entre blocos, inclusive a 2 Hz.
    bloco = BLOCO_S * escala
    i = 0
    while i < len(pontos) - 1:
        base = pontos[i]
        j = i
        maximo = 0.0
        while j + 1 < len(pontos) and pontos[j].pts - base.pts < bloco:
            j += 1
            maximo = max(maximo, dist(base.xy, pontos[j].xy))
        if not tem_duracao(base.pts, pontos[j].pts, escala):
            i = j
            continue
        if ate_px(maximo, POUCO * base.altura):
            nivel = "pouco"
        elif ate_px(DESLOCAMENTO * base.altura, maximo):
            nivel = "deslocamento"
        else:
            nivel = "inconclusivo"
        yield {
            **intervalo(base.pts, pontos[j].pts, escala), "nivel": nivel,
            "afastamento_maximo_px": maximo, "altura_inicial_px": base.altura,
            "sinais": ["Afastamento do ponto inferior em relação à altura inicial da caixa."],
        }
        i = j
    ultimo = pontos[-1]
    if not tem_duracao(ultimo.pts, ultimo.fim, escala):
        return
    yield {
        **intervalo(ultimo.pts, ultimo.fim, escala), "nivel": "inconclusivo",
        "sinais": ["Falta outra posição na mesma visita para medir o último passo."],
    }


def visitas(pontos, chave, a, primeiro):
    i = 0
    while i < len(pontos):
        atual = pontos[i]
        if chave not in atual.zonas or atual.pts == atual.fim:
            i += 1
            continue
        j = i + 1
        fim = atual.fim
        while (j < len(pontos) and pontos[j].pts == fim and chave in pontos[j].zonas
               and pontos[j].pts < pontos[j].fim):
            fim = pontos[j].fim
            j += 1

        entrada = saida = "lacuna"
        if atual.pts == 0:
            entrada = "arquivo"
        elif atual.pts == primeiro and primeiro - a.inicio <= intervalo_maximo(a):
            entrada = "recorte"
        elif i and pontos[i - 1].fim == atual.pts:
            entrada = "observado"
        if fim == a.fim:
            saida = "arquivo" if fim == a.duracao else "recorte"
        elif j < len(pontos) and pontos[j].pts == fim and chave not in pontos[j].zonas:
            saida = "observado"
        # Um corte decimal pode incluir o último PTS e coincidir com ele em
        # segundos. O ponto ainda encerra o movimento anterior, sem somar a cauda.
        if not tem_duracao(pontos[j - 1].pts, fim, a.escala):
            fim = pontos[j - 1].pts
        if tem_duracao(atual.pts, fim, a.escala):
            yield atual.pts, fim, entrada, saida, pontos[i:j]
        i = j


def resumir(chave, poligono, area, trechos, escala):
    individuais = Counter()
    uniao = []
    for inicio, fim, identificador, _, _ in sorted(trechos):
        individuais[identificador] += fim - inicio
        if uniao and inicio <= uniao[-1][1]:
            uniao[-1][1] = max(uniao[-1][1], fim)
        else:
            uniao.append([inicio, fim])
    return {
        "doca_id": chave[0], "zona": chave[1],
        "zona_inteira_no_recorte": all(dentro(p, area) for p in poligono),
        "visitas": len(trechos),
        "entradas_observadas": sum(t[3] == "observado" for t in trechos),
        "saidas_observadas": sum(t[4] == "observado" for t in trechos),
        "por_rastro_s": {r: float(v / escala) for r, v in individuais.items()},
        "soma_individual_s": float(sum(individuais.values()) / escala),
        "intervalos": [intervalo(x, y, escala) for x, y in uniao],
        "ocupacao_s": float(sum(y - x for x, y in uniao) / escala),
    }


def medir(observacoes):
    a = observacoes.amostragem
    docas = observacoes.meta["calibracao"]["docas"]
    trechos = {(d, z): [] for d, regioes in docas.items() for z in ZONAS if z in regioes}
    rastros = []
    primeiro = None
    for amostra in acompanhar(observacoes, rastros):
        if primeiro is None:
            primeiro = amostra["pts"]
            if tem_duracao(a.inicio, primeiro, a.escala):
                amostra["sem_amostra_inicial"] = {
                    "inicio_s": float(a.inicio / a.escala), "fim_s": primeiro / a.escala,
                }
        yield amostra
    numero = 0
    for rastro in rastros:
        yield {"rastro": rastro.resumo()}
        for chave in sorted({chave for p in rastro.pontos for chave in p.zonas}):
            for x, y, entrada, saida, pontos in visitas(rastro.pontos, chave, a, primeiro):
                numero += 1
                trechos[chave].append((x, y, rastro.id, entrada, saida))
                yield {"visita": {
                    "id": f"v{numero}", "rastro_id": rastro.id, "doca_id": chave[0], "zona": chave[1],
                    **intervalo(x, y, a.escala), "duracao_s": float((y - x) / a.escala),
                    "limite_inicio": entrada, "limite_fim": saida,
                    "movimento": list(movimento(pontos, a.escala)),
                }}
    for (d, z), intervalos in trechos.items():
        yield {"resumo": resumir((d, z), docas[d][z], observacoes.area, intervalos, a.escala)}
