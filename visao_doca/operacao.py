"""Cruza os diagnósticos locais sem modificar estado, rastros ou ocupações físicas."""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

from .video import Faixa


@dataclass
class Bloco:
    inicio_pts: int
    assinatura: tuple
    repetida: bool = False
    variou: bool = False


def presencas(registros):
    """Separe a incerteza da detecção dos níveis de movimento de rastros.medir."""
    blocos = defaultdict(list)
    visitas = []
    incertas = {}
    for item in registros:
        if item.get("cobertura") == "amostra":
            for p in item["pessoas"]:
                if p["rastro_id"] is None:
                    continue
                serie = blocos[p["rastro_id"]]
                assinatura = (p["posicao"], p["altura"], p["escore"])
                if p["vinculo"] != "continuo":
                    serie.append(Bloco(item["pts"], assinatura))
                else:
                    bloco = serie[-1]
                    if bloco.assinatura == assinatura:
                        bloco.repetida = True
                    else:
                        bloco.variou = True
        if "visita" in item:
            visita = item["visita"]
            visitas.append(visita)
            serie = blocos[visita["rastro_id"]]
            i = bisect_right(serie, visita["inicio_pts"], key=lambda b: b.inicio_pts) - 1
            bloco = serie[i]
            if bloco.repetida and not bloco.variou:
                incertas[visita["id"]] = (
                    "Posição, altura e escore idênticos no vínculo contínuo. "
                    "Não foi possível distinguir uma pessoa de uma detecção sobre objeto fixo."
                )
    return visitas, incertas


def conferir_cobertura(intervalos, duracao):
    fim = 0
    for item in intervalos:
        if item["inicio_pts"] != fim or item["fim_pts"] <= fim:
            raise ValueError("Explicite as lacunas e ordene os intervalos sem sobreposição.")
        fim = item["fim_pts"]
    if fim != duracao:
        raise ValueError("A cobertura dos intervalos difere da duração do vídeo.")


def linha_do_tempo(faixa: Faixa, estados, fluxos):
    """Intercale as mudanças de estado e fluxo da mesma doca nos PTS da faixa."""
    conferir_cobertura(estados, faixa.duracao)
    conferir_cobertura(fluxos, faixa.duracao)
    linha = []
    i = j = inicio = 0
    while inicio < faixa.duracao:
        estado, passagem = estados[i], fluxos[j]
        fim = min(estado["fim_pts"], passagem["fim_pts"])
        porta = estado["porta"]
        sinais = [estado["motivo"]]
        if porta == "fechada":
            fluxo = "nao_se_aplica"
        elif porta == "inconclusiva":
            fluxo = "nao_observavel"
        else:
            fluxo = passagem["fluxo"]
            sinais.extend(passagem["sinais"])
        linha.append({
            "inicio_pts": inicio, "fim_pts": fim,
            "inicio_s": inicio / faixa.escala, "fim_s": fim / faixa.escala,
            "porta": porta, "veiculo": estado["veiculo"], "fluxo": fluxo, "sinais": sinais,
        })
        if fim == estado["fim_pts"]:
            i += 1
        if fim == passagem["fim_pts"]:
            j += 1
        inicio = fim
    return linha
