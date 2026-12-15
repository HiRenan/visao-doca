"""Estabilidade da porta e do veículo em tempo de apresentação, sem interpolação."""

from bisect import bisect_left
from fractions import Fraction
from itertools import pairwise
from math import ceil
from typing import NamedTuple

from . import ErroProcessamento
from .video import Faixa


class Leitura(NamedTuple):
    porta: str
    veiculo: bool | None
    motivo: str


PERSISTENCIA = Fraction(1, 2)
INTERVALO_MAXIMO = Fraction(1, 4)
LACUNA = Leitura("inconclusiva", None, "Lacuna entre imagens ou no fim da gravação.")
ESTADOS = ("fechada", "aberta_com_veiculo", "aberta_sem_veiculo", "inconclusivo")


def categoria(porta, veiculo):
    if porta == "fechada":
        return "fechada"
    if veiculo is None:
        return "inconclusivo"
    return "aberta_com_veiculo" if veiculo else "aberta_sem_veiculo"


def confirmacao(faixa, inicio, fim):
    # Primeiro PTS com pelo menos meio segundo de evidência contínua.
    alvo = faixa.pts[inicio] + ceil(faixa.escala * PERSISTENCIA)
    indice = bisect_left(faixa.pts, alvo, inicio, fim)
    return faixa.pts[indice] if indice < fim else None


def sequencias(leituras, inicio, fim, chave):
    while inicio < fim:
        valor = chave(leituras[inicio])
        proximo = inicio + 1
        while proximo < fim and chave(leituras[proximo]) == valor:
            proximo += 1
        yield inicio, proximo, valor
        inicio = proximo


def resumir(faixa: Faixa, leituras: list[Leitura]) -> dict:
    if len(leituras) != len(faixa.pts) or not leituras:
        raise ErroProcessamento("A contagem de leituras não corresponde aos PTS do vídeo.")
    tempos = faixa.pts + [faixa.duracao]
    maximo = int(faixa.escala * INTERVALO_MAXIMO)
    observacoes = [
        LACUNA if tempos[i + 1] - tempos[i] > maximo else leitura
        for i, leitura in enumerate(leituras)
    ]
    trechos = []
    totais = dict.fromkeys(ESTADOS, 0)
    # Uma troca ou perda do sinal do veículo não interrompe uma abertura visível.
    for a, b, porta in sequencias(observacoes, 0, len(observacoes), lambda item: item.porta):
        confirma_porta = confirmacao(faixa, a, b) if porta != "inconclusiva" else None
        for i, j, leitura in sequencias(observacoes, a, b, lambda item: item):
            motivo = leitura.motivo
            confirma_veiculo = None
            if porta != "inconclusiva" and confirma_porta is None:
                motivo = "Porta sem persistência suficiente. " + motivo
            elif leitura.veiculo is not None:
                confirma_veiculo = confirmacao(faixa, i, j)
                if confirma_veiculo is None:
                    motivo = "Veículo sem persistência suficiente. " + motivo
            avaliada = porta if confirma_porta is not None else "inconclusiva"
            veiculo = leitura.veiculo if confirma_veiculo is not None else None
            estado = categoria(avaliada, veiculo)
            totais[estado] += tempos[j] - tempos[i]
            trecho = {"estado": estado, "porta": avaliada, "veiculo": veiculo, "motivo": motivo}
            for campo, pts in (
                ("inicio", tempos[i]), ("fim", tempos[j]),
                ("inicio_porta", tempos[a] if porta != "inconclusiva" else None),
                ("confirmacao_porta", confirma_porta), ("confirmacao_veiculo", confirma_veiculo),
            ):
                trecho[campo + "_pts"] = pts
                trecho[campo + "_s"] = pts / faixa.escala if pts is not None else None
            trechos.append(trecho)

    trechos[0]["limite_inicio"] = trechos[-1]["limite_fim"] = "arquivo"
    for anterior, atual in pairwise(trechos):
        incerto = "inconclusivo" in (anterior["estado"], atual["estado"])
        anterior["limite_fim"] = atual["limite_inicio"] = "lacuna" if incerto else "observado"
    return {
        "intervalos": trechos,
        "estado_pts": totais,
        "estado_s": {estado: duracao / faixa.escala for estado, duracao in totais.items()},
    }
