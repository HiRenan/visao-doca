"""Desenhos de controle em coordenadas do vão, sem usar o extrator de sinais."""

import json
import subprocess

from PIL import Image, ImageDraw


RETO = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
INCLINADO = [[0.25, 0.13], [0.71, 0.18], [0.86, 0.82], [0.16, 0.74]]


def projetar(vao, tamanho, vertices):
    def ponto(x, y):
        a, b, c, d = vao
        return tuple(round(dim * (
            (100 - y) * ((100 - x) * a[i] + x * b[i])
            + y * ((100 - x) * d[i] + x * c[i])
        ) / 10000) for i, dim in enumerate(tamanho))

    return [ponto(x, y) for x, y in vertices]


def cena(tipo, tamanho=(400, 300), vao=RETO, brilho=0, fundo=50, *, deslocamento=0):
    imagem = Image.new("L", tamanho, fundo)
    desenho = ImageDraw.Draw(imagem)

    def forma(cor, *vertices):
        desenho.polygon(projetar(vao, tamanho, vertices), fill=cor + brilho)

    def bloco(x0, y0, x1, y1, cor):
        forma(cor, (x0, y0), (x1, y0), (x1, y1), (x0, y1))

    bloco(0, 0, 100, 100, 130)
    if tipo in ("fechada", "sem base", "mascara", "conflito", "centro", "baixo contraste"):
        x = 23 if tipo == "centro" else 0
        for y in (11, 23, 35, 48, 61, 74, 91):
            if tipo == "sem base" and y > 80:
                continue
            bloco(x, y, 100 - x, y + 2, 120 if tipo == "baixo contraste" else 54)
        if tipo == "mascara":
            bloco(31, 20, 66, 98, 176)

    if tipo in ("livre", "passagem", "duvida", "conflito", "parcial", "reflexo"):
        if tipo not in ("duvida", "conflito"):
            # Edifícios e janelas distantes em alturas diferentes.
            for i, x in enumerate((5, 19, 38, 55, 68, 84)):
                y = 13 + (i % 3) * 6
                bloco(x, y, x + 10, 50, 93)
                bloco(x + 2, y + 5, x + 6, y + 12, 197)
        forma(191, (40 + deslocamento, 51), (60 + deslocamento, 51), (90, 100), (10, 100))
        if tipo == "passagem":
            forma(62, (27, 39), (42, 39), (47, 96), (19, 96))
            bloco(30, 25, 40, 41, 87)
        if tipo == "reflexo":
            bloco(20, 8, 65, 96, 255)
        if tipo == "parcial":
            bloco(11, 10, 14, 85, 40)
            bloco(11, 10, 87, 14, 40)

    if tipo in ("veiculo", "moldura", "corredor", "soleira coberta", "lateral coberta"):
        bloco(13, 12, 87, 88, 55)
        bloco(16, 16, 84, 85, 112)
        if tipo != "moldura":
            x0, x1 = 35 + deslocamento, 65 + deslocamento
            bloco(x0, 30, x1, 53, 73)
            forma(179, (x0, 53), (x1, 53), (84, 85), (16, 85))
        if tipo == "corredor":
            forma(179, (x0, 53), (x1, 53), (93, 100), (7, 100))
            bloco(0, 86, 100, 100, 179)
        if tipo == "soleira coberta":
            bloco(0, 84, 100, 100, 150)
        if tipo == "lateral coberta":
            bloco(6, 24, 21, 73, 130)
    if tipo == "saturada":
        bloco(0, 0, 100, 100, 255)
    return imagem.convert("RGB")


def par_com_faixa(tipo, vao=RETO, contraste=26, brilho=0):
    """Mesma cena com e sem um realce entre duas juntas."""
    original = cena(tipo, (640, 360), vao).getchannel("R")
    tons = {130: 100, 54: 100 - contraste}
    normal = original.point(lambda v: tons.get(v, v))
    realce = normal.copy()
    faixa = [(30, 15), (65, 15), (65, 19), (30, 19)]
    ImageDraw.Draw(realce).polygon(projetar(vao, normal.size, faixa), fill=239)
    return tuple(i.point(lambda v: v + brilho).convert("RGB") for i in (normal, realce))


def pintar_faixa(imagem, vao, x, y, u, v, tom):
    vertices = [(x, y), (u, y), (u, v), (x, v)]
    ImageDraw.Draw(imagem).polygon(projetar(vao, imagem.size, vertices), fill=(tom,) * 3)


def ligacoes_externas(vao=RETO, faixa=(65, 67, 40)):
    """Ligue duas marcas pela faixa transversal, pela moldura ou pelas juntas."""
    tamanho = (640, 360)

    def pintar(imagem, tom, esquerda, direita):
        desenho = ImageDraw.Draw(imagem)
        for pontos in (esquerda, direita):
            desenho.polygon(projetar(vao, tamanho, pontos), fill=(tom,) * 3)

    def marcas(imagem):
        pintar(imagem, 201, [(0, 51), (26, 51), (10, 100), (0, 100)],
               [(46, 51), (100, 51), (100, 100), (90, 100)])

    for caso in ("base", "detalhes"):
        lisa = cena("lisa", tamanho, vao)
        marcas(lisa)
        if caso == "base":
            pintar_faixa(lisa, vao, 0, 91, 100, 93, 60)
        else:
            for x in (10, 45, 80):
                pintar_faixa(lisa, vao, x, 15, x + 8, 35, 75)
        ligada = lisa.copy()
        inicio, fim, tom = faixa
        pintar_faixa(ligada, vao, 0, inicio, 100, fim, tom)
        yield caso, lisa, ligada

    moldura = cena("moldura", tamanho, vao).point(lambda v: 100 if v == 130 else v)
    pintar(moldura, 80, [(16, 53), (25, 53), (16, 85)], [(55, 53), (84, 53), (84, 85)])
    cortada = moldura.copy()
    pintar_faixa(cortada, vao, 48, 0, 52, 22, 112)
    yield "moldura", cortada, moldura

    painel = cena("fechada", tamanho, vao)
    pintado = painel.copy()
    marcas(pintado)
    pintar_faixa(pintado, vao, 0, 91, 100, 93, 60)
    yield "painel", painel, pintado


def faixas_curtas(vao=RETO, altura=2):
    """Faça a ligação só entre as pontas e depois interrompa o meio da faixa."""
    for caso, controle, _ in ligacoes_externas(vao):
        if caso == "painel":
            continue
        if caso == "moldura":
            x, y, fim, tom = 27, 53, 53, 205
            corte, volta, fundo = 39, 42, 112
        else:
            pintar_faixa(controle, vao, 46, 45, 100, 51, 201)
            x, y, fim, tom = 26, 51, 46, 55
            corte, volta, fundo = 34, 38, 130
        inteira = controle.copy()
        pintar_faixa(inteira, vao, x, y, fim, y + altura, tom)
        partida = inteira.copy()
        pintar_faixa(partida, vao, corte, y, volta, y + altura, fundo)
        yield caso, controle, inteira, partida


def marcas_no_painel():
    """Mantenha o realce e varie só uma marca, sem apagar as juntas."""
    for tipo, vao, marca in (
        ("conflito", RETO, (0, 40, 100, 44, 72)),
        ("conflito", INCLINADO, (0, 41, 100, 44, 72)),
        ("lisa", RETO, (27, 55, 57, 78, 130)),
        ("sem base", RETO, (0, 90, 100, 91, 86)),
    ):
        _, original = par_com_faixa(tipo, vao, contraste=40)

        if tipo == "lisa":
            for y in (10, 24, 37, 47, 91):
                pintar_faixa(original, vao, 0, y, 100, y + 1, 74)
        alterada = original.copy()
        pintar_faixa(alterada, vao, *marca)
        yield tipo, vao, original, alterada


def apoios_parciais(vao):
    """Varie só a luz afastada ou a largura do trecho espesso."""
    for tipo in ("sem base", "lisa"):
        linhas = (91,) if tipo == "sem base" else (10, 24, 37, 47, 91)
        _, sombra = par_com_faixa(tipo, vao)
        risco = sombra.copy()
        if tipo == "lisa":
            pintar_faixa(risco, vao, 27, 55, 57, 78, 130)
        for y in linhas:
            pintar_faixa(sombra, vao, 0, y, 100, y + 2, 86)
            pintar_faixa(risco, vao, 0, y, 100, y + 1, 74)
        iluminada = sombra.copy()
        pintar_faixa(iluminada, vao, 15, 76 if tipo == "lisa" else 85, 85, 87, 130)
        yield tipo, "mancha", sombra, iluminada
        for x, u in ((20, 80), (0, 65), (35, 100)):
            ampliada = risco.copy()
            for y in linhas:
                pintar_faixa(ampliada, vao, x, y, u, y + 2, 74)
            yield tipo, (x, u), risco, ampliada

    _, sombra = par_com_faixa("sem base", vao)
    pintar_faixa(sombra, vao, 0, 92, 100, 94, 86)
    for tom in (112, 118):
        iluminada = sombra.copy()
        pintar_faixa(iluminada, vao, 0, 85, 100, 87, tom)
        yield "sem base", tom, sombra, iluminada


def marcas_proximas(vao, polaridade=1):
    """Separe as marcas por uma ou duas células de fundo e varie só a luz."""
    _, fundo = par_com_faixa("sem base", vao)
    casos = (("sombra", 2, 14, 88), ("risco", 1, 26, 87), ("centro", 1, 26, 87))
    for tipo, altura, contraste, y in casos:
        marca = fundo.copy()
        tom = 100 - polaridade * contraste
        pintar_faixa(marca, vao, 0, 91, 100, 91 + altura, tom)
        if tipo == "centro":
            pintar_faixa(marca, vao, 20, 91, 80, 93, tom)
        luz, par, afastadas = fundo.copy(), marca.copy(), marca.copy()
        for imagem, inicio in ((luz, y), (par, y), (afastadas, y - 1)):
            pintar_faixa(imagem, vao, 0, inicio, 100, inicio + 2, 100 + polaridade * 14)
        yield tipo, marca, luz, par, afastadas


def marcas_na_borda(vao, polaridade, inicio=83, fundo=87, fim=90):
    """Deixe uma célula de fundo entre duas marcas de sentidos opostos."""
    _, isolada = par_com_faixa("sem base", vao)
    pintar_faixa(isolada, vao, 0, fundo + 1, 100, fim, 100 - polaridade * 14)
    par = isolada.copy()
    pintar_faixa(par, vao, 0, inicio, 100, fundo, 100 + polaridade * 14)
    return isolada, par


def transicao_interna(vao, polaridade=1, refletida=False, passo=7):
    """Separe as marcas de 18 e 14 níveis por uma célula de fundo."""
    _, fixa = par_com_faixa("sem base", vao)
    y = 90 if refletida else 85
    pintar_faixa(fixa, vao, 0, y, 100, y + 2, 100 - polaridade * 18)
    par = fixa.copy()
    y = 85 if refletida else 88
    pintar_faixa(par, vao, 0, y, 100, y + 4, 100 + polaridade * 14)
    pintar_faixa(par, vao, 0, 88, 100, 89, 100 + polaridade * passo)
    return fixa, par


def marcas_no_patamar(vao, polaridade=1, refletida=False):
    """Ponha um risco ou uma luz do outro lado da marca de 18 níveis."""
    luz = 100 + polaridade * 14
    _, par = transicao_interna(vao, polaridade, refletida)
    risco = par.copy()
    y = 93 if refletida else 83
    pintar_faixa(risco, vao, 0, y, 100, y + 1, luz)
    yield "risco", par, risco

    def iluminar(imagem, abaixo, suavizar):
        y = 91 if abaixo else 83
        pintar_faixa(imagem, vao, 0, y, 100, y + 4, luz)
        if suavizar:
            entrada = 91 if abaixo else 86
            pintar_faixa(imagem, vao, 0, entrada, 100, entrada + 1, 100 + polaridade * 7)

    _, fixa = par_com_faixa("sem base", vao)
    pintar_faixa(fixa, vao, 0, 88, 100, 90, 100 - polaridade * 18)
    for tipo in ("direta", "suavizada"):
        vizinha = fixa.copy()
        iluminar(vizinha, abaixo=not refletida, suavizar=tipo == "suavizada")
        ambas = vizinha.copy()
        iluminar(ambas, abaixo=refletida, suavizar=True)
        yield tipo, vizinha, ambas


def luz_em_dois_saltos(vao, saida, polaridade=1, refletida=False, sem=None):
    """Separe duas luzes por uma faixa fraca e varie a saída de uma delas."""
    _, imagem = par_com_faixa("sem base", vao)

    def faixa(y, fim, contraste):
        if refletida:
            y, fim = 175 - fim, 175 - y  # Reflexão em torno do centro da linha 87.
        pintar_faixa(imagem, vao, 0, y, 100, fim, 100 + polaridade * contraste)

    if sem != "fixa":
        faixa(79 if refletida else 77, 84, 14)
    if sem != "central":
        faixa(85, 87, -18)
    if sem != "variavel":
        faixa(88, 89, 7)
        faixa(89, 91, 22)
        for y, contraste in enumerate(saida, 91):
            faixa(y, y + 1, contraste)
        faixa(91 + len(saida), 97, 0)
    return imagem


def luz_com_pico_na_ponta(vao, polaridade=1):
    """Prolongue a saída da luz e varie só a última amostra de retorno."""
    luz = luz_em_dois_saltos(vao, (7, 7, 7), polaridade, refletida=True)
    pintar_faixa(luz, vao, 0, 70, 100, 76, 100)
    pintar_faixa(luz, vao, 0, 76, 100, 84, 100 + polaridade * 7)
    pintar_faixa(luz, vao, 0, 74, 100, 75, 100 - polaridade * 4)
    pico = luz.copy()
    pintar_faixa(pico, vao, 0, 72, 100, 73, 100 + polaridade * 11)
    return luz, pico


def base_com_junta_distante(vao, contraste=14, polaridade=1, refletida=False):
    """Varie o realce sem alterar a base nem a junta além do fundo."""
    imagens = par_com_faixa("sem base", vao)
    perfil = (-6, -16, -26, -26, -7, 0, 14, 14)
    inicio, junta = 83, 74
    if refletida:
        perfil = perfil[::-1]
        inicio, junta = 84, 96
    for imagem in imagens:
        for y, valor in enumerate(perfil, inicio):
            pintar_faixa(imagem, vao, 0, y, 100, y + 1, 100 + polaridade * valor)
        pintar_faixa(imagem, vao, 0, junta, 100, junta + 2, 100 - polaridade * contraste)
    return imagens


def base_suavizada(vao, polaridade=1):
    """Preserve o patamar de contraste 26 e acrescente uma sombra vizinha."""
    _, base = par_com_faixa("sem base", vao)
    for y, contraste in enumerate((7, 26, 26, 16, 6), start=90):
        pintar_faixa(base, vao, 0, y, 100, y + 1, 100 - polaridade * contraste)
    sombra = base.copy()
    pintar_faixa(sombra, vao, 0, 86, 100, 88, 100 - polaridade * 14)
    return base, sombra


def gravar(entrada, imagens, taxa=10, filtro="null"):
    largura, altura = imagens[0].size
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{largura}x{altura}", "-r", str(taxa), "-i", "pipe:0",
        "-vf", filtro, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "0",
        "-threads", "1", "-fps_mode", "passthrough", "-video_track_timescale", "30000",
        str(entrada),
    ], input=b"".join(imagem.tobytes() for imagem in imagens), check=True, timeout=30)


def duas_docas(entrada, config):
    """MP4 de 4,9 s, com PTS inicial em 1,2 s e uma lacuna no meio da abertura."""
    docas = {}
    for lado, (nome, vao) in enumerate((("A", RETO), ("B", INCLINADO))):
        docas[nome] = {
            "vao": [[(lado + x) / 2, y] for x, y in vao],
            "trabalho": [[(lado + x) / 2, y] for x, y in ((0.1, 0.9), (0.9, 0.9), (0.5, 1))],
            "proximidade": [[(lado + x) / 2, y] for x, y in ((0, 0.8), (1, 0.8), (0.5, 1))],
            "direcao_carga": [[(lado + 0.5) / 2, 0.7], [(lado + 0.5) / 2, 0.95]],
        }
    dados = {
        "cameras": {"ensaio": ["A", "B"]},
        "calibracao": {"ensaio": {"area_util": [0, 0, 1, 1], "docas": docas}},
    }
    config.write_text(json.dumps(dados), encoding="utf-8")
    imagens = []
    direita = cena("veiculo", (320, 240), INCLINADO, brilho=17)
    for tipo, quantidade in (
        ("fechada", 8), ("livre", 8), ("passagem", 2), ("livre", 7),
        ("veiculo", 8), ("duvida", 8), ("fechada", 2),
    ):
        quadro = Image.new("RGB", (640, 240))
        quadro.paste(cena(tipo, (320, 240)), (0, 0))
        quadro.paste(direita, (320, 0))
        imagens.extend([quadro] * quantidade)
    gravar(entrada, imagens, filtro=r"setpts=PTS+12+gte(N\,6)+5*gte(N\,35)")
