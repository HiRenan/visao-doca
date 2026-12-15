"""Confere o JSONL de observar sem consultar o vídeo ou executar o detector."""

from dataclasses import dataclass
from fractions import Fraction
import hashlib
from itertools import combinations
import json
from math import isfinite, ulp
import re
from struct import Struct

from . import ErroProcessamento
from .geometria import Transformacao, calibracao, coordenadas, dentro, retangulo, zonas
from .observacao import SHA256, rodape
from .processamento import sem_repeticoes


REAL32 = Struct("f")


def float32(valor):
    return REAL32.unpack(REAL32.pack(valor))[0]


@dataclass(frozen=True)
class Amostragem:
    # Em passos da gravação. O recorte pode cair entre dois passos.
    escala: int
    duracao: int
    inicio: Fraction
    fim: Fraction
    periodo: Fraction


def exigir(condicao, parte):
    if not condicao:
        raise ErroProcessamento(f"Observações inválidas. Confira {parte}.")


def objeto(registro):
    try:
        dados = json.loads(registro.decode("utf-8"), object_pairs_hook=sem_repeticoes)
    except (ValueError, RecursionError):
        raise ErroProcessamento("Confira o JSONL de observações em UTF-8.") from None
    exigir(isinstance(dados, dict), "o objeto de cada linha")
    return dados


def campos(dados, nomes):
    return isinstance(dados, dict) and dados.keys() == set(nomes.split())


def texto(valor):
    return isinstance(valor, str) and valor.strip() and valor.isprintable()


def numero(valor):
    return type(valor) in (int, float) and isfinite(valor)


def inteiros(valores, tamanho):
    return (isinstance(valores, list) and len(valores) == tamanho
            and all(type(v) is int for v in valores))


def conferir_cabecalho(meta):
    exigir(campos(meta, "formato camera calibracao video amostragem transformacao detector versoes")
           and meta["formato"] == "observacoes-1", "o formato observacoes-1")
    video = meta["video"]
    exigir(campos(video, "sha256 quadro_px escala_pts primeiro_pts duracao_pts")
           and isinstance(video["sha256"], str) and re.fullmatch("[0-9a-f]{64}", video["sha256"])
           and inteiros(video["quadro_px"], 2) and min(video["quadro_px"]) > 0
           and type(video["primeiro_pts"]) is int
           and type(video["escala_pts"]) is int and video["escala_pts"] > 0
           and type(video["duracao_pts"]) is int and video["duracao_pts"] > 0, "o vídeo e a escala")
    escala, duracao = video["escala_pts"], video["duracao_pts"]
    a = meta["amostragem"]
    exigir(campos(a, "hz inicio_s fim_s") and all(map(numero, a.values())) and a["hz"] > 0,
           "a amostragem")
    inicio = Fraction(str(a["inicio_s"])) * escala
    # Ao omitir --fim, observar grava o quociente arredondado em ponto flutuante.
    # Recupere o inteiro original inclusive se o arredondamento ultrapassar o fim.
    fim = (Fraction(duracao) if a["fim_s"] == duracao / escala
           else Fraction(str(a["fim_s"])) * escala)
    exigir(0 <= inicio < fim <= duracao, "o intervalo de amostragem")

    camera, vista = meta["camera"], meta["calibracao"]
    exigir(texto(camera) and campos(vista, "area_util docas") and isinstance(vista["docas"], dict),
           "a câmera e a calibração")
    calibracao({"cameras": {camera: list(vista["docas"])}, "calibracao": {camera: vista}}, camera)
    t = meta["transformacao"]
    exigir(campos(t, "versao recorte recorte_px redimensionado_px") and type(t["versao"]) is int
           and t["versao"] == 2 and retangulo(t["recorte"]), "a transformação de versão 2")
    prevista = Transformacao.criar(tuple(video["quadro_px"]), vista["area_util"], t["recorte"])
    exigir(inteiros(t["recorte_px"], 4) and tuple(t["recorte_px"]) == prevista.recorte
           and inteiros(t["redimensionado_px"], 2) and tuple(t["redimensionado_px"]) == prevista.tamanho,
           "o recorte em pixels")

    d = meta["detector"]
    exigir(campos(d, "modelo sha256 provedor confianca iou") and d["modelo"] == "YOLOX-S"
           and d["sha256"] == SHA256 and d["provedor"] == "CPUExecutionProvider"
           and numero(d["confianca"]) and 0 < d["confianca"] <= 1
           and numero(d["iou"]) and 0 <= d["iou"] <= 1, "os parâmetros do detector")
    exigir(campos(meta["versoes"], "numpy onnxruntime ffmpeg ffprobe")
           and all(map(texto, meta["versoes"].values())), "as versões da observação")
    return Amostragem(escala, duracao, inicio, fim, escala / Fraction(str(a["hz"])))


def conferir_pessoa(p, area, docas, minimo):
    exigir(campos(p, "caixa posicao altura cortada objeto classe_pessoa escore zonas")
           and retangulo(p["caixa"]) and coordenadas(p["posicao"], 2)
           and numero(p["altura"]) and type(p["cortada"]) is bool, "os campos de pessoa")
    a, b, c, d = p["caixa"]
    toca = any(x == borda for x, borda in zip(p["caixa"], area))
    exigir(dentro((a, b), area) and dentro((c, d), area) and p["cortada"] == toca
           and p["posicao"] == [(a + c) / 2, d] and p["altura"] == d - b,
           "a caixa e a posição da pessoa")
    exigir(p["zonas"] == zonas(docas, p["posicao"]), "as zonas da pessoa")
    exigir(all(numero(p[k]) and 0 < p[k] <= 1 for k in ("escore", "objeto", "classe_pessoa")),
           "os escores da pessoa")
    # No tensor, os dois fatores já estão em float32 antes da multiplicação.
    produto = float32(p["objeto"]) * float32(p["classe_pessoa"])
    escore = float32(p["escore"])
    exigir(escore > 0 and escore == float32(produto) and escore >= float32(minimo),
           "o escore da pessoa")


def conferir_sobreposicoes(pessoas, limite):
    # O recorte e a mudança de escala nos dois eixos preservam a IoU.
    # Nenhum par mantido pelo detector pode exceder o limite, em qualquer ordem.
    if limite == 1:
        return
    for a, b in combinations((p["caixa"] for p in pessoas), 2):
        exigir(a != b, "a duplicata de caixas (IoU igual a 1)")
        dx = min(a[2], b[2]) - max(a[0], b[0])
        dy = min(a[3], b[3]) - max(a[1], b[1])
        if dx <= 0 or dy <= 0:
            continue
        la, ha = a[2] - a[0], a[3] - a[1]
        lb, hb = b[2] - b[0], b[3] - b[1]
        intersecao = dx * dy
        if intersecao <= limite * (la * ha + lb * hb - intersecao):
            continue

        # Transformacao.original faz quatro operações por borda. Admita até
        # quatro unidades da última posição por borda, duas bordas por eixo.
        ex = 8 * ulp(max(a[2], b[2]))
        ey = 8 * ulp(max(a[3], b[3]))
        minima = max(0, dx - ex) * max(0, dy - ey)
        maxima = (la + ex) * (ha + ey) + (lb + ex) * (hb + ey) - minima
        exigir(minima <= limite * maxima, "a sobreposição das caixas (IoU)")


class Observacoes:
    def __init__(self, arquivo):
        self.arquivo = arquivo
        registro = arquivo.readline()
        self.resumo = hashlib.sha256(registro)
        cabecalho = objeto(registro)
        exigir(campos(cabecalho, "metadados"), "o cabeçalho")
        self.meta = cabecalho["metadados"]
        self.amostragem = conferir_cabecalho(self.meta)
        quadro = self.meta["video"]["quadro_px"]
        recorte = self.meta["transformacao"]["recorte_px"]
        self.area = tuple(x / eixo for x, eixo in zip(recorte, quadro * 2))

    def amostras(self):
        a = self.amostragem
        detector = self.meta["detector"]
        anterior = -1
        total = 0
        for registro in self.arquivo:
            item = objeto(registro)
            if "amostras" in item:
                exigir(total and registro == rodape(total, self.resumo) and not self.arquivo.read(1),
                       "a contagem, o SHA-256 e o fim do arquivo")
                self.origem = item
                return
            exigir(campos(item, "pts tempo_s pessoas") and isinstance(item["pessoas"], list),
                   "os campos da amostra")
            pts = item["pts"]
            exigir(type(pts) is int and a.inicio <= pts < a.fim
                   and (total or a.inicio or pts == 0)
                   and numero(item["tempo_s"]) and item["tempo_s"] == pts / a.escala, "os PTS e tempos")
            periodo = (pts - a.inicio) // a.periodo
            exigir(periodo > anterior, "a ordem e os períodos dos PTS")
            anterior = periodo
            for p in item["pessoas"]:
                conferir_pessoa(p, self.area, self.meta["calibracao"]["docas"], detector["confianca"])
            conferir_sobreposicoes(item["pessoas"], detector["iou"])
            self.resumo.update(registro)
            total += 1
            yield pts, item["pessoas"]
        raise ErroProcessamento("Observações incompletas. Confira o rodapé do JSONL.")
