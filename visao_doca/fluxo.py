"""Ensaio de transferência pela base do vão em câmera fixa, com quadros RGB em ordem de PTS."""

from dataclasses import dataclass
from fractions import Fraction
from math import hypot
from typing import NamedTuple

import numpy as np

from .intervalos import INTERVALO_MAXIMO, sequencias
from .operacao import conferir_cobertura
from .video import Faixa


class Leitura(NamedTuple):
    fluxo: str
    motivo: str


LIVRE = Leitura("sem_transferencia", "Base visível e estável dos dois lados do vão.")
OCULTO = Leitura("nao_observavel", "A base não está suficientemente visível dos dois lados.")
SEM_FUNDO = Leitura("nao_observavel", "Falta uma referência estável com a base visível.")
LACUNA = Leitura("nao_observavel", "Lacuna de imagens ou de abertura observável.")
DUVIDA = Leitura("ambiguo", "O deslocamento na faixa não sustenta uma travessia coerente.")
PARADA_S = Fraction(1, 4)
PASSO_LATERAL_MAXIMO = 8


@dataclass(frozen=True)
class Mancha:
    # Células de 1% da largura da base e 1% da altura lateral do vão.
    x: float
    y: float
    largura: int
    altura: int
    preenchimento: float
    faixas_acima: int
    faixas_abaixo: int
    toca_base: bool
    encobre_base: bool

    @property
    def fragmentada(self):
        return self.faixas_acima + self.faixas_abaixo > 1


def mancha(mudou, colunas, apoio):
    regiao = mudou[:, colunas]
    linhas = np.flatnonzero(regiao.any(axis=1))
    # Duas linhas vazias separam faixas. Sem contato com a base, a primeira
    # linha de cada faixa basta para determinar de que lado ela está.
    inicios = linhas[np.concatenate(([True], np.diff(linhas) > 2))]
    acima = np.count_nonzero(inicios < 16)
    largura = int(colunas[-1] - colunas[0]) + 1
    altura = int(linhas[-1] - linhas[0]) + 1
    return Mancha(
        float(colunas[0] + largura / 2), float(linhas[0] + altura / 2 - 16),
        largura, altura, np.count_nonzero(regiao) / (largura * altura),
        faixas_acima=acima, faixas_abaixo=len(inicios) - acima,
        toca_base=regiao[15:17].any(), encobre_base=apoio < 0.9,
    )


class FaixaBase:
    def __init__(self, doca, t):
        self.tamanho = t.tamanho
        a, b, c, d = np.array([t.projetar(p) for p in doca["vao"]])
        origem, destino = np.array([t.projetar(p) for p in doca["direcao_carga"]])
        self.largura = np.linalg.norm(c - d)
        self.altura = min(np.linalg.norm(d - a), np.linalg.norm(c - b))
        eixo = (c - d) / self.largura
        normal = np.array([-eixo[1], eixo[0]])
        direcao = (destino - origem) / np.linalg.norm(destino - origem)
        self.direcao = (direcao @ eixo, direcao @ normal)
        # Amostre dentro e fora da abertura, no referencial da base inclinada.
        u = (np.arange(2, 98) + 0.5) / 100
        v = (np.arange(-16, 16) + 0.5) / 100
        base = d + (c - d) * u[:, None]
        pontos = base + self.altura * v[:, None, None] * normal
        self.valida = (min(self.largura, self.altura) >= 100 and abs(self.direcao[1]) >= 0.4
                       and ((pontos >= 0) & (pontos < t.tamanho)).all())
        self.x, self.y = np.moveaxis(pontos.astype(int), 2, 0)
        # Não conte mudanças além das laterais de um vão em perspectiva.
        self.dentro = np.ones(self.x.shape, dtype=bool)
        for p, q in ((d, a), (a, b), (b, c)):
            x, y = np.moveaxis(pontos[:16] - p, 2, 0)
            self.dentro[:16] &= (q[0] - p[0]) * y >= (q[1] - p[1]) * x

    def medir(self, rgb):
        if not self.valida:
            return None, 0
        largura, altura = self.tamanho
        quadro = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        luz = quadro[self.y, self.x].mean(axis=2, dtype=np.float32)
        apoio = (np.ptp(luz[14:18], axis=0) >= 20).mean()
        if apoio < 0.65 or ((luz <= 4) | (luz >= 251)).mean() > 0.2:
            return None, apoio
        return luz, apoio

    def diferenca(self, luz, fundo, apoio):
        diferente = (np.abs(luz - fundo) >= 16) & self.dentro
        # Exija apoio local em 2 × 2. Uma linha de ruído pode compartilhar
        # colunas com a carga sem que haja mudança nas linhas vizinhas.
        pares = diferente[:-1] & diferente[1:]
        blocos = pares[:, :-1] & pares[:, 1:]
        mudou = np.zeros_like(diferente)
        mudou[:-1, :-1] = blocos
        mudou[1:, :-1] |= blocos
        mudou[:-1, 1:] |= blocos
        mudou[1:, 1:] |= blocos
        pontos = np.count_nonzero(mudou)
        if pontos < 6:
            return LIVRE if apoio >= 0.9 else OCULTO
        if pontos > mudou.size * 0.35:
            return OCULTO
        # Duas colunas vazias separam movimentos. O centro da caixa conjunta
        # pode andar em paralelo mesmo quando uma das regiões cruza a base.
        colunas = np.flatnonzero(mudou.any(axis=0))
        cortes = np.flatnonzero(np.diff(colunas) > 2) + 1
        return [mancha(mudou, parte, apoio) for parte in np.split(colunas, cortes)]


def paralelo(manchas):
    minimo = min(m.y for m in manchas)
    maximo = max(m.y for m in manchas)
    return (abs(manchas[-1].x - manchas[0].x) >= 8
            and maximo - minimo <= 4 and not minimo < 0 < maximo)


def classificar(manchas, grade):
    """Avalie o percurso inteiro. Uma trajetória duvidosa já interrompe no primeiro sinal."""
    encoberta = any(m.encobre_base for m in manchas)
    ys = [m.y for m in manchas]
    if all(m.largura <= 5 and m.altura <= 5 for m in manchas) and not encoberta:
        if min(ys) < 0 < max(ys):
            return DUVIDA
        return Leitura("sem_transferencia", "Movimento pontual com a base visível.")
    if paralelo(manchas):
        if encoberta:
            return OCULTO
        if any(m.fragmentada for m in manchas) and any(m.toca_base for m in manchas):
            return DUVIDA
        return Leitura("sem_transferencia", "Deslocamento paralelo à base visível.")
    if len(manchas) < 4 or not (min(ys[0], ys[-1]) <= -5 and max(ys[0], ys[-1]) >= 5):
        return DUVIDA
    if not all(9 <= m.largura <= 35 and m.preenchimento >= 0.45 and not m.fragmentada
               for m in manchas):
        return DUVIDA
    if not any(m.toca_base and m.altura >= 4 for m in manchas):
        return DUVIDA

    xs = [m.x for m in manchas]
    dx, dy = np.diff(xs), np.diff(ys)
    if (np.abs(dy) > 9).any() or (dy * np.sign(ys[-1] - ys[0]) < -1).any():
        return DUVIDA
    # Compare na escala da imagem, inclusive quando a base é inclinada.
    x = (xs[-1] - xs[0]) * grade.largura
    y = (ys[-1] - ys[0]) * grade.altura
    percurso = np.hypot(dx * grade.largura, dy * grade.altura).sum()
    if hypot(x, y) < 0.8 * percurso:
        return DUVIDA
    alinhamento = (x * grade.direcao[0] + y * grade.direcao[1]) / hypot(x, y)
    if abs(alinhamento) < 0.9:
        return DUVIDA
    sentido = "calibrado" if alinhamento > 0 else "oposto ao calibrado"
    return Leitura("transferencia", f"Volume aparente cruza a base no sentido {sentido}.")


def observar(faixa, grade, quadros, estados):
    conferir_cobertura(estados, faixa.duracao)
    tempos = faixa.pts + [faixa.duracao]
    maximo = int(faixa.escala * INTERVALO_MAXIMO)
    leituras = []
    fundo = anterior = None
    j = 0
    for i, (pts, (instante, rgb)) in enumerate(zip(faixa.pts, quadros, strict=True)):
        if instante != pts:
            raise ValueError("Os PTS dos quadros não correspondem aos da faixa.")
        while pts >= estados[j]["fim_pts"]:
            j += 1
        if tempos[i + 1] - pts > maximo or estados[j]["porta"] != "aberta":
            leituras.append(LACUNA)
            fundo = anterior = None
            continue
        luz, apoio = grade.medir(rgb)
        if luz is None:
            leituras.append(OCULTO)
            fundo = anterior = None
        elif fundo is None:
            # Duas imagens consecutivas com base exposta e sem mudança mensurável.
            if apoio >= 0.9 and anterior is not None and grade.diferenca(luz, anterior, apoio) == LIVRE:
                fundo = luz
                leituras[-1] = LIVRE
                leituras.append(LIVRE)
            else:
                leituras.append(SEM_FUNDO)
            anterior = luz if apoio >= 0.9 else None
        else:
            leitura = grade.diferenca(luz, fundo, apoio)
            leituras.append(leitura)
            if leitura == OCULTO:
                fundo = anterior = None
    return leituras


def definida(item):
    return item if isinstance(item, Leitura) else None


def ao_alcance(a, b):
    return abs(a.x - b.x) <= PASSO_LATERAL_MAXIMO


def troca_sem_contato(a, b):
    if a.toca_base or b.toca_base:
        return False
    # O centro conjunto pode ficar do mesmo lado quando uma faixa some
    # de um lado e outra aparece do lado oposto.
    acima = b.faixas_acima - a.faixas_acima
    abaixo = b.faixas_abaixo - a.faixas_abaixo
    return a.y * b.y < 0 or acima * abaixo < 0


def trechos_de_movimento(leituras):
    """Se nenhum movimento pode continuar na imagem seguinte, há dois trechos."""
    for inicio, fim, leitura in sequencias(leituras, 0, len(leituras), definida):
        if leitura is not None:
            continue
        for i in range(inicio + 1, fim):
            if not any(ao_alcance(a, b) for a in leituras[i - 1] for b in leituras[i]):
                yield inicio, i
                inicio = i
        yield inicio, fim


def isolar_percurso(quadros, grade):
    """Exija vínculos únicos entre imagens, inclusive com a mesma quantidade de regiões."""
    percursos = []
    anteriores = {}
    for quadro in quadros:
        atuais = {}
        usadas = set()
        for m in quadro:
            proximas = [a for a in anteriores if ao_alcance(a, m)]
            if proximas:
                # Tanto a fusão quanto a divisão deixam o vínculo incerto.
                if len(proximas) > 1 or proximas[0] in usadas:
                    return DUVIDA
                anterior, = proximas
                if troca_sem_contato(anterior, m):
                    return DUVIDA
                usadas.add(anterior)
                percurso = anteriores[anterior]
            else:
                percurso = []
                percursos.append(percurso)
            percurso.append(m)
            atuais[m] = percurso
        anteriores = atuais

    if any(len(p) != len(quadros) for p in percursos):
        if (all(paralelo(p) for p in percursos)
                and not any(m.toca_base or m.encobre_base or m.fragmentada
                            for p in percursos for m in p)):
            return Leitura("sem_transferencia", "Percursos paralelos separados fora da soleira visível.")
        return DUVIDA
    if len(percursos) == 1:
        return percursos[0]
    # O apoio é global. Só uma região com mudança nas linhas centrais pode
    # explicar a passagem, mesmo que ela própria reduza esse apoio.
    na_base = [p for p in percursos if any(m.toca_base for m in p)]
    if len(na_base) > 1:
        return DUVIDA
    principal = na_base[0] if na_base else None
    if principal and classificar(principal, grade).fluxo in ("transferencia", "nao_observavel"):
        return principal
    if any(classificar(p, grade).fluxo != "sem_transferencia"
           for p in percursos if p is not principal):
        return DUVIDA
    return principal or Leitura("sem_transferencia", "Movimentos separados fora da soleira visível.")


def separar_paradas(manchas, pts, escala, grade):
    # Uma região imóvel sobre a base pode esconder outra passagem. Não a
    # incorpore à travessia só porque o deslocamento recomeçou do outro lado.
    leituras = list(manchas)
    percurso_livre = None
    inicio = 0
    while inicio < len(manchas):
        ponto = manchas[inicio]
        fim = inicio + 1
        while fim < len(manchas):
            outro = manchas[fim]
            if abs(outro.x - ponto.x) > 0.5 or abs(outro.y - ponto.y) > 0.5:
                break
            fim += 1
        if pts[fim - 1] - pts[inicio] >= escala * PARADA_S:
            if percurso_livre is None:
                percurso_livre = classificar(manchas, grade).fluxo == "sem_transferencia"
            parada = manchas[inicio:fim]
            oculta = any(m.encobre_base for m in parada)
            if oculta or not percurso_livre or any(m.toca_base for m in parada):
                leituras[inicio:fim] = [OCULTO if oculta else DUVIDA] * (fim - inicio)
        inicio = fim
    # Classifique antes de agrupar, sem juntar manchas de percursos distintos.
    for a, b, leitura in sequencias(leituras, 0, len(leituras), definida):
        if leitura is None:
            leituras[a:b] = [classificar(leituras[a:b], grade)] * (b - a)
    return leituras


def estimar(faixa: Faixa, transformacao, doca, quadros, estados):
    """Receba todos os pares (PTS relativo, RGB) nas dimensões da transformação."""
    grade = FaixaBase(doca, transformacao)
    leituras = observar(faixa, grade, quadros, estados)
    for a, b in trechos_de_movimento(leituras):
        percurso = isolar_percurso(leituras[a:b], grade)
        if isinstance(percurso, Leitura):
            leituras[a:b] = [percurso] * (b - a)
        else:
            leituras[a:b] = separar_paradas(percurso, faixa.pts[a:b], faixa.escala, grade)
    tempos = faixa.pts + [faixa.duracao]
    intervalos = []
    for inicio, fim, leitura in sequencias(leituras, 0, len(leituras), definida):
        intervalos.append({
            "inicio_pts": tempos[inicio], "fim_pts": tempos[fim], "fluxo": leitura.fluxo,
            "sinais": [leitura.motivo],
        })
    return intervalos
