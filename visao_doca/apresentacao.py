"""Seleciona os sinais já medidos no instante de apresentação de cada quadro."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction

from .avisos import espera, segundos


@dataclass
class Cena:
    linha: dict = field(default_factory=dict)
    espera_desde: Fraction | None = None
    visitas: list = field(default_factory=list)
    ocorrencias: list = field(default_factory=list)
    marcadores: list = field(default_factory=list)


def quadros(dados, faixa):
    """Associe intervalos a índices só depois de comparar os tempos exatos."""
    entradas = defaultdict(list)

    def indice(t):
        return bisect_left(faixa.pts, segundos(t) * faixa.escala)

    def agendar(inicio, fim, doca, campo, item):
        if inicio < fim:
            entradas[inicio].append((fim, doca, campo, item))

    for d in dados["docas"]:
        inicio_espera = None
        for t in d["linha_do_tempo"]:
            if not espera(t):
                inicio_espera = None
            elif inicio_espera is None:
                inicio_espera = segundos(t["inicio_s"])
            agendar(indice(t["inicio_s"]), indice(t["fim_s"]), d["id"], "linha", (t, inicio_espera))
    for p in dados["presencas"]:
        for v in p["visitas"]:
            for m in v["movimento"]:
                agendar(indice(m["inicio_s"]), indice(m["fim_s"]),
                        p["doca_id"], "visitas", (p, v, m))
    for o in dados["ocorrencias"]:
        inicio, fim = indice(o["inicio_s"]), indice(o["fim_s"])
        confirmado = indice(o["confirmacao_s"]) if o["confirmacao_s"] is not None else inicio
        if inicio < fim <= confirmado:
            agendar(fim - 1, fim, o["doca_id"], "marcadores", o)
        else:
            agendar(confirmado, fim, o["doca_id"], "ocorrencias", o)

    ativos = []
    for i, pts in enumerate(faixa.pts):
        ativos = [item for item in ativos if item[0] > i]
        ativos.extend(entradas.get(i, ()))
        cenas = {d["id"]: Cena() for d in dados["docas"]}
        for _, doca, campo, item in ativos:
            if campo == "linha":
                cenas[doca].linha, cenas[doca].espera_desde = item
            else:
                getattr(cenas[doca], campo).append(item)
        for cena in cenas.values():
            cena.ocorrencias.sort(key=lambda o: o["inicio_s"])
        yield Fraction(pts, faixa.escala), cenas
