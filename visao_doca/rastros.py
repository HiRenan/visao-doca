"""Associação geométrica e intervalos de presença nas zonas físicas calibradas."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import chain, pairwise
from math import dist, fsum, hypot, isclose

from .geometria import ZONAS, dentro


FALHA_S = Fraction(1, 2)
RAIO = 0.5
RAIO_RETOMADA = 0.2
PASSO_DUPLA_S = Fraction(3, 20)
RAIO_DUPLA = 0.05
SEPARACAO_DUPLA = 0.30
VARIACAO_TAMANHO = 0.05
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


# Cada detecção é distinta, mesmo quando o produtor admite caixas iguais.
@dataclass(slots=True, eq=False)
class Ponto:
    pts: int
    fim: int | Fraction
    x_normalizado: float
    y_normalizado: float
    quadro_px: tuple[int, int]
    altura: float
    largura: float
    zonas: set[tuple[str, str]]

    @property
    def xy(self):
        largura, altura = self.quadro_px
        return self.x_normalizado * largura, self.y_normalizado * altura

    def distancia_para_desempate(self, outro):
        # Converter as posições absolutas antes de subtrair pode desfazer
        # um empate exato quando o deslocamento é menor que um pixel.
        largura, altura = self.quadro_px
        return hypot((self.x_normalizado - outro.x_normalizado) * largura,
                     (self.y_normalizado - outro.y_normalizado) * altura)

    def candidato(self, ponto):
        raio = RAIO if self.fim == ponto.pts else RAIO_RETOMADA
        return ate_px(dist(self.xy, ponto.xy), raio * min(self.altura, ponto.altura))


@dataclass(slots=True)
class Dupla:
    """Última disputa resolvida, com a ordem vista a partir deste rastro."""

    pts: int
    parceiro: str
    ordem: tuple[int, int]


@dataclass
class Rastro:
    id: str
    pontos: list[Ponto] = field(default_factory=list)
    dupla: Dupla | None = None

    def confirmou_com(self, outro, pts):
        return self.dupla is not None and self.dupla.pts == pts and self.dupla.parceiro == outro.id

    def resumo(self):
        passos = [dist(a.xy, b.xy) for a, b in pairwise(self.pontos) if a.fim == b.pts]
        return {
            "id": self.id, "amostras": len(self.pontos), "passos": len(passos),
            "deslocamento_px": fsum(passos) if passos else None,
        }


def opcoes(origens, pontos):
    candidatos = {p: [o for o in origens if o.candidato(p)] for p in pontos}
    usos = Counter(o for lista in candidatos.values() for o in lista)
    return candidatos, usos


def pares_unicos(candidatos, usos):
    return {p: lista[0] for p, lista in candidatos.items()
            if len(lista) == 1 and usos[lista[0]] == 1}


def separados(a, b):
    return ate_px(SEPARACAO_DUPLA * min(a.altura, b.altura), dist(a.xy, b.xy))


def diretas_mais_curtas(a, b, p, q, candidatos):
    # As alturas de referência podem ser diferentes. Compare também em pixels
    # a maior direta com cada cruzada candidata, sem aceitar empates.
    maior = max(a.distancia_para_desempate(p), b.distancia_para_desempate(q))
    return not (a in candidatos[q] and ate_px(a.distancia_para_desempate(q), maior)
                or b in candidatos[p] and ate_px(b.distancia_para_desempate(p), maior))


def duplas(candidatos, usos, passo):
    """Duas origens e dois destinos exclusivos, com ambas as alternativas distantes."""
    grupos = defaultdict(list)
    for p, origens in candidatos.items():
        if len(origens) == 2 and all(usos[o] == 2 and o.fim == p.pts and p.pts - o.pts <= passo
                                    for o in origens):
            grupos[tuple(origens)].append(p)
    for (a, b), destinos in grupos.items():
        if len(destinos) != 2 or not separados(a, b) or not separados(*destinos):
            continue
        for p, q in (destinos, destinos[::-1]):
            if (ate_px(dist(a.xy, p.xy), RAIO_DUPLA * min(a.altura, p.altura))
                    and ate_px(dist(b.xy, q.xy), RAIO_DUPLA * min(b.altura, q.altura))
                    and separados(a, q) and separados(b, p)
                    and diretas_mais_curtas(a, b, p, q, candidatos)):
                yield (a, b), (p, q)
                break


def ordem(x, y):
    if isclose(x, y, rel_tol=1e-12):
        return 0
    return 1 if x > y else -1


def ordem_dimensoes(dupla):
    a, b = dupla
    return ordem(a.largura, b.largura), ordem(a.altura, b.altura)


def combinar_ordens(anterior, atual):
    # Uma inversão apenas veta o par proposto. Um empate conserva a ordem conhecida.
    largura, altura = anterior
    nova_largura, nova_altura = atual
    if largura * nova_largura < 0 or altura * nova_altura < 0:
        return None
    return nova_largura or largura, nova_altura or altura


def ordem_anterior(a, b):
    # Consulte só a história comum dos dois IDs. Um trecho de pares únicos pode
    # conter empates, mas não serve de apoio temporal para uma nova disputa.
    largura, altura = ordem_dimensoes((a.pontos[-1], b.pontos[-1]))
    if largura and altura:
        return largura, altura
    fim = a.pontos[-1].fim
    for p, q in zip(reversed(a.pontos), reversed(b.pontos)):
        if p.pts != q.pts or p.fim != fim or q.fim != fim:
            break
        if a.confirmou_com(b, p.pts):
            return largura or a.dupla.ordem[0], altura or a.dupla.ordem[1]
        if (a.dupla and a.dupla.pts == p.pts) or (b.dupla and b.dupla.pts == p.pts):
            # Um deles já estava em outra dupla.
            break
        largura = largura or ordem(p.largura, q.largura)
        altura = altura or ordem(p.altura, q.altura)
        if largura and altura:
            break
        fim = p.pts
    return largura, altura


def distintas(dupla):
    # Em pelo menos um eixo, as faixas de ±5% das duas medidas não se tocam.
    a, b = dupla
    return any(not ate_px(abs(x - y), VARIACAO_TAMANHO * (x + y))
               for x, y in ((a.largura, b.largura), (a.altura, b.altura)))


def estaveis(antes, agora):
    return all(ate_px(abs(x - y), VARIACAO_TAMANHO * min(x, y))
               for a, b in zip(antes, agora)
               for x, y in ((a.largura, b.largura), (a.altura, b.altura)))


def continuacao_direta(agora, destinos):
    """Correspondência só para conferir dimensões, sem confirmar ou atribuir IDs."""
    a, b = agora
    if a not in destinos or b not in destinos:
        return None
    opcoes = destinos[a] | destinos[b]
    if len(opcoes) != 2 or any(o not in agora for origens in opcoes.values() for o in origens):
        return None
    p, q = opcoes
    for x, y in ((p, q), (q, p)):
        if a in opcoes[x] and b in opcoes[y] and diretas_mais_curtas(a, b, x, y, opcoes):
            return x, y
    return None


def passo_seguinte(ausentes, pontos, seguintes, tolerancia, passo):
    if not seguintes or pontos[0].fim != seguintes[0].pts:
        return {}, {}
    # Também competem os rastros sem caixa agora que podem ser retomados lá.
    retomaveis = [o for o in ausentes if seguintes[0].pts - o.fim <= tolerancia]
    candidatos, usos = opcoes(retomaveis + pontos, seguintes)
    # Com mais de dois destinos a continuação já é indeterminada. O índice
    # guarda até dois por origem, cada um com a lista original de concorrentes.
    destinos = defaultdict(dict)
    for p, origens in candidatos.items():
        for o in origens:
            if usos[o] <= 2:
                destinos[o][p] = origens
    apoio = {}
    for agora, depois in duplas(candidatos, usos, passo):
        apoio[agora] = depois
        apoio[agora[::-1]] = depois[::-1]
    return apoio, destinos


def associar(ativos, rastros, pts, pontos, seguintes, tolerancia, passo):
    # O fim do último passo sustentado é a primeira falha, se o rastro sumiu.
    disponiveis = {p: r for p, r in ativos.items() if pts - p.fim <= tolerancia}
    candidatos, usos = opcoes(disponiveis, pontos)
    # Quem disputou uma associação não pode reaparecer após o cruzamento.
    ativos = {p: r for p, r in disponiveis.items() if not usos[p]}
    escolhidos = pares_unicos(candidatos, usos)
    futuras = None
    for antes, agora in duplas(candidatos, usos, passo):
        if not distintas(antes) or not distintas(agora) or not estaveis(antes, agora):
            continue
        a, b = (disponiveis[p] for p in antes)
        dimensoes = ordem_dimensoes(agora)
        # Uma inversão ou o empate de uma dimensão antes distinta interrompe
        # os dois IDs agora, mesmo se a ordem voltar no próximo passo.
        if combinar_ordens(ordem_anterior(a, b), dimensoes) != dimensoes:
            continue
        if futuras is None:
            futuras, destinos = passo_seguinte(ativos, pontos, seguintes, tolerancia, passo)
        depois = futuras.get(agora)
        if depois is None:
            if not a.confirmou_com(b, antes[0].pts):
                continue
            depois = continuacao_direta(agora, destinos)
        if depois is not None:
            # Uma continuação em disputa pode contradizer o tamanho mesmo
            # sem dar apoio. Em dois pares únicos só a inversão serve de veto.
            disputa = any(len(destinos[o]) > 1 for o in agora)
            if disputa and (not distintas(depois) or not estaveis(agora, depois)):
                continue
            if combinar_ordens(dimensoes, ordem_dimensoes(depois)) is None:
                continue
        escolhidos.update(zip(agora, antes))
        a.dupla = Dupla(pts, b.id, dimensoes)
        b.dupla = Dupla(pts, a.id, (-dimensoes[0], -dimensoes[1]))

    vinculos = []
    for ponto, origens in candidatos.items():
        if ponto in escolhidos:
            origem = escolhidos[ponto]
            rastro = disponiveis[origem]
            motivo = "continuo" if origem.fim == pts else "retomado"
            if motivo == "retomado":
                rastro.dupla = None
        else:
            rastro = Rastro(f"r{len(rastros) + 1}")
            rastros.append(rastro)
            motivo = "ambiguo" if origens else "novo"
        rastro.pontos.append(ponto)
        ativos[ponto] = rastro
        vinculos.append((rastro.id, motivo))
    return ativos, iter(vinculos)


def posicoes(observacoes):
    quadro = tuple(observacoes.meta["video"]["quadro_px"])
    largura, altura = quadro
    for pts, pessoas in observacoes.amostras():
        pessoas.sort(key=lambda p: p["caixa"])
        pontos = [
            Ponto(pts, pts, *p["posicao"], quadro,
                  p["altura"] * altura, (p["caixa"][2] - p["caixa"][0]) * largura,
                  {(d, z) for d, nomes in p["zonas"].items() for z in nomes})
            for p in pessoas if not p["cortada"]
        ]
        yield pts, pessoas, pontos


def acompanhar(observacoes, rastros):
    a = observacoes.amostragem
    maximo = intervalo_maximo(a)
    tolerancia = FALHA_S * a.escala
    passo = PASSO_DUPLA_S * a.escala
    ativos = {}
    amostras = chain(posicoes(observacoes), [(a.fim, [], [])])
    for (pts, pessoas, pontos), (proximo, _, seguintes) in pairwise(amostras):
        lacuna = proximo - pts > maximo
        if not lacuna:
            for ponto in pontos:
                ponto.fim = proximo
        ativos, vinculos = associar(ativos, rastros, pts, pontos, seguintes, tolerancia, passo)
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
