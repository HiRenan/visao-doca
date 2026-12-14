"""Conferência local da calibração no espaço da entrada do detector."""

from math import atan2, cos, sin

from . import ErroProcessamento
from .amostragem import Amostras, quadros_rgb
from .geometria import LADO, faixas


CORES = {
    "esquerda": "#ffa600", "direita": "#ffa600", "centro": "#ffec57", "base": "#ff5454",
    "trabalho": "#00edff", "proximidade": "#70ff58", "mesa": "#fd78db",
}


def projetar(entrada, destino, escala, vista, t):
    try:
        from PIL import Image, ImageDraw
    except (ImportError, OSError):
        raise ErroProcessamento("Instale Pillow para projetar. Consulte o README.") from None

    primeiro = Amostras(escala, [0], "select='eq(n,0)'")
    (_, rgb), = quadros_rgb(entrada, t, primeiro)
    imagem = Image.frombytes("RGB", t.tamanho, rgb)
    desenho = ImageDraw.Draw(imagem)
    for doca in vista["docas"].values():
        regioes = faixas(doca["vao"]) | doca
        for nome, cor in CORES.items():
            pontos = regioes.get(nome)
            if pontos:
                vertices = [t.projetar(p) for p in pontos]
                contorno = vertices + vertices[:1]
                desenho.line(contorno, fill="black", width=4)
                desenho.line(contorno, fill=cor, width=2)

        a, b = map(t.projetar, doca["direcao_carga"])
        angulo = atan2(b[1] - a[1], b[0] - a[0])
        pontas = [(b[0] - 12 * cos(angulo + d), b[1] - 12 * sin(angulo + d)) for d in (-0.5, 0.5)]
        for cor, espessura in (("black", 5), ("white", 2)):
            desenho.line([a, b], fill=cor, width=espessura)
            desenho.line([pontas[0], b, pontas[1]], fill=cor, width=espessura)

    # Desenhar antes de completar o quadrado corta as linhas na borda do recorte.
    quadro = Image.new("RGB", (LADO, LADO), (114, 114, 114))
    quadro.paste(imagem)
    quadro.save(destino, format="PNG")
