"""Observações sintéticas em um quadro de 1 000 × 500 pixels por padrão."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from visao_doca.geometria import Transformacao, zonas
from visao_doca.observacao import linha, metadados, rodape
from visao_doca.video import Faixa


def retangulo(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


DOCA = {
    "vao": retangulo(0.3, 0.1, 0.6, 0.45),
    "direcao_carga": [[0.45, 0.3], [0.45, 0.7]],
    "trabalho": retangulo(0.2, 0.5, 0.65, 0.9),
    "proximidade": retangulo(0.1, 0.45, 0.8, 0.95),
    "mesa": retangulo(0.6, 0.5, 0.95, 0.85),
}
VERSOES = dict.fromkeys(("numpy", "onnxruntime", "ffmpeg", "ffprobe"), "sintetica")


def pessoa(x, y=350, altura=200, largura=60):
    """Centro inferior, altura e largura em pixels."""
    caixa = [(x - largura / 2) / 1000, (y - altura) / 500, (x + largura / 2) / 1000, y / 500]
    return {
        "caixa": caixa, "posicao": [(caixa[0] + caixa[2]) / 2, caixa[3]],
        "altura": caixa[3] - caixa[1], "cortada": 0 in caixa or 1 in caixa,
        # Valores emitidos pelo detector para 0,8 e 0,9 no tensor float32.
        "objeto": 0.800000011920929, "classe_pessoa": 0.8999999761581421,
        "escore": 0.7199999690055847,
    }


def registros(entrada: Path, serie, duracao, *, escala=1000, hz=10, inicio=0, fim=None,
              docas=None, recorte=None, confianca=0.3, iou=0.45, quadro=(1000, 500)):
    vista = {"area_util": [0, 0, 1, 1], "docas": docas or {"A": DOCA}}
    faixa = Faixa(escala, 1201, [], duracao, quadro)
    t = Transformacao.criar(faixa.quadro, vista["area_util"], recorte)
    opcoes = SimpleNamespace(camera="ensaio", hz=hz, inicio=inicio, fim=fim, recorte=recorte,
                             confianca=confianca, iou=iou)
    with patch("visao_doca.observacao.versoes", return_value=VERSOES):
        yield {"metadados": metadados(entrada, opcoes, faixa, vista, t)}
    for pts, pessoas in serie:
        caixas = [dict(p, zonas=zonas(vista["docas"], p["posicao"])) for p in pessoas]
        yield {"pts": pts, "tempo_s": pts / escala, "pessoas": caixas}


def gravar(destino, dados):
    resumo = hashlib.sha256()
    with destino.open("wb") as arquivo:
        for i, item in enumerate(dados):
            registro = linha(item)
            arquivo.write(registro)
            resumo.update(registro)
        arquivo.write(rodape(i, resumo))


def sintetizar(destino, serie, duracao, **opcoes):
    with TemporaryDirectory() as pasta:
        origem = Path(pasta) / "referencia.txt"
        origem.write_bytes(b"referencia sintetica")
        gravar(destino, registros(origem, serie, duracao, **opcoes))
