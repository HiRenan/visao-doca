from copy import deepcopy
import json
from pathlib import Path
import unittest

from visao_doca import ErroProcessamento
from visao_doca.geometria import Transformacao, calibracao, faixas, zonas


EXEMPLO = Path(__file__).resolve().parents[1] / "docs" / "exemplos" / "calibracao.json"


class TestCalibracao(unittest.TestCase):
    def setUp(self):
        self.dados = json.loads(EXEMPLO.read_text(encoding="utf-8"))
        self.vista = self.dados["calibracao"]["cam-1"]
        self.doca = self.vista["docas"]["d1"]

    def test_docas_por_camera_mesa_opcional_e_sobreposicao(self):
        self.dados["cameras"]["cam-2"] = ["d2"]
        self.vista["docas"]["d2"] = deepcopy(self.doca)
        del self.vista["docas"]["d2"]["mesa"]
        self.dados["cameras"]["cam-1"].append("d2")
        docas = calibracao(self.dados, "cam-1")["docas"]
        self.assertEqual(zonas(docas, (0.8, 0.58)), {"d1": ["mesa"]})
        self.assertEqual(zonas(docas, (0.48, 0.7)), {
            "d1": ["trabalho", "proximidade"], "d2": ["trabalho", "proximidade"],
        })
        self.assertEqual(zonas(docas, (0.48, 0.8)), {"d1": ["proximidade"], "d2": ["proximidade"]})
        self.assertEqual(zonas(docas, (0.48, 0.2)), {})
        with self.assertRaises(ErroProcessamento):
            calibracao(self.dados, "cam-2")

    def test_recusa_id_invalido_ou_sem_correspondencia(self):
        for ids in (["d1", "d1"], ["outra"], ["d1", "d2"], [" "], [], [1]):
            with self.subTest(ids=ids), self.assertRaises(ErroProcessamento):
                self.dados["cameras"]["cam-1"] = ids
                calibracao(self.dados, "cam-1")
        self.dados["cameras"] = {"cam\n1": ["d1"]}
        self.dados["calibracao"] = {"cam\n1": self.vista}
        with self.assertRaises(ErroProcessamento):
            calibracao(self.dados, "cam\n1")

    def test_recusa_limites_e_formas_invalidas(self):
        a, b, c, d = self.doca["vao"]
        for objeto, campo, valor in (
            (self.vista, "area_util", [0, 0, 0, 1]),
            (self.vista, "area_util", [0, 0, 1, 1.1]),
            (self.vista, "area_util", [False, 0, 1, 1]),
            (self.vista, "area_util", [0, float("nan"), 1, 1]),
            (self.doca, "vao", [a, b, c]),
            (self.doca, "vao", [b, c, d, a]),
            (self.doca, "vao", [a, d, c, b]),
            (self.doca, "vao", [a, c, b, d]),
            (self.doca, "vao", [a, b, [0.4, 0.25], d]),
            (self.doca, "trabalho", [a, a, c]),
            (self.doca, "trabalho", [a, c, b, d]),
            (self.doca, "trabalho", [a, b, c, [0.5, 0.55], d]),
            (self.doca, "proximidade", [a, b, [0.2, 0.95]]),
            (self.doca, "mesa", None),
            (self.doca, "mesa", [a, [], d]),
            (self.doca, "direcao_carga", [a, a]),
            (self.doca, "direcao_carga", [a, [0.42, float("inf")]]),
        ):
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ErroProcessamento):
                original = objeto[campo]
                objeto[campo] = valor
                try:
                    calibracao(self.dados, "cam-1")
                finally:
                    objeto[campo] = original

    def test_faixas_sao_proporcionais_ao_trapezio(self):
        partes = faixas(self.doca["vao"])
        self.assertEqual(partes["esquerda"][1], partes["centro"][0])
        self.assertEqual(partes["direita"][3], partes["centro"][2])
        self.assertAlmostEqual(partes["centro"][0][0], 0.372)
        self.assertAlmostEqual(partes["centro"][0][1], 0.168)
        self.assertAlmostEqual(partes["centro"][2][0], 0.612)
        self.assertAlmostEqual(partes["base"][0][1], 0.4915)
        self.assertAlmostEqual(partes["base"][1][1], 0.4975)

    def test_vao_inclinado_nao_pode_comecar_pelo_canto_inferior_esquerdo(self):
        a, b, c, d = [0.4, 0.2], [0.8, 0.3], [0.7, 0.8], [0.3, 0.7]
        self.doca["vao"] = [a, b, c, d]
        self.assertEqual(calibracao(self.dados, "cam-1"), self.vista)
        self.doca["vao"] = [d, a, b, c]
        with self.assertRaisesRegex(ErroProcessamento, "superior esquerdo"):
            calibracao(self.dados, "cam-1")


class TestTransformacao(unittest.TestCase):
    def test_retorno_ao_quadro_original_com_recorte_e_arredondamento(self):
        t = Transformacao.criar((1000, 701), [0.1, 0.1, 0.9, 0.9], [0.15, 0.25, 0.75, 0.8])
        self.assertEqual(t.recorte, (150, 175, 750, 561))
        self.assertEqual(t.tamanho, (640, 411))
        for ponto in ((0.15, 0.25), (0.34, 0.76), (0.75, 0.8)):
            x, y = t.original(t.projetar(ponto))
            self.assertAlmostEqual(x, ponto[0])
            self.assertAlmostEqual(y, ponto[1])

    def test_recorte_vertical_e_invalido(self):
        area = [0.1, 0.2, 0.9, 0.8]
        t = Transformacao.criar((200, 500), area, None)
        self.assertEqual(t.tamanho, (341, 640))
        self.assertEqual(t.projetar((0.9, 0.8)), (341, 640))
        for recorte in ([0, 0, 1, 1], [0.2, 0.3, 0.2, 0.7], [0.2, 0.3, 0.201, 0.7]):
            with self.subTest(recorte=recorte), self.assertRaises(ErroProcessamento):
                Transformacao.criar((200, 500), area, recorte)
