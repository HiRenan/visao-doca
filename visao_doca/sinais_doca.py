"""Medições heurísticas em uma grade percentual interna ao vão calibrado."""

from math import dist

import numpy as np

from .geometria import Transformacao


def menor_borda(pontos):
    return min(dist(p, q) for p, q in zip(pontos, pontos[1:] + pontos[:1]))


class Grade:
    def __init__(self, vao, t: Transformacao):
        originais = [(x * t.quadro[0], y * t.quadro[1]) for x, y in vao]
        cantos = [t.projetar(p) for p in vao]
        self.menor = min(menor_borda(originais), menor_borda(cantos))
        self.tamanho = t.tamanho
        # Mesma interpolação das faixas da calibração, nos centros das células.
        a, b, c, d = np.asarray(cantos)
        u = (np.arange(3, 97) + 0.5) / 100
        topo = a + (b - a) * u[:, None]
        base = d + (c - d) * u[:, None]
        pontos = topo + (base - topo) * u[:, None, None]
        self.completa = bool(((pontos >= 0) & (pontos < t.tamanho)).all())
        self.x, self.y = np.moveaxis(pontos.astype(int), 2, 0)

    def medir(self, rgb: bytes) -> dict:
        medidas = {"menor_borda_px": self.menor, "grade_completa": self.completa}
        if self.menor < 48 or not self.completa:
            return medidas
        largura, altura = self.tamanho
        quadro = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        r, g, b = quadro[self.y, self.x].astype(np.float32).transpose(2, 0, 1)
        luz = np.zeros((100, 100), dtype=np.float32)
        luz[3:97, 3:97] = 0.299 * r + 0.587 * g + 0.114 * b
        medidas.update(medir_luz(luz))
        limiar = max(10, 0.18 * medidas["contraste"])
        # Não deixar sombras ou marcações de fora da margem entrarem nas diferenças.
        gx = np.zeros_like(luz)
        gy = np.zeros_like(luz)
        gx[3:97, 4:96] = luz[3:97, 5:97] - luz[3:97, 3:95]
        gy[4:96, 3:97] = luz[5:97, 3:97] - luz[3:95, 3:97]
        dx, dy = np.abs(gx), np.abs(gy)
        horizontais = (dy >= limiar) & (dy > 2 * dx)
        verticais = (dx >= limiar) & (dx > 2 * dy)
        inclinadas = (dx >= limiar) & (dy >= 0.15 * dx) & (dy <= 1.5 * dx)
        bordas = (dx >= limiar) | (dy >= limiar)
        medidas.update({
            "densidade_bordas": [float(bordas[a:b, 3:97].mean()) for a, b in ((3, 56), (56, 83))],
            "painel": painel(alargar(horizontais)),
            "esquerda": obliqua(inclinadas & (gx * gy > 0)),
            "direita": obliqua(inclinadas & (gx * gy < 0), direita=True),
            "contorno": contorno(horizontais, verticais, gy),
            "detalhe_fundo": [float(p.mean()) for p in np.array_split(bordas[10:50, 3:97], 3, axis=1)],
        })
        return medidas


def medir_luz(luz):
    def contraste(regiao):
        minimo, maximo = np.percentile(regiao, [1, 99])
        return float(maximo - minimo)

    regioes = {}
    for nome, x in (("esquerda", slice(3, 20)), ("centro", slice(20, 80)), ("direita", slice(80, 97))):
        for faixa, y in (("painel", slice(3, 85)), ("base", slice(85, 97))):
            parte = luz[y, x]
            regioes[faixa + "_" + nome] = {
                "contraste": contraste(parte),
                "extremos": float(((parte <= 4) | (parte >= 251)).mean()),
            }
    return {"contraste": contraste(luz[3:97, 3:97]), "regioes": regioes}


def alargar(mascara):
    """Aceitar um desvio transversal de uma célula ao medir o apoio."""
    ampliada = mascara.copy()
    ampliada[1:] |= mascara[:-1]
    ampliada[:-1] |= mascara[1:]
    return ampliada


def painel(horizontais):
    apoio = np.array([horizontais[:, a:b].mean(axis=1) for a, b in ((3, 20), (20, 80), (80, 97))])
    continuo = (apoio[0] >= 0.75) & (apoio[1] >= 0.85) & (apoio[2] >= 0.75)
    juntas = []
    for y in range(8, 84):
        if continuo[y] and not continuo[y - 1] and (not juntas or y - juntas[-1] >= 7):
            juntas.append(y)
    return {
        "juntas_y": juntas,
        "apoio_maximo": apoio[:, 8:84].max(axis=1).tolist(),
        "apoio_base": apoio[:, 85:97].max(axis=1).tolist(),
        "base_continua": bool(continuo[85:97].any()),
    }


# Retas em meia imagem, a partir de x na linha 82. Espelhar a direita permite
# comparar os dois lados com a mesma família de inclinações.
_X, _INCLINACAO = np.meshgrid(np.arange(3, 50), np.arange(5, 23) / 20)
_DENTRO = _X + 26 * _INCLINACAO < 50
_X, _INCLINACAO = _X[_DENTRO], _INCLINACAO[_DENTRO]
_Y = np.arange(56, 97)
_COLUNAS = np.rint(_X[:, None] + (82 - _Y) * _INCLINACAO[:, None]).astype(int)


def obliqua(bordas, direita=False):
    if direita:
        bordas = bordas[:, ::-1]
    # O apoio fora da metade ou do vão vale zero, inclusive na extensão até a base.
    meia = bordas[:, :50]
    pontos = alargar(alargar(meia.T)).T
    colunas = np.clip(_COLUNAS, 0, 49)
    apoio = pontos[_Y, colunas] & (_COLUNAS >= 3) & (_COLUNAS < 50)
    # Em empates de cobertura, preferir a reta com mais pontos exatos.
    exatos = meia[_Y, colunas]
    melhor = int((apoio[:, :27].sum(axis=1) * 28 + exatos[:, :27].sum(axis=1)).argmax())
    x = int(_X[melhor])
    return {
        "x82": 99 - x if direita else x,
        "inclinacao": float(_INCLINACAO[melhor]) * (1 if direita else -1),
        "apoio": float(apoio[melhor, :27].mean()),
        "apoio_base": float(apoio[melhor, 29:].mean()),
    }


def apoio_com_tolerancia(bordas):
    # Exigir metade da linha na posição exata antes de aceitar desvios.
    exato = bordas.mean(axis=1)
    return np.where(exato >= 0.5, alargar(bordas).mean(axis=1), exato)


def contorno(horizontais, verticais, gy):
    # Em duas bordas igualmente fortes escolher sempre a mais externa.
    colunas = apoio_com_tolerancia(verticais[28:79].T)
    x0 = 6 + int(colunas[6:26].argmax())
    x1 = 94 - int(colunas[94:74:-1].argmax())
    faixa = horizontais[:, x0:x1 + 1]
    linhas = apoio_com_tolerancia(faixa)
    y0 = 5 + int(linhas[5:29].argmax())
    y1 = 93 - int(linhas[93:79:-1].argmax())
    # Verificar os quatro encontros, não só o comprimento dos lados isolados.
    cantos = all(
        horizontais[y - 1:y + 2, x - 2:x + 3].any() and verticais[y - 2:y + 3, x - 1:x + 2].any()
        for x in (x0, x1) for y in (y0, y1)
    )
    # Uma obstrução pode criar uma única transição no lugar da soleira.
    # Procurar também a outra borda da faixa, com sentido oposto.
    sinal = gy[:, x0:x1 + 1]
    positiva = alargar(faixa & (sinal > 0))
    negativa = alargar(faixa & (sinal < 0))
    retorno = max(
        float(((positiva[y] & negativa[y1]) | (negativa[y] & positiva[y1])).mean())
        for y in range(80, 97) if 2 <= abs(y - y1) <= 10
    )
    return {
        "x0": x0, "x1": x1, "y0": y0, "y1": y1,
        "laterais": [float(colunas[x0]), float(colunas[x1])],
        "travessas": [float(linhas[y0]), float(linhas[y1])],
        "cantos": cantos, "borda_oposta_soleira": retorno,
    }
