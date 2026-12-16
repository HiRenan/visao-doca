from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cenas_presencas import DOCA, pessoa, sintetizar
from visao_doca import avisos, rastros
from visao_doca.intervalos import Leitura, resumir
from visao_doca.leitura_observacoes import Observacoes
from visao_doca.operacao import linha_do_tempo, presencas
from visao_doca.video import Faixa


LIVRE = Leitura("aberta", False, "Piso livre em perspectiva.")
VEICULO = Leitura("aberta", True, "Compartimento visível.")
INCERTA = Leitura("aberta", None, "Falta contexto do veículo.")
FECHADA = Leitura("fechada", None, "Painel até a base.")


def fluxo(inicio, fim, valor):
    return {"inicio_pts": inicio, "fim_pts": fim, "fluxo": valor, "sinais": [valor]}


def observar(serie, faixa, hz=10, docas=None):
    with TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "sinais.jsonl"
        sintetizar(caminho, serie, faixa.duracao, escala=faixa.escala, hz=hz, docas=docas)
        with caminho.open("rb") as arquivo:
            return list(rastros.medir(Observacoes(arquivo)))


def medir(faixa, registros, estado=VEICULO):
    estados = resumir(faixa, [estado] * len(faixa.pts))["intervalos"]
    linha = linha_do_tempo(faixa, estados, [fluxo(0, faixa.duracao, "sem_transferencia")])
    visitas, incertas = presencas(iter(registros))
    return avisos.medir("A", Fraction(faixa.duracao, faixa.escala), linha, visitas,
                        escala_pts=faixa.escala, deteccoes_incertas=incertas)


class TestPresencas(unittest.TestCase):
    def test_trinta_e_um_segundos_com_mesa_entre_doze_e_dezenove(self):
        faixa = Faixa(1000, 1201, list(range(0, 31000, 100)), 31000)
        serie = [(t, [pessoa(600 if 12000 <= t < 19000 else 599)]) for t in faixa.pts]
        registros = observar(serie, faixa)
        visitas, incertas = presencas(registros)
        self.assertFalse(incertas)
        self.assertEqual({v["rastro_id"] for v in visitas}, {"r1"})
        self.assertEqual({v["zona"]: (v["inicio_s"], v["fim_s"]) for v in visitas},
                         {"proximidade": (0, 31), "trabalho": (0, 31), "mesa": (12, 19)})
        medidas = medir(faixa, registros, LIVRE)
        self.assertEqual(medidas.resumo["espera_s"], 31)
        self.assertEqual(medidas.resumo["ocupacao_s"], 31)
        self.assertEqual(medidas.resumo["ocupacao_simultanea_s"], 0)
        trechos, = medidas.permanencias.values()
        self.assertEqual([(t.inicio_s, t.fim_s) for t in trechos], [(0, 12), (19, Fraction(309, 10))])
        aviso, = avisos.decidir(medidas)
        self.assertEqual((aviso["tipo"], aviso["inicio_s"], aviso["confirmacao_s"], aviso["fim_s"]),
                         ("espera_doca", 0, 30, 31))

    def test_borda_da_mesa_corta_a_contagem_sem_mudar_as_tres_zonas(self):
        faixa = Faixa(1000, 1201, list(range(0, 42100, 100)), 42100)
        serie = [(t, [pessoa(600 if 12000 <= t < 22000 else 599)]) for t in faixa.pts]
        registros = observar(serie, faixa)
        medidas = medir(faixa, registros, LIVRE)
        resumo = {r["resumo"]["zona"]: r["resumo"]["ocupacao_s"] for r in registros if "resumo" in r}
        self.assertEqual(resumo, {"proximidade": 42.1, "trabalho": 42.1, "mesa": 10})
        self.assertEqual(medidas.resumo["ocupacao_s"], Fraction(421, 10))
        self.assertEqual(medidas.resumo["ocupacao_simultanea_s"], 0)
        espera, pessoa_parada = avisos.decidir(medidas)
        self.assertEqual(espera["confirmacao_s"], 30)
        self.assertEqual((pessoa_parada["inicio_s"], pessoa_parada["confirmacao_s"]), (22, 42))
        self.assertEqual((pessoa_parada["fim_s"], pessoa_parada["limite_fim"]), (42, "lacuna"))

    def test_ponto_comum_as_duas_bordas_nao_gera_aviso_pessoal(self):
        faixa = Faixa(1000, 1201, list(range(0, 31100, 100)), 31100)
        doca = dict(DOCA, mesa=DOCA["proximidade"])
        serie = [(t, [pessoa(100, altura=200 + t % 3)]) for t in faixa.pts]
        registros = observar(serie, faixa, docas={"A": doca})
        visitas, incertas = presencas(registros)
        self.assertFalse(incertas)
        self.assertCountEqual([v["zona"] for v in visitas], ["proximidade", "mesa"])
        aviso, = avisos.decidir(medir(faixa, registros, LIVRE))
        self.assertEqual(aviso["tipo"], "espera_doca")

    def test_mesmo_ponto_a_dez_e_trinta_hz_com_variacao_na_altura(self):
        for hz in (10, 30):
            with self.subTest(hz=hz):
                passo = 30000 // hz
                faixa = Faixa(30000, 1201, list(range(0, 600001, passo)), 600000 + passo)
                serie = [(t, [pessoa(500, altura=200 + i % 2)]) for i, t in enumerate(faixa.pts)]
                registros = observar(serie, faixa, hz)
                aviso, = avisos.decidir(medir(faixa, registros))
                self.assertEqual((aviso["inicio_s"], aviso["confirmacao_s"], aviso["fim_s"]),
                                 (0, 20, 20))

    def test_deteccao_rigida_e_pessoa_indistinguivel_preservam_movimento(self):
        faixa = Faixa(1000, 1201, list(range(0, 32000, 100)), 32000)
        registros = observar([(t, [pessoa(500)]) for t in faixa.pts], faixa)
        visitas, incertas = presencas(registros)
        visita, = [v for v in visitas if v["zona"] == "proximidade"]
        self.assertIn("escore", incertas[visita["id"]])
        self.assertEqual(visita["movimento"][0]["nivel"], "pouco")
        medidas = medir(faixa, registros, LIVRE)
        self.assertEqual(medidas.resumo["ocupacao_s"], 32)
        aviso, = avisos.decidir(medidas)
        self.assertEqual(aviso["tipo"], "espera_doca")

    def test_retomada_nao_herda_evidencia_do_rastro_anterior(self):
        faixa = Faixa(1000, 1201, list(range(0, 43100, 100)), 43100)
        serie = [(t, [] if t == 21000 else [pessoa(500 + (t < 21000 and t % 3))])
                 for t in faixa.pts]
        registros = observar(serie, faixa)
        visitas, incertas = presencas(registros)
        antes, depois = [v for v in visitas if v["zona"] == "proximidade"]
        self.assertEqual(antes["rastro_id"], depois["rastro_id"])
        self.assertNotIn(antes["id"], incertas)
        self.assertIn(depois["id"], incertas)
        medidas = medir(faixa, registros)
        aviso, = avisos.decidir(medidas)
        self.assertEqual((aviso["visita_id"], aviso["fim_s"]), (antes["id"], Fraction(209, 10)))
        self.assertEqual(medidas.resumo["ocupacao_s"], 43)


class TestLinha(unittest.TestCase):
    def test_mantem_estado_da_porta_quando_so_o_fluxo_fica_oculto(self):
        faixa = Faixa(1000, 1201, list(range(0, 64000, 100)), 64000)
        leituras = [LIVRE] * 400 + [INCERTA] * 10 + [VEICULO] * 210 + [FECHADA] * 20
        estados = resumir(faixa, leituras)["intervalos"]
        fluxos = [fluxo(0, 18000, "sem_transferencia"), fluxo(18000, 21000, "nao_observavel"),
                  fluxo(21000, 38000, "sem_transferencia"), fluxo(38000, 42000, "transferencia"),
                  fluxo(42000, 64000, "sem_transferencia")]
        linha = linha_do_tempo(faixa, estados, fluxos)
        self.assertEqual([(t["inicio_pts"], t["fluxo"]) for t in linha], [
            (0, "sem_transferencia"), (18000, "nao_observavel"), (21000, "sem_transferencia"),
            (38000, "transferencia"), (40000, "transferencia"), (41000, "transferencia"),
            (42000, "sem_transferencia"), (62000, "nao_se_aplica"),
        ])
        self.assertEqual(linha[1]["porta"], "aberta")
        self.assertIsNone(linha[4]["veiculo"])
        self.assertNotIn("sem_transferencia", linha[-1]["sinais"])
        medidas = avisos.medir("A", 64, linha, escala_pts=faixa.escala)
        self.assertEqual(avisos.decidir(medidas), [])
        resumo = medidas.resumo
        self.assertEqual((resumo["espera_s"], resumo["pausa_com_veiculo_s"],
                          resumo["operacao_s"], resumo["fluxo_inconclusivo_s"]), (35, 20, 4, 3))
        self.assertEqual(sum(resumo["estado_s"].values()), 64)

    def test_lacuna_de_pts_e_ausencia_de_fluxo_nao_sustentam_espera(self):
        faixa = Faixa(1000, 1201, [*range(0, 18100, 100), *range(21000, 39000, 100)], 39000)
        estados = resumir(faixa, [LIVRE] * len(faixa.pts))["intervalos"]
        linha = linha_do_tempo(faixa, estados, [fluxo(0, 39000, "sem_transferencia")])
        self.assertEqual(linha[1]["fluxo"], "nao_observavel")
        self.assertEqual(avisos.decidir(avisos.medir("A", 39, linha, escala_pts=1000)), [])
        with self.assertRaises(ValueError):
            linha_do_tempo(faixa, estados, [fluxo(0, 10000, "sem_transferencia")])
