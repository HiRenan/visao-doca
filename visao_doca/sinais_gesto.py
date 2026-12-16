"""Movimento de pixels nas laterais e na base projetadas no recorte RGB."""

import numpy as np

from .geometria import faixas
from .gestos import Alcance, BLOCOS_MINIMOS, SEM_VISIBILIDADE
from .sinais_doca import componentes, menor_borda


_DISTANTE = object()
_RECUPERACAO = object()
_CONTRASTE_MINIMO = 24
_VIZINHANCA = 0.18


def mascara(x, y, cantos):
    dentro = np.ones(x.shape, dtype=bool)
    for (a, b), (c, d) in zip(cantos, cantos[1:] + cantos[:1]):
        dentro &= (c-a) * (y-b) >= (d-b) * (x-a)
    return dentro


def janela(imagem, corpo):
    # Use o centro da caixa estimada, inclusive a parte abaixo do vão.
    (x, y), altura = corpo
    margem = altura / 10
    esquerda, direita = max(0, round(x - margem)), round(x + margem)
    topo, base = max(0, round(y - altura + margem)), round(y - margem)
    trecho = imagem[topo:base:2, esquerda:direita:2]
    return trecho.sum(axis=2, dtype=np.int16) // 3


def sem_visibilidade(luz, anterior):
    if not luz.size:
        return True
    # Uma cobertura com textura pode substituir quase toda a região de uma vez.
    if anterior is not None and anterior.shape == luz.shape:
        if (np.abs(luz - anterior) >= _CONTRASTE_MINIMO).mean() > 0.8:
            return True
    # Descarte 5% em cada extremo para tolerar ruído de compressão.
    corte = luz.size // 20
    tons = np.partition(luz, (corte, -1 - corte), axis=None)
    return tons[-1 - corte] - tons[corte] < _CONTRASTE_MINIMO


class Regiao:
    def __init__(self, vao, t):
        self.tamanho = t.tamanho
        self.referencia = None
        self.estavel = False
        self.janelas = {}
        self.sem_janela_anterior = set()
        cantos = [t.projetar(p) for p in vao]
        originais = [(x * t.quadro[0], y * t.quadro[1]) for x, y in vao]
        self.valida = min(menor_borda(cantos), menor_borda(originais)) >= 64
        if not self.valida:
            return
        xs, ys = zip(*cantos)
        # Use o centro do pixel, com passo maior nos vãos grandes.
        passo = 2 if menor_borda(cantos) >= 160 else 1
        self.recorte = (slice(max(0, int(min(ys))), min(t.tamanho[1], int(max(ys))), passo),
                        slice(max(0, int(min(xs))), min(t.tamanho[0], int(max(xs))), passo))
        self.y, self.x = np.mgrid[self.recorte]
        x, y = self.x + 0.5, self.y + 0.5
        self.dentro = mascara(x, y, cantos)
        self.faixas = {nome: mascara(x, y, [t.projetar(p) for p in poligono])
                       for nome, poligono in faixas(vao).items() if nome != "centro"}
        self.alvo = self.faixas["base"] | self.faixas["esquerda"] | self.faixas["direita"]
        self.area = self.dentro.sum()

    def ocultos(self, rgb, corpos):
        """Confira o contraste de cada rastro mesmo sem referência estável no vão."""
        anteriores, self.janelas = self.janelas, {}
        if not corpos or not self.valida:
            return set()
        largura, altura = self.tamanho
        imagem = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        perdas = set()
        for rastro, corpo in corpos.items():
            luz = janela(imagem, corpo)
            if sem_visibilidade(luz, anteriores.get(rastro)):
                perdas.add(rastro)
            else:
                self.janelas[rastro] = luz
        self.sem_janela_anterior = self.janelas.keys() - anteriores.keys()
        return perdas

    def localizar(self, linhas, colunas, corpos, anteriores):
        """A mesma região conexa precisa chegar ao corpo e à faixa calibrada."""
        x = self.x[linhas, colunas] + 0.5
        y = self.y[linhas, colunas] + 0.5
        alvo = self.alvo[linhas, colunas]
        proximos = []
        vizinhos = set()
        for rastro, ((a, b), altura) in corpos.items():
            if altura <= 0:
                continue
            # Uma mancha destacada pode recuar junto à pessoa. Exija extensão
            # contínua desde a vizinhança do ponto superior estimado pela caixa.
            dx, dy = (x-a) / altura, (y-b) / altura
            if ((np.abs(dx) <= _VIZINHANCA) & (dy >= -1) & (dy <= 0)).any():
                vizinhos.add(rastro)
            raios = np.hypot(dx, dy + 0.7)
            if raios.min() <= _VIZINHANCA:
                proximos.append((rastro, altura, raios))
        # Só isole a volta de um corpo se a mudança poupar os outros corpos
        # e os últimos alcances. Sobreposição não comprova recuo.
        blocos = frozenset((linhas * self.x.shape[1] + colunas).tolist())
        if not vizinhos or vizinhos & self.sem_janela_anterior:
            if len(vizinhos) > 1 or any(not blocos.isdisjoint(a.blocos) for a in anteriores):
                return None
            return _RECUPERACAO if vizinhos else _DISTANTE
        if len(proximos) != 1 or alvo.sum() < 3:
            return None
        rastro, altura, raios = proximos[0]
        i = np.argmax(raios * alvo)
        if (altura < 40 or raios[i] < 0.20 or raios.max() > 0.82
                or np.ptp(x) * np.ptp(y) > 0.20 * altura**2):
            return None
        nomes = [nome for nome, m in self.faixas.items() if m[linhas[i], colunas[i]]]
        nomes = ["base" if nome == "base" else "lateral " + nome for nome in nomes]
        return rastro, Alcance(" e ".join(nomes), (float(x[i]), float(y[i])), blocos)

    def medir(self, rgb, corpos, anteriores=()):
        if not corpos or not self.valida:
            self.referencia = None
            return None
        largura, altura = self.tamanho
        imagem = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        r, g, b = imagem[self.recorte].astype(np.int16).transpose(2, 0, 1)
        luz = (r + g + b) // 3
        # Um vão sem contraste também pode estar oculto em tons intermediários.
        if (not self.area or np.ptp(luz[self.dentro]) < _CONTRASTE_MINIMO
                or (((luz <= 4) | (luz >= 251)) & self.dentro).sum() > 0.20 * self.area):
            self.referencia = None
            self.janelas.clear()
            return SEM_VISIBILIDADE
        if self.referencia is None:
            self.referencia = luz
            self.estavel = False
            return None
        mudou = (np.abs(luz - self.referencia) >= _CONTRASTE_MINIMO) & self.dentro
        if mudou.sum() > 0.08 * self.area:
            self.referencia = None
            self.janelas.clear()
            return SEM_VISIBILIDADE
        # Exija blocos de 2 × 2 para reduzir ruído de compressão.
        pares = mudou[:-1] & mudou[1:]
        blocos = pares[:, :-1] & pares[:, 1:]
        sinais = {}
        if blocos.sum() >= BLOCOS_MINIMOS:
            sinais = self.alcances(blocos, corpos, anteriores, luz)
        if sinais is None:
            self.referencia = None
        elif not sinais:
            self.referencia = luz
            self.estavel = True
        return sinais

    def alcances(self, blocos, corpos, anteriores, luz):
        rotulos = componentes(blocos, diagonais=True)
        sinais = {}
        for rotulo in np.flatnonzero(np.bincount(rotulos.ravel()) >= BLOCOS_MINIMOS):
            if rotulo == 0:
                continue
            linhas, colunas = np.nonzero(rotulos == rotulo)
            leitura = self.localizar(linhas, colunas, corpos, anteriores)
            if leitura is _DISTANTE:
                continue
            if leitura is _RECUPERACAO:
                # Atualize só os blocos recuperados, mesmo com outro alcance em curso.
                for i, j in ((0, 0), (0, 1), (1, 0), (1, 1)):
                    pontos = linhas + i, colunas + j
                    self.referencia[pontos] = luz[pontos]
                continue
            if not self.estavel or leitura is None or leitura[0] in sinais:
                # Mudança sem localização única. Não confunda a perda com recuo.
                return None
            rastro, alcance = leitura
            sinais[rastro] = alcance
        return sinais
