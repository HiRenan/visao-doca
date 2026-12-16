"""Revisão de uma extensão localizada seguida de recuo no mesmo rastro."""

from dataclasses import dataclass
from itertools import groupby
from math import dist
from typing import NamedTuple

from .intervalos import INTERVALO_MAXIMO


SEM_VISIBILIDADE = object()
BLOCOS_MINIMOS = 4


class Corpo(NamedTuple):
    pe: tuple[float, float]
    altura: float

    def raio(self, ponta):
        x, y = self.pe
        return dist((x, y - 0.7 * self.altura), ponta) / self.altura


class Alcance(NamedTuple):
    regiao: str
    ponta: tuple[float, float]
    blocos: frozenset[int]


class Episodio(NamedTuple):
    doca: str
    rastro: str
    regiao: str
    inicio: int
    fim: int


def sem_disputa(episodios):
    """Duas docas explicam o mesmo movimento de um rastro. Não escolha pelo ID."""
    ordenados = sorted(episodios, key=lambda e: (e.rastro, e.inicio))
    for _, serie in groupby(ordenados, key=lambda e: e.rastro):
        # A sequência de cada doca já não tem sobreposições no mesmo rastro.
        anterior = None
        fim = 0
        for e in serie:
            if e.inicio >= fim:
                if anterior:
                    yield anterior
                anterior = e
            else:
                anterior = None
            fim = max(fim, e.fim)
        if anterior:
            yield anterior


@dataclass
class Gesto:
    inicio: int
    corpo: Corpo
    primeiro: Alcance
    maior: Alcance
    ultimo: Alcance

    def acompanhar(self, agora):
        # Pontas próximas ainda podem pertencer a duas mudanças disjuntas.
        if (dist(self.ultimo.ponta, agora.ponta) > 0.30 * self.corpo.altura
                or len(self.ultimo.blocos & agora.blocos) < BLOCOS_MINIMOS):
            return False
        self.ultimo = agora
        if self.corpo.raio(agora.ponta) > self.corpo.raio(self.maior.ponta):
            self.maior = agora
        return True

    def completo(self):
        # Uma mudança da caixa entre amostras não deve alterar a escala do gesto.
        pico = self.corpo.raio(self.maior.ponta)
        return (pico - self.corpo.raio(self.primeiro.ponta) >= 0.08
                and pico - self.corpo.raio(self.ultimo.ponta) >= 0.06)


class Sequencia:
    def __init__(self, doca, escala):
        self.doca = doca
        self.escala = escala
        self.historico = {}
        self.ativos = {}
        self._blocos_anteriores = {}
        self.episodios = []

    def amostrar(self, pts, pessoas):
        """Cada amostra substitui a anterior, inclusive quando faltam pessoas."""
        if not pessoas:
            self._blocos_anteriores.clear()
        historico = {}
        for rastro, (corpo, continuo) in pessoas.items():
            serie = self.historico.get(rastro, []) if continuo else []
            recentes = [(p, c) for p, c in serie if pts - p <= 2 * self.escala]
            historico[rastro] = [*recentes, (pts, corpo)]
            gesto = self.ativos.get(rastro)
            if gesto and (not continuo or dist(gesto.corpo.pe, corpo.pe) > 0.1 * gesto.corpo.altura):
                del self.ativos[rastro]
        self.historico = historico
        self.ativos = {r: g for r, g in self.ativos.items() if r in historico}

    def corpos(self):
        """Escolha a ponta com a mesma posição e escala usadas para medir o recuo."""
        return {r: self.ativos[r].corpo if r in self.ativos else serie[-1][1]
                for r, serie in self.historico.items()}

    def interromper(self, rastro):
        """Só uma nova amostra visível pode iniciar outra aproximação."""
        del self.historico[rastro]
        self.ativos.pop(rastro, None)

    def medir(self, pts, sinais):
        if sinais is SEM_VISIBILIDADE:
            # A perda pode cair inteira entre duas amostras de pessoa.
            self.amostrar(pts, {})
            return
        # Adquirir uma referência interrompe o alcance, mas preserva a aproximação.
        if sinais is None:
            self.ativos.clear()
            self._blocos_anteriores.clear()
            return
        disputados = set()
        for rastro, blocos in sorted(self._blocos_anteriores.items()):
            if rastro in self.ativos and rastro in sinais:
                continue
            # A perda da caixa ou da visibilidade já pode ter removido o gesto.
            # Seus blocos ainda vetam um sinal em disputa neste quadro.
            gesto = self.ativos.pop(rastro, None)
            for outro, alcance in sinais.items():
                if not blocos.isdisjoint(alcance.blocos):
                    disputados.update((rastro, outro))
            if gesto and rastro not in disputados and gesto.completo():
                self.episodios.append(Episodio(self.doca, rastro, gesto.maior.regiao,
                                               gesto.inicio, pts))
        for rastro, alcance in sinais.items():
            if rastro in disputados:
                self.ativos.pop(rastro, None)
                continue
            if rastro in self.ativos:
                if not self.ativos[rastro].acompanhar(alcance):
                    del self.ativos[rastro]
                continue
            serie = self.historico[rastro]
            _, corpo = serie[-1]
            perto = dist(corpo.pe, alcance.ponta)
            if any(pts - p <= 2 * self.escala
                   and dist(c.pe, alcance.ponta) - perto >= 0.12 * c.altura
                   for p, c in serie[:-1]):
                self.ativos[rastro] = Gesto(pts, corpo, alcance, alcance, alcance)
        self._blocos_anteriores = {r: g.ultimo.blocos for r, g in self.ativos.items()}


def projetar(t, amostra):
    pessoas = {}
    for p in amostra:
        if p["rastro_id"] is None:
            continue
        x, y = p["posicao"]
        pe = t.projetar((x, y))
        altura = pe[1] - t.projetar((x, y - p["altura"]))[1]
        pessoas[p["rastro_id"]] = Corpo(pe, altura), p["vinculo"] == "continuo"
    return pessoas


def observar(faixa, t, amostras, quadros, regiao, sequencia):
    """Use os RGB a caminho do fluxo, inclusive quando a porta está fechada."""
    maximo = int(faixa.escala * INTERVALO_MAXIMO)
    for i, (pts, rgb) in enumerate(quadros):
        fim = faixa.pts[i + 1] if i + 1 < len(faixa.pts) else faixa.duracao
        if fim - pts > maximo:
            sequencia.amostrar(pts, {})
        elif pts in amostras:
            sequencia.amostrar(pts, projetar(t, amostras[pts]))
        corpos = sequencia.corpos()
        for rastro in regiao.ocultos(rgb, corpos):
            sequencia.interromper(rastro)
            del corpos[rastro]
        anteriores = [g.ultimo for g in sequencia.ativos.values()]
        sequencia.medir(pts, regiao.medir(rgb, corpos, anteriores))
        yield pts, rgb
