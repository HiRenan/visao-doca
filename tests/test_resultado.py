from copy import deepcopy
from fractions import Fraction
import json
import unittest

from test_avisos import aberto, movimento, visita
from visao_doca.resultado import montar, picos
from visao_doca.video import Faixa


def resultado(visitas, incertas=None):
    faixa = Faixa(1000, 1200, list(range(0, 45000, 100)), 45000)
    linhas = {"A": [aberto(0, 45)], "B": [aberto(0, 45, veiculo=True)]}
    return montar("sintetico", faixa, linhas, visitas, incertas or {})


class TestResultado(unittest.TestCase):
    def test_recorta_so_proximidade_e_movimento_da_mesma_pessoa_e_doca(self):
        visitas = [
            visita(0, 45, limite_inicio="arquivo", limite_fim="arquivo",
                   movimento=[movimento(0, 13), movimento(13, 24), movimento(24, 45)]),
            visita(0, 45, "trabalho", nome="v2"),
            visita(12, 23, "mesa", nome="v3"),
            visita(0, 45, "mesa", "r2", "v4"),
            visita(0, 45, "mesa", nome="v5", doca="B"),
        ]
        antes = deepcopy(visitas)
        dados = resultado(visitas)
        self.assertEqual(visitas, antes)
        self.assertEqual(picos(dados), {"A": 2, "B": 1})
        self.assertIsNone(dados["parametros"]["pausa_entre_visitas_s"])
        self.assertEqual([(p["zona"], p["duracao_ativa_s"]) for p in dados["presencas"]], [
            ("critica", 12), ("critica", 22), ("circulacao", 45),
            ("mesa", 11), ("mesa", 45), ("mesa", 45),
        ])
        publicadas = [p["visitas"][0] for p in dados["presencas"]]
        self.assertEqual(len({v["id"] for v in publicadas}), 6)
        self.assertEqual([(v["limite_inicio"], v["limite_fim"]) for v in publicadas[:2]],
                         [("arquivo", "observado"), ("observado", "arquivo")])
        self.assertEqual([(m["inicio_s"], m["fim_s"]) for v in publicadas[:2]
                          for m in v["movimento"]], [(0, 12), (23, 24), (24, 45)])
        self.assertIn("trabalho", str(publicadas[2]["movimento"][0]["sinais"]))
        espera, pessoa = dados["ocorrencias"]
        self.assertEqual((espera["id"], espera["tipo"], espera["confirmacao_s"]),
                         ("o1", "espera_doca", 30))
        self.assertEqual((pessoa["id"], pessoa["visita_id"], pessoa["inicio_s"],
                          pessoa["confirmacao_s"], pessoa["fim_s"]),
                         ("o2", publicadas[1]["id"], 23, 43, 45))
        a, b = dados["docas"]
        self.assertEqual(a["resumo"]["ocupacao_simultanea_s"], 45)
        self.assertEqual(b["resumo"]["pausa_com_veiculo_s"], 45)
        self.assertEqual(b["resumo"]["ocupacao_simultanea_s"], 0)

    def test_pico_sem_somar_sobreposicoes_ou_encontro_em_um_unico_instante(self):
        dados = resultado([visita(0, 20, "trabalho", "r2", "v1"),
                           visita(5, 15, "mesa", "r2", "v2"),
                           visita(20, 45, "mesa", "r1", "v3")])
        self.assertEqual(picos(dados), {"A": 1, "B": 0})
        for doca, total in zip(dados["docas"], (45, 0)):
            resumo = doca["resumo"]
            self.assertEqual((resumo["ocupacao_s"], resumo["ocupacao_simultanea_s"]), (total, 0))
            self.assertEqual(sum(resumo["estado_s"].values()), 45)

    def test_incerta_nao_alerta_depois_do_recorte_e_preserva_movimento(self):
        dados = resultado([visita(0, 45), visita(21, 23, "mesa", nome="v2", limite_fim="lacuna")],
                          {"v1": "Detecção incerta."})
        self.assertEqual([o["tipo"] for o in dados["ocorrencias"]], ["espera_doca"])
        a, b, mesa = dados["presencas"]
        self.assertEqual(b["visitas"][0]["limite_inicio"], "lacuna")
        for p in (a, b):
            m, = p["visitas"][0]["movimento"]
            self.assertEqual(m["nivel"], "pouco")
            self.assertIn("Detecção incerta.", m["sinais"])

    def test_pts_exatos_no_limiar_e_campos_publicos(self):
        faixa = Faixa(30000, 36000, [0, 1001, 601001], 602002)
        linha = dict(aberto(0, 602002 / 30000), inicio_pts=0, fim_pts=602002)
        m = dict(movimento(1001 / 30000, 601001 / 30000), inicio_pts=1001, fim_pts=601001,
                 altura_inicial_px=57)
        v = visita(m["inicio_s"], m["fim_s"], inicio_pts=1001, fim_pts=601001, movimento=[m])
        dados = montar("teste", faixa, {"A": [linha]}, [v], {})
        aviso, = dados["ocorrencias"]
        self.assertEqual(aviso["confirmacao_s"], Fraction(601001, 30000))
        self.assertEqual(aviso["confirmacao_s"], aviso["fim_s"])
        texto = json.dumps(dados, default=float, allow_nan=False)
        for campo in ("_pts", "_px", "pico"):
            self.assertNotIn(campo, texto)
        self.assertEqual(json.loads(texto)["versao"], "1.0")

    def test_lacuna_de_pessoas_preserva_espera_e_seus_sinais(self):
        faixa = Faixa(1000, 0, list(range(0, 31000, 100)), 31000)
        linha = aberto(0, 31)
        amostras = {0: {}, 500: None, 1500: None, 2500: {}, 30000: None}
        dados = montar("sintético", faixa, {"A": [linha]}, [], {}, amostras)
        doca, = dados["docas"]
        self.assertEqual([(t["inicio_s"], t["fim_s"]) for t in doca["linha_do_tempo"]
                          if "Lacuna" in str(t["sinais"])], [(0.5, 2.5), (30, 31)])
        self.assertEqual(doca["resumo"]["espera_s"], 31)
        aviso, = dados["ocorrencias"]
        self.assertEqual(aviso["sinais"], linha["sinais"])
        self.assertEqual(aviso["confirmacao_s"], 30)
