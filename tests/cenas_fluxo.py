"""Cenas artificiais em pixels, sem consultar as medições da análise de fluxo."""

from PIL import ImageDraw

from cenas_docas import cena


FRENTE = {
    "vao": [[0.15, 0.08], [0.85, 0.08], [0.85, 0.70], [0.15, 0.70]],
    "direcao_carga": [[0.5, 0.45], [0.5, 0.92]],
}
INCLINADA = {
    "vao": [[0.22, 0.13], [0.74, 0.18], [0.84, 0.73], [0.16, 0.63]],
    "direcao_carga": [[0.4, 0.43], [0.60, 0.93]],
}


def fundo(doca=FRENTE, tipo="livre", tamanho=(640, 360)):
    return cena(tipo, tamanho, doca["vao"])


def bloco(imagem, x, y, largura=68, altura=18, cor=99):
    quadro = imagem.copy()
    desenho = ImageDraw.Draw(quadro)
    w, h = largura // 2, altura // 2
    desenho.rectangle((x - w, y - h, x + w, y + h), fill=(cor,) * 3)
    return quadro


def travessia(imagem, inversa=False):
    quadros = [bloco(imagem, 320, y) for y in range(222, 283, 6)]
    return quadros[::-1] if inversa else quadros


def paralelo(imagem):
    quadros = []
    for x in range(132, 510, 28):
        quadro = imagem.copy()
        desenho = ImageDraw.Draw(quadro)
        desenho.ellipse((x - 7, 183, x + 7, 198), fill=(75,) * 3)
        desenho.polygon([(x - 13, 198), (x + 13, 198), (x + 10, 242), (x - 10, 242)],
                         fill=(103,) * 3)
        quadros.append(quadro)
    return quadros


def espera():
    base = fundo()
    # A circulação central mantém as arestas laterais da abertura expostas.
    return [base] * 74 + paralelo(base)[4:11] + [base] * 74, {"taxa": 5}


def obstrucao():
    base = fundo()
    return [base] * 10 + [bloco(base, 320, 252, 270, 90)] * 6 + [base] * 10, {}


def ida_e_volta():
    base = fundo()
    imagens = ([base] * 12 + travessia(base) + [base] * 5 + travessia(base, True)
               + [base] * 9 + [fundo(tipo="fechada")] * 8)
    return imagens, {"filtro": r"setpts=PTS+12+gte(N\,8)"}
