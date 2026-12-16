"""Referências desenhadas em pixels do quadro original, sem chamar a análise."""

from PIL import ImageDraw, ImageEnhance

from cenas_fluxo import FRENTE, INCLINADA, bloco, fundo
from cenas_presencas import pessoa
from visao_doca.video import Faixa


def caixa(x, y, altura=120):
    return pessoa(x * 1000 / 640, y * 500 / 360, altura * 500 / 360, 26 * 1000 / 640)


def desenhar(imagem, x, y, alcance=0, lado=1, baixo=True, altura=120):
    desenho = ImageDraw.Draw(imagem)
    topo = y - altura
    desenho.ellipse((x-10, topo, x+10, topo+20), fill=(36,)*3)
    desenho.rectangle((x-12, topo+20, x+12, y-48), fill=(25,)*3)
    for dx in (-8, 8):
        desenho.line((x+dx, y-48, x+dx, y), fill=(35,)*3, width=8)
    if alcance:
        ponta = x + lado * (26 + 20 * (alcance - 1))
        nivel = y - 60 + 16 * (alcance - 1) if baixo else y - 84
        desenho.line((x + lado * 10, y-84, ponta, nivel), fill=(16,)*3, width=9)


def faixa(hz=10):
    return Faixa(30000, 36000, list(range(0, 75000, 30000 // hz)), 75000, (640, 360))


def cena(caso, tempos, lado=None, alternar=False, oclusao=None, atraso=0, cobertura=None,
         inicio_gesto=11, faixa_final=None):
    base = fundo(INCLINADA if caso == "perspectiva" else FRENTE,
                 "livre" if caso == "direita" else "fechada")
    for pts in tempos.pts:
        instante = 10 * pts // tempos.escala
        i = instante - atraso
        imagem = base.copy()
        x = {"esquerda": 192, "direita": 448, "canto": 192}.get(caso, 304)
        y = 318 if i < 5 and caso not in ("sem aproximação", "paralela") else 288
        extensao = {0: 1, 1: 2, 2: 1}.get(i - inicio_gesto, 0)
        if caso == "dois":
            extensao = extensao or {15: 1, 16: 2, 17: 1}.get(i, 0)
        if caso == "sem retorno" and i >= 12:
            extensao = 2
        if caso in ("parada", "objeto", "junto", "sem pessoa", "luz", "portão", "longe", "paralela"):
            extensao = 0
        if caso == "paralela":
            x = 180 + 8 * i
        if caso == "longe":
            x, y = 60, 300
        pessoas = []
        if caso != "sem pessoa":
            if caso == "longe" and 10 <= i < 15:
                desenhar(imagem, x, y, altura=84)
                pessoas.append(caixa(x, y, 84))
            else:
                sentido = lado if lado else (-1 if x < 200 else 1)
                if alternar and i == 12:
                    sentido = -sentido
                desenhar(imagem, x, y, extensao, sentido,
                         caso not in ("esquerda", "direita"))
                pessoas.append(caixa(x, y))
        if caso == "dupla":
            desenhar(imagem, 448, y, extensao, baixo=False)
            pessoas.insert(0, caixa(448, y))
        if caso == "vizinha":
            desenhar(imagem, 386, 300)
            pessoas.append(caixa(386, 300))
            if faixa_final and i >= inicio_gesto + 3:
                imagem.paste((16,) * 3, faixa_final)
        if 11 <= i < 14:
            if caso == "luz":
                imagem = ImageEnhance.Brightness(imagem).enhance(1.45)
            if caso == "portão":
                imagem = bloco(imagem, 320, 244 - 12 * (i-11), 448, 16)
            if caso in ("objeto", "sem pessoa"):
                imagem = bloco(imagem, 356 if i == 12 else 344, 235, 12, 12, 16)
            if caso == "junto":
                imagem = bloco(imagem, x+21, 243 if i == 12 else 227, 10, 10, 16)
            if caso == "obstrução":
                imagem = bloco(imagem, 320, 207, 202, 104)
        if oclusao:
            inicio, fim, tom = oclusao
            if inicio <= instante < fim:
                imagem.paste((tom,) * 3, cobertura or (0, 0, *imagem.size))
        yield imagem, pessoas


def breve():
    return [im for im, _ in cena("base", faixa())], {"filtro": "setpts=PTS+12"}


def lateral(caso):
    """O pico persiste enquanto muda a altura fornecida ao detector simulado."""
    base = fundo(FRENTE, "fechada")
    imagens = []
    for i in range(25):
        im = base.copy()
        desenhar(im, 448, 318 if i < 5 else 288)
        d = ImageDraw.Draw(im)
        if caso == "manchas":
            if 11 <= i < 14:
                rect = (464, 210, 496, 218) if i == 12 else (464, 192, 478, 200)
                d.rectangle(rect, fill=(16,) * 3)
        elif 12 <= i < 17:
            d.rectangle((462, 198, 480, 208), fill=(16,) * 3)
            if i >= 13 and (caso == "estático" or i < 16):
                d.rectangle((476, 188, 500, 200), fill=(16,) * 3)
                d.rectangle((476, 206, 492, 222), fill=(16,) * 3)
        imagens.append(im)
    return imagens, {"filtro": "setpts=PTS+12"}


def silhueta(gesto=True):
    """Controle adicional do detector, com roupa e contorno desenhados."""
    base = fundo(FRENTE, "fechada")
    imagens = []
    for i in range(25):
        imagem = base.copy()
        d = ImageDraw.Draw(imagem)
        x, y = 304, 318 if i < 5 else 288
        estende = gesto and 11 <= i < 14
        for lado in (-1, 1):
            d.line((x + lado*6, y-61, x + lado*9, y-28, x + lado*11, y-4),
                   fill="#1a2945", width=11)
            d.ellipse((x + lado*12-8, y-6, x + lado*12+8, y), fill="#171717")
            if lado == -1 or not estende:
                d.line((x + lado*13, y-92, x + lado*18, y-71, x + lado*18, y-54),
                       fill="#a97550", width=6)
        d.ellipse((x-8, y-120, x+8, y-99), fill="#bd8463")
        d.ellipse((x-9, y-121, x+9, y-107), fill="#241c16")
        d.polygon([(x-6, y-101), (x+6, y-101), (x+17, y-96), (x+21, y-82),
                   (x+13, y-80), (x+13, y-57), (x-14, y-57), (x-13, y-80),
                   (x-20, y-83), (x-17, y-96)], fill="#e88a29")
        d.rectangle((x-12, y-70, x+12, y-66), fill="#e8e2ad")
        if estende:
            a, b = (46, 44) if i == 12 else (26, 60)
            d.line((x+12, y-84, x+a, y-b), fill="#101010", width=9)
        imagens.append(imagem)
    return imagens, {"filtro": "setpts=PTS+12"}
