from fractions import Fraction
import json
from pathlib import Path
import unittest

from visao_doca.apresentacao import quadros
from visao_doca.resultado import picos
from visao_doca.video import Faixa


def exemplo(nome):
    arquivo = Path(__file__).resolve().parents[1] / "docs" / "exemplos" / (nome + "-ocorrencias.json")
    return json.loads(arquivo.read_text(encoding="utf-8"), parse_float=Fraction)


class TestApresentacao(unittest.TestCase):
    def conferir(self, nome, esperados, pico):
        dados = exemplo(nome)
        faixa = Faixa(1000, 1200, [0, *esperados], 1000 * dados["duracao_s"])
        self.assertEqual(picos(dados), {"d1": pico})
        for t, por_doca in quadros(dados, faixa):
            if not t:
                continue
            with self.subTest(t=t):
                cena = por_doca["d1"]
                self.assertEqual((cena.linha["porta"], cena.linha["fluxo"],
                                  len({p["rastro_id"] for p, v, m in cena.visitas}),
                                  [o["id"] for o in cena.ocorrencias]), esperados[t * 1000])
                self.assertFalse(cena.marcadores)
                for o in cena.ocorrencias:
                    self.assertEqual(o, next(x for x in dados["ocorrencias"] if x["id"] == o["id"]))
                    self.assertTrue(o["sinais"] and o["confianca"]["justificativa"])

    def test_42_segundos(self):
        espera = ("aberta", "sem_transferencia", 2)
        fechada = ("fechada", "nao_se_aplica")
        self.conferir("com", {
            27999: (*espera, []), 28000: (*espera, ["o2"]), 29999: (*espera, ["o2"]),
            30000: (*espera, ["o1", "o2"]), 31999: (*espera, ["o1", "o2"]),
            32000: ("aberta", "transferencia", 2, []), 37999: (*fechada, 2, []),
            38000: (*fechada, 1, ["o3"]), 39999: (*fechada, 1, ["o3"]), 40000: (*fechada, 0, []),
        }, 2)

    def test_38_segundos(self):
        espera = ("aberta", "sem_transferencia", 1, [])
        duvida = ("inconclusiva", "nao_observavel", 1, [])
        self.conferir("sem", {
            17999: espera, 18000: duvida, 19000: duvida, 20999: duvida, 21000: espera, 37999: espera,
        }, 1)

    def test_primeiro_pts_e_marcador_sem_antecipar_ou_prolongar(self):
        for fim in (31000, 30040, 30000):
            with self.subTest(fim=fim):
                dados = exemplo("com")
                aviso = dict(dados["ocorrencias"][0], fim_s=Fraction(fim, 1000))
                dados["ocorrencias"] = [aviso]
                faixa = Faixa(1000, 1200, [0, 29990, 30060, 30120, 31000], 42000)
                cenas = list(quadros(dados, faixa))
                self.assertEqual([t*1000 for t, _ in cenas], faixa.pts)
                self.assertEqual([t*1000 for t, d in cenas if d["d1"].ocorrencias],
                                 [30060, 30120] if fim == 31000 else [])
                self.assertEqual([(t*1000, o["confirmacao_s"]) for t, d in cenas
                                  for o in d["d1"].marcadores],
                                 [] if fim == 31000 else [(29990, 30)])

    def test_marcador_so_na_doca_certa_no_ultimo_quadro_do_arquivo(self):
        dados = exemplo("com")
        dados["docas"].append(dict(dados["docas"][0], id="outra"))
        dados["ocorrencias"] = [dict(dados["ocorrencias"][0], fim_s=30, limite_fim="arquivo")]
        faixa = Faixa(1000, 0, [0, 29999], 30000)
        (_, inicio), (_, fim) = quadros(dados, faixa)
        self.assertFalse(inicio["d1"].marcadores)
        self.assertEqual(fim["d1"].marcadores, dados["ocorrencias"])
        self.assertFalse(fim["d1"].ocorrencias)
        self.assertFalse(fim["outra"].marcadores or fim["outra"].visitas)
