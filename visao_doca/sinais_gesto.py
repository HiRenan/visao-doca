"""Movimento de pixels nas laterais e na base projetadas no recorte RGB."""

import numpy as np

from .geometria import faixas
from .gestos import Alcance, BLOCOS_MINIMOS, SEM_VISIBILIDADE
from .sinais_doca import componentes, menor_borda


def mascara(x, y, cantos):
    dentro = np.ones(x.shape, dtype=bool)
    for (a, b), (c, d) in zip(cantos, cantos[1:] + cantos[:1]):
        dentro &= (c-a) * (y-b) >= (d-b) * (x-a)
    return dentro


class Regiao:
    def __init__(self, vao, t):
        self.tamanho = t.tamanho
        self.referencia = None
        self.estavel = False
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

    def localizar(self, linhas, colunas, corpos):
        """A mesma região conexa precisa chegar ao corpo e à faixa calibrada."""
        x = self.x[linhas, colunas] + 0.5
        y = self.y[linhas, colunas] + 0.5
        alvo = self.alvo[linhas, colunas]
        if alvo.sum() < 3:
            return None
        proximos = []
        for rastro, ((a, b), altura) in corpos.items():
            if altura <= 0:
                continue
            # Uma mancha destacada pode recuar junto à pessoa. Exija extensão
            # contínua desde a vizinhança do ponto superior estimado pela caixa.
            raios = np.hypot((x-a) / altura, (y-b) / altura + 0.7)
            if raios.min() <= 0.18:
                proximos.append((rastro, altura, raios))
        if len(proximos) != 1:
            return None
        rastro, altura, raios = proximos[0]
        i = np.argmax(raios * alvo)
        if (altura < 40 or raios[i] < 0.20 or raios.max() > 0.82
                or np.ptp(x) * np.ptp(y) > 0.20 * altura**2):
            return None
        nomes = [nome for nome, m in self.faixas.items() if m[linhas[i], colunas[i]]]
        nomes = ["base" if nome == "base" else "lateral " + nome for nome in nomes]
        # Índices na mesma grade local em todos os quadros da doca.
        blocos = frozenset((linhas * self.x.shape[1] + colunas).tolist())
        return rastro, Alcance(" e ".join(nomes), (float(x[i]), float(y[i])), blocos)

    def medir(self, rgb, corpos):
        if not corpos or not self.valida:
            self.referencia = None
            return None
        largura, altura = self.tamanho
        imagem = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        r, g, b = imagem[self.recorte].astype(np.int16).transpose(2, 0, 1)
        luz = (r + g + b) // 3
        # Um vão sem contraste também pode estar oculto em tons intermediários.
        if (not self.area or np.ptp(luz[self.dentro]) < 24
                or (((luz <= 4) | (luz >= 251)) & self.dentro).sum() > 0.20 * self.area):
            self.referencia = None
            return SEM_VISIBILIDADE
        if self.referencia is None:
            self.referencia = luz
            self.estavel = False
            return None
        mudou = (np.abs(luz - self.referencia) >= 24) & self.dentro
        if mudou.sum() > 0.08 * self.area:
            self.referencia = None
            return SEM_VISIBILIDADE
        # Exija blocos de 2 × 2 para reduzir ruído de compressão.
        pares = mudou[:-1] & mudou[1:]
        blocos = pares[:, :-1] & pares[:, 1:]
        if blocos.sum() < BLOCOS_MINIMOS:
            self.referencia = luz
            self.estavel = True
            return {}
        if not self.estavel:
            self.referencia = None
            return None
        rotulos = componentes(blocos, diagonais=True)
        sinais = {}
        for rotulo in np.flatnonzero(np.bincount(rotulos.ravel()) >= BLOCOS_MINIMOS):
            if rotulo == 0:
                continue
            leitura = self.localizar(*np.nonzero(rotulos == rotulo), corpos)
            if leitura is None or leitura[0] in sinais:
                # Mudança sem localização única. Não confunda a perda com recuo.
                self.referencia = None
                return None
            rastro, alcance = leitura
            sinais[rastro] = alcance
        return sinais
