"""Lote sintético separado dos desenhos de ajuste. Um segundo por cena a 12 Hz."""

import json

import numpy as np
from PIL import Image, ImageDraw

from cenas_docas import gravar


CENAS = (
    "painel", "patio", "bau", "lateral_oculta", "painel_oculto",
    "sem_fundo", "corredor_com_degrau", "moldura", "reflexo",
)


def desenhar(tipo, piso=(70, 64, 58)):
    # Desenhar em uma vista frontal e projetar a imagem inteira no quadrilátero.
    imagem = Image.new("RGB", (300, 300), (83, 96, 100))
    d = ImageDraw.Draw(imagem)
    if tipo in ("painel", "painel_oculto"):
        for y in (45, 104, 153, 220, 273):
            d.rectangle((0, y, 300, y + 8), (160, 182, 177))
        if tipo == "painel_oculto":
            d.rectangle((32, 137, 246, 300), (129, 83, 61))
    elif tipo in ("patio", "sem_fundo"):
        if tipo == "patio":
            d.rectangle((0, 0, 300, 143), (155, 182, 202))
            for x, y in ((0, 52), (68, 70), (133, 22), (195, 81), (238, 38)):
                d.rectangle((x, y, x + 59, 143), (61, 72, 107))
                d.line((x + 8, y + 14, x + 40, y + 14), (185, 165, 122), 9)
        for x, limite in ((103, 28), (193, 269)):
            d.line((x, 147, limite, 299), (217, 185, 86), 8)
    elif tipo == "reflexo":
        d.ellipse((20, 30, 290, 287), (255, 255, 255))
    else:
        corredor = tipo == "corredor_com_degrau"
        d.rectangle((36, 35, 265, 267), (89, 47, 37) if corredor else (31, 46, 64))
        d.rectangle((47, 49, 254, 253), (155, 167, 179))
        if tipo != "moldura":
            d.rectangle((95, 90, 197, 151), (112, 78, 60) if corredor else (85, 95, 95))
            d.polygon([(95, 151), (197, 151), (254, 253), (47, 253)], piso)
        if corredor:
            d.line((47, 49, 95, 90), (87, 60, 50), 5)
            d.line((254, 49, 197, 90), (87, 60, 50), 5)
            d.rectangle((125, 104, 160, 150), (190, 180, 165))
        if tipo == "lateral_oculta":
            d.rectangle((17, 19, 59, 208), (111, 89, 61))
    return imagem


def reserva(entrada, config):
    projetar(entrada, config, (desenhar(tipo) for tipo in CENAS))


def corredor(entrada, config):
    """Mude apenas o piso do corredor no segundo central."""
    original = desenhar("corredor_com_degrau")
    claro = desenhar("corredor_com_degrau", piso=(94, 88, 82))
    projetar(entrada, config, (original, claro, original))


def projetar(entrada, config, imagens):
    vao = [[0.15, 0.16], [0.79, 0.08], [0.83, 0.86], [0.14, 0.92]]
    doca = {
        "vao": vao,
        "trabalho": [[0.15, 0.92], [0.83, 0.86], [0.58, 1]],
        "proximidade": [[0.1, 0.8], [0.88, 0.8], [0.7, 1], [0.2, 1]],
        "direcao_carga": [[0.46, 0.76], [0.49, 0.95]],
    }
    dados = {
        "cameras": {"vista": ["D"]},
        "calibracao": {"vista": {"area_util": [0.04, 0.03, 0.94, 1], "docas": {"D": doca}}},
    }
    config.write_text(json.dumps(dados), encoding="utf-8")
    tamanho = (960, 540)
    sistema = []
    alvos = [(0, 0), (300, 0), (300, 300), (0, 300)]
    for (x, y), (u, v) in zip(np.array(vao) * tamanho, alvos):
        sistema.append([x, y, 1, 0, 0, 0, -x * u, -y * u])
        sistema.append([0, 0, 0, x, y, 1, -x * v, -y * v])
    coeficientes = np.linalg.solve(sistema, np.ravel(alvos))
    quadros = []
    for imagem in imagens:
        quadro = imagem.transform(
            tamanho, Image.Transform.PERSPECTIVE, coeficientes, Image.Resampling.BILINEAR,
            fillcolor=(109, 115, 90),
        )
        quadros.extend([quadro] * 12)
    gravar(entrada, quadros, taxa=12)
