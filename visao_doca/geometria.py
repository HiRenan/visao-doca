"""Coordenadas relativas às bordas do quadro original, antes do recorte."""

from dataclasses import dataclass
from itertools import combinations, pairwise

from . import ErroProcessamento
from .processamento import docas_da_camera


LADO = 640
ZONAS = ("trabalho", "proximidade", "mesa")
Ponto = tuple[float, float]


def coordenadas(valores, quantidade):
    return (
        isinstance(valores, list) and len(valores) == quantidade
        and all(type(v) in (float, int) and 0 <= v <= 1 for v in valores)
    )


def retangulo(valores):
    return coordenadas(valores, 4) and valores[0] < valores[2] and valores[1] < valores[3]


def dentro(ponto, area):
    return area[0] <= ponto[0] <= area[2] and area[1] <= ponto[1] <= area[3]


def orientacao(a, b, p):
    cruzado = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    return 0 if abs(cruzado) < 1e-12 else (1 if cruzado > 0 else -1)


def no_segmento(a, b, p):
    return orientacao(a, b, p) == 0 and all(
        min(i, j) <= k <= max(i, j) for i, j, k in zip(a, b, p)
    )


def cruzam(a, b, c, d):
    return (
        no_segmento(a, b, c) or no_segmento(a, b, d)
        or no_segmento(c, d, a) or no_segmento(c, d, b)
        or (orientacao(a, b, c) * orientacao(a, b, d) < 0
            and orientacao(c, d, a) * orientacao(c, d, b) < 0)
    )


def validar_regiao(nome, pontos, area):
    if (not isinstance(pontos, list)
            or not all(coordenadas(p, 2) and dentro(p, area) for p in pontos)
            or len(set(map(tuple, pontos))) != len(pontos)):
        raise ErroProcessamento(f"Use pontos distintos dentro da área útil em {nome}.")
    if nome == "direcao_carga":
        if len(pontos) != 2:
            raise ErroProcessamento("Informe origem e destino em direcao_carga.")
        return

    n = len(pontos)
    if nome == "vao" and n != 4:
        raise ErroProcessamento("Informe exatamente quatro vértices em vao.")
    if n < 3:
        raise ErroProcessamento(f"Informe pelo menos três vértices em {nome}.")

    giros = [orientacao(pontos[i - 2], pontos[i - 1], pontos[i]) for i in range(n)]
    if nome == "vao":
        if min(giros) > 0:
            a, b, c, d = pontos
            esquerda = max(a[0], d[0]) < min(b[0], c[0])
            topo = max(a[1], b[1]) < min(c[1], d[1])
            if esquerda and topo:
                return
        raise ErroProcessamento(
            "Informe um vão convexo em sentido horário a partir do canto superior esquerdo."
        )

    if 0 in giros:
        raise ErroProcessamento(f"Evite três vértices consecutivos alinhados em {nome}.")
    lados = list(pairwise(pontos + pontos[:1]))
    for i, j in combinations(range(n), 2):
        if j - i not in (1, n - 1) and cruzam(*lados[i], *lados[j]):
            raise ErroProcessamento(f"Confira os lados que se cruzam em {nome}.")


def calibracao(dados: dict, camera: str) -> dict:
    ids = docas_da_camera(dados, camera)
    vistas = dados.get("calibracao")
    if (not isinstance(vistas, dict) or camera not in vistas
            or not all(c.strip() and c.isprintable() and c in dados["cameras"] for c in vistas)):
        raise ErroProcessamento("Confira os identificadores de câmera em calibracao e cameras.")
    vista = vistas[camera]
    if not isinstance(vista, dict) or not retangulo(vista.get("area_util")):
        raise ErroProcessamento("Informe area_util como [x0, y0, x1, y1] entre 0 e 1.")
    docas = vista.get("docas")
    if not isinstance(docas, dict) or set(docas) != set(ids):
        raise ErroProcessamento("Os IDs de docas em calibracao devem coincidir com os de cameras.")
    obrigatorias = {"vao", "trabalho", "proximidade", "direcao_carga"}
    for doca in docas.values():
        if not isinstance(doca, dict) or set(doca) not in (obrigatorias, obrigatorias | {"mesa"}):
            raise ErroProcessamento(
                "Cada doca requer vao, trabalho, proximidade, direcao_carga e, se visível, mesa."
            )
        for nome, pontos in doca.items():
            validar_regiao(nome, pontos, vista["area_util"])
    return {"area_util": vista["area_util"], "docas": docas}


def contem(poligono, ponto):
    # Um raio horizontal muda de lado a cada cruzamento. A borda pertence à zona.
    x, y = ponto
    interior = False
    for a, b in pairwise(poligono + poligono[:1]):
        if no_segmento(a, b, ponto):
            return True
        if (a[1] > y) != (b[1] > y):
            if x < a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]):
                interior = not interior
    return interior


def zonas(docas: dict, ponto: Ponto) -> dict:
    resultado = {}
    for doca, regioes in docas.items():
        nomes = [z for z in ZONAS if z in regioes and contem(regioes[z], ponto)]
        if nomes:
            resultado[doca] = nomes
    return resultado


def juntas_distribuidas(juntas):
    return len(juntas) >= 3 and juntas[0] < 45 <= juntas[-1] and juntas[-1] - juntas[0] >= 35


def faixas(vao: list) -> dict:
    def entre(a, b, fracao):
        return tuple(i + (j - i) * fracao for i, j in zip(a, b))

    a, b, c, d = vao
    e, f = entre(a, b, 0.2), entre(a, b, 0.8)
    g, h = entre(d, c, 0.8), entre(d, c, 0.2)
    return {
        "esquerda": [a, e, h, d],
        "centro": [e, f, g, h],
        "direita": [f, b, c, g],
        "base": [entre(a, d, 0.85), entre(b, c, 0.85), c, d],
    }


@dataclass(frozen=True)
class Transformacao:
    quadro: tuple[int, int]
    recorte: tuple[int, int, int, int]
    tamanho: tuple[int, int]

    @classmethod
    def criar(cls, quadro, area, recorte):
        if recorte is None:
            recorte = area
        if not retangulo(recorte) or not dentro(recorte[:2], area) or not dentro(recorte[2:], area):
            raise ErroProcessamento("Informe --recorte X0 Y0 X1 Y1 dentro da área útil.")
        bordas = tuple(round(v * eixo) for v, eixo in zip(recorte, quadro * 2))
        x0, y0, x1, y1 = bordas
        largura, altura = x1 - x0, y1 - y0
        if min(largura, altura) <= 0:
            raise ErroProcessamento("Recorte vazio em pixels. Confira os limites.")
        maior = max(largura, altura)
        tamanho = tuple(max(1, eixo * LADO // maior) for eixo in (largura, altura))
        return cls(quadro, bordas, tamanho)

    def projetar(self, ponto: Ponto) -> Ponto:
        x0, y0, x1, y1 = self.recorte
        x, y = ponto
        return ((x * self.quadro[0] - x0) * self.tamanho[0] / (x1 - x0),
                (y * self.quadro[1] - y0) * self.tamanho[1] / (y1 - y0))

    def original(self, ponto: Ponto) -> Ponto:
        x0, y0, x1, y1 = self.recorte
        x, y = ponto
        return ((x0 + x * (x1 - x0) / self.tamanho[0]) / self.quadro[0],
                (y0 + y * (y1 - y0) / self.tamanho[1]) / self.quadro[1])
