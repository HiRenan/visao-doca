from importlib.util import find_spec
import unittest

from visao_doca import ErroProcessamento
from visao_doca.estados import decidir
from visao_doca.geometria import Transformacao
from visao_doca.intervalos import Leitura, resumir
from visao_doca.video import Faixa


FECHADA = Leitura("fechada", None, "Painel")
LIVRE = Leitura("aberta", False, "Piso")
VEICULO = Leitura("aberta", True, "Compartimento")
INCERTA = Leitura("aberta", None, "Sem contexto")
OCULTA = Leitura("inconclusiva", None, "Oclusão")


class TestTempo(unittest.TestCase):
    def conferir(self, faixa, leituras, esperados):
        resultado = resumir(faixa, leituras)
        trechos = resultado["intervalos"]
        self.assertEqual(
            [(t["inicio_pts"], t["fim_pts"], t["estado"]) for t in trechos], esperados,
        )
        totais = resultado["estado_pts"]
        self.assertEqual(sum(totais.values()), faixa.duracao)
        self.assertEqual(set(totais), {
            "fechada", "aberta_com_veiculo", "aberta_sem_veiculo", "inconclusivo",
        })
        self.assertEqual(trechos[0]["limite_inicio"], "arquivo")
        self.assertEqual(trechos[-1]["limite_fim"], "arquivo")
        return trechos

    def test_mesmos_instantes_a_dez_e_trinta_quadros_por_segundo(self):
        for fps in (10, 30):
            with self.subTest(fps=fps):
                faixa = Faixa(30000, 3000, list(range(0, 90000, 30000 // fps)), 90000)
                trechos = self.conferir(faixa, [FECHADA] * fps + [LIVRE] * fps + [VEICULO] * fps, [
                    (0, 30000, "fechada"), (30000, 60000, "aberta_sem_veiculo"),
                    (60000, 90000, "aberta_com_veiculo"),
                ])
                self.assertEqual(trechos[0]["confirmacao_porta_pts"], 15000)
                self.assertEqual(trechos[1]["limite_inicio"], "observado")
                self.assertEqual(trechos[2]["inicio_porta_pts"], 30000)
                self.assertEqual(trechos[2]["confirmacao_porta_pts"], 45000)
                self.assertEqual(trechos[2]["confirmacao_veiculo_pts"], 75000)

    def test_abertura_continua_apesar_de_duvida_e_troca_curta_de_veiculo(self):
        faixa = Faixa(1000, 0, list(range(0, 1500, 100)), 1500)
        trechos = self.conferir(faixa, [LIVRE] * 3 + [INCERTA] * 4 + [VEICULO] * 6 + [LIVRE] * 2, [
            (0, 300, "inconclusivo"), (300, 700, "inconclusivo"),
            (700, 1300, "aberta_com_veiculo"), (1300, 1500, "inconclusivo"),
        ])
        for t in trechos:
            self.assertEqual(t["porta"], "aberta")
            self.assertEqual(t["confirmacao_porta_pts"], 500)
        self.assertIsNone(trechos[0]["veiculo"])
        self.assertIsNone(trechos[-1]["confirmacao_veiculo_pts"])
        self.assertEqual(trechos[2]["confirmacao_veiculo_pts"], 1200)

    def test_lacuna_nao_empresta_tempo_e_ultimo_quadro_longo(self):
        faixa = Faixa(1000, 1200, [0, 250, 500, 620, 1300, 1500, 1700, 1800], 2200)
        trechos = self.conferir(faixa, [FECHADA] * 8, [
            (0, 620, "fechada"), (620, 1300, "inconclusivo"),
            (1300, 1800, "inconclusivo"), (1800, 2200, "inconclusivo"),
        ])
        self.assertEqual(trechos[0]["limite_fim"], "lacuna")
        self.assertEqual(trechos[2]["limite_inicio"], "lacuna")
        self.assertIsNone(trechos[2]["confirmacao_porta_pts"])
        self.assertIn("lacuna", trechos[-1]["motivo"].lower())

    def test_oclusao_e_corte_antes_de_confirmar(self):
        faixa = Faixa(1001, 77, [0, 200, 400, 500, 600, 800, 1000, 1100, 1101], 1150)
        trechos = self.conferir(faixa, [FECHADA] * 4 + [OCULTA] + [FECHADA] * 4, [
            (0, 600, "inconclusivo"), (600, 800, "inconclusivo"), (800, 1150, "inconclusivo"),
        ])
        self.assertTrue(all(t["porta"] == "inconclusiva" for t in trechos))
        self.conferir(Faixa(1000, 500, [0], 100), [VEICULO], [(0, 100, "inconclusivo")])

    def test_primeiro_pts_apos_limiar_fracionario_e_cadencia_baixa(self):
        faixa = Faixa(1001, 0, [0, 200, 400, 500, 501], 601)
        trechos = self.conferir(faixa, [LIVRE] * 5, [(0, 601, "aberta_sem_veiculo")])
        self.assertEqual(trechos[0]["confirmacao_veiculo_pts"], 501)
        with self.assertRaisesRegex(ErroProcessamento, "contagem"):
            resumir(faixa, [FECHADA] * 4)
        lenta = Faixa(2, 40, [0, 1, 2, 3], 4)
        self.conferir(lenta, [FECHADA] * 4, [(0, 4, "inconclusivo")])


CONTROLES = {
    "fechada": ("fechada", None),
    "livre": ("aberta", False),
    "veiculo": ("aberta", True),
    "duvida": ("aberta", None),
    "lateral coberta": ("aberta", None),
    "soleira coberta": ("aberta", None),
    "parcial": ("aberta", None),
    "corredor": ("aberta", None),
    **{tipo: ("inconclusiva", None) for tipo in (
        "lisa", "baixo contraste", "saturada", "sem base", "mascara", "centro",
        "passagem", "reflexo", "moldura", "conflito",
    )},
}


def analisar(imagem, vao):
    from visao_doca.sinais_doca import Grade

    t = Transformacao.criar(imagem.size, [0, 0, 1, 1], None)
    medidas = Grade(vao, t).medir(imagem.resize(t.tamanho).tobytes())
    return decidir(medidas), medidas


@unittest.skipUnless(find_spec("numpy") and find_spec("PIL"), "Requer NumPy e Pillow")
class TestSinais(unittest.TestCase):
    def test_estados_e_contraexemplos(self):
        from cenas_docas import INCLINADO, RETO, cena

        for tipo, esperado in CONTROLES.items():
            for vao, tamanho, brilho in ((RETO, (400, 300), 0), (INCLINADO, (840, 490), 23)):
                with self.subTest(tipo=tipo, tamanho=tamanho):
                    leitura, _ = analisar(cena(tipo, tamanho, vao, brilho), vao)
                    self.assertEqual((leitura.porta, leitura.veiculo), esperado, leitura.motivo)

    def test_fora_do_vao_e_detalhe_insuficiente(self):
        from cenas_docas import INCLINADO, RETO, cena

        for tipo in ("fechada", "veiculo", "livre"):
            original = analisar(cena(tipo, vao=INCLINADO), INCLINADO)
            self.assertEqual(analisar(cena(tipo, vao=INCLINADO, fundo=235), INCLINADO), original)
            leitura, _ = analisar(cena(tipo, (48, 48)), RETO)
            self.assertEqual(leitura.porta, "inconclusiva")

    def test_brilho_sem_saturar_e_conflito_de_veiculo(self):
        from cenas_docas import RETO, cena

        for tipo in ("fechada", "veiculo", "livre", "duvida"):
            for brilho in (-25, 0, 25):
                with self.subTest(tipo=tipo, brilho=brilho):
                    leitura, _ = analisar(cena(tipo, brilho=brilho), RETO)
                    self.assertEqual(leitura[:2], CONTROLES[tipo])

        # Isole o efeito de dois sinais de veículo incompatíveis na decisão.
        _, medidas = analisar(cena("veiculo"), RETO)
        for lado in ("esquerda", "direita"):
            medidas[lado]["apoio_base"] = 1
        leitura = decidir(medidas)
        self.assertEqual(leitura[:2], ("aberta", None))
        self.assertIn("Conflito", leitura.motivo)

    def test_area_util_arredondada_nao_estoura_a_grade(self):
        from visao_doca.sinais_doca import Grade

        t = Transformacao.criar((64, 64), [0, 0, 0.99, 0.99], None)
        grade = Grade([[0, 0], [0.99, 0], [0.99, 0.99], [0, 0.99]], t)
        self.assertEqual(decidir(grade.medir(bytes(640 * 640 * 3))).porta, "inconclusiva")

    def test_ruido_sem_estrutura_nao_da_profundidade_ou_painel(self):
        import numpy as np
        from cenas_docas import RETO
        from visao_doca.sinais_doca import Grade

        grade = Grade(RETO, Transformacao.criar((640, 480), [0, 0, 1, 1], None))
        gerador = np.random.default_rng(821)
        for forma in ((480, 640), (1, 640), (480, 1)):
            with self.subTest(forma=forma):
                ruido = gerador.integers(88, 208, forma, dtype=np.uint8)
                rgb = np.broadcast_to(ruido[:, :, None], (480, 640, 3))
                for inicio in (0, 250):
                    quadro = rgb.copy()
                    quadro[:inicio] = 130
                    medidas = grade.medir(quadro.tobytes())
                    self.assertEqual(decidir(medidas).porta, "inconclusiva")
