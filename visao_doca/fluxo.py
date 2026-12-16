"""Ensaio de transferência pela base do vão em câmera fixa, com quadros RGB em ordem de PTS."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from math import hypot
from typing import NamedTuple

import numpy as np

from .intervalos import INTERVALO_MAXIMO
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


@dataclass(frozen=True)
class Mancha:
    # Células de 1% da largura da base e 1% da altura lateral do vão.
    x: float
    y: float
    largura: int
    altura: int
    preenchimento: float
    fragmentada: bool
    encobre_base: bool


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
        y, x = np.nonzero(mudou)
        if len(x) < 6:
            return LIVRE if apoio >= 0.9 else OCULTO
        largura, altura = int(np.ptp(x)) + 1, int(np.ptp(y)) + 1
        if len(x) > mudou.size * 0.35:
            return OCULTO
        # Duas colunas ou linhas vazias separam trajetórias candidatas.
        separada = any((np.diff(np.flatnonzero(mudou.any(axis=eixo))) > 2).any() for eixo in (0, 1))
        return Mancha(float(x.min() + largura / 2), float(y.min() + altura / 2 - 16),
                      largura, altura, len(x) / (largura * altura), separada, apoio < 0.9)


def classificar(manchas, grade):
    """Avalie o percurso inteiro. Uma trajetória duvidosa já interrompe no primeiro sinal."""
    encoberta = any(m.encobre_base for m in manchas)
    xs = [m.x for m in manchas]
    ys = [m.y for m in manchas]
    if all(m.largura <= 5 and m.altura <= 5 for m in manchas) and not encoberta:
        if min(ys) <= -5 and max(ys) >= 5:
            return DUVIDA
        return Leitura("sem_transferencia", "Movimento pontual com a base visível.")
    if max(ys) - min(ys) <= 4 and abs(xs[-1] - xs[0]) >= 8:
        if encoberta:
            return OCULTO
        return Leitura("sem_transferencia", "Deslocamento paralelo à base visível.")
    if len(manchas) < 4 or not (min(ys[0], ys[-1]) <= -5 and max(ys[0], ys[-1]) >= 5):
        return DUVIDA
    if not all(9 <= m.largura <= 35 and m.preenchimento >= 0.45 and not m.fragmentada
               for m in manchas):
        return DUVIDA
    if not any(abs(m.y) <= m.altura / 2 and m.altura >= 4 for m in manchas):
        return DUVIDA

    dx, dy = np.diff(xs), np.diff(ys)
    if (np.abs(dx) > 8).any() or (np.abs(dy) > 9).any() or (dy * np.sign(ys[-1] - ys[0]) < -1).any():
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


def separar_paradas(leituras, faixa):
    # Uma região imóvel sobre a base pode esconder outra passagem. Não a
    # incorpore à travessia só porque o deslocamento recomeçou do outro lado.
    inicio = 0
    while inicio < len(leituras):
        ponto = leituras[inicio]
        fim = inicio + 1
        if isinstance(ponto, Mancha):
            while fim < len(leituras) and isinstance(leituras[fim], Mancha):
                outro = leituras[fim]
                if abs(outro.x - ponto.x) > 0.5 or abs(outro.y - ponto.y) > 0.5:
                    break
                fim += 1
            if faixa.pts[fim - 1] - faixa.pts[inicio] >= faixa.escala * PARADA_S:
                oculta = any(m.encobre_base for m in leituras[inicio:fim])
                leituras[inicio:fim] = [OCULTO if oculta else DUVIDA] * (fim - inicio)
        inicio = fim


def estimar(faixa: Faixa, transformacao, doca, quadros, estados):
    """Receba todos os pares (PTS relativo, RGB) nas dimensões da transformação."""
    grade = FaixaBase(doca, transformacao)
    leituras = observar(faixa, grade, quadros, estados)
    separar_paradas(leituras, faixa)
    tempos = faixa.pts + [faixa.duracao]
    intervalos = []
    inicio = 0
    for chave, grupo in groupby(leituras, key=lambda item: None if isinstance(item, Mancha) else item):
        itens = list(grupo)
        fim = inicio + len(itens)
        leitura = chave if chave is not None else classificar(itens, grade)
        intervalos.append({
            "inicio_pts": tempos[inicio], "fim_pts": tempos[fim], "fluxo": leitura.fluxo,
            "sinais": [leitura.motivo],
        })
        inicio = fim
    return intervalos
