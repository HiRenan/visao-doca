from importlib.util import find_spec
from math import log
import unittest

from visao_doca.geometria import Transformacao


if find_spec("numpy"):
    import numpy as np
    from visao_doca.yolox import decodificar, tensor


def previsao():
    return np.zeros((1, 8400, 85), dtype=np.float32)


def incluir(saida, x, y, largura, altura, passo=8, objeto=0.9, pessoa=0.8):
    inicio = {8: 0, 16: 6400, 32: 8000}[passo]
    coluna, linha = int(x // passo), int(y // passo)
    indice = inicio + linha * (640 // passo) + coluna
    saida[0, indice, :6] = [
        x / passo - coluna, y / passo - linha, log(largura / passo),
        log(altura / passo), objeto, pessoa,
    ]
    return indice


@unittest.skipUnless(find_spec("numpy"), "Simulação do detector requer NumPy")
class TestYOLOX(unittest.TestCase):
    def setUp(self):
        self.t = Transformacao.criar((1280, 720), [0, 0, 1, 1], None)

    def test_rgb_float_sem_normalizacao_e_fundo_no_inferior_e_na_direita(self):
        for tamanho in ((2, 1), (1, 2)):
            entrada = tensor(bytes([255, 17, 0, 1, 2, 3]), tamanho)
            self.assertEqual(entrada.shape, (1, 3, 640, 640))
            self.assertEqual(entrada.dtype, np.float32)
            self.assertTrue(entrada.flags.c_contiguous)
            np.testing.assert_array_equal(entrada[0, :, 0, 0], [255, 17, 0])
            np.testing.assert_array_equal(entrada[0, :, 1, 1], [114, 114, 114])

    def test_reducao_de_altura_perda_e_retorno_sem_interpolar_caixas(self):
        alturas = []
        for altura in (180, 100, None, 180):
            saida = previsao()
            if altura:
                incluir(saida, 320, 300 - altura / 2, 60, altura)
            caixas = decodificar(saida, self.t, 0.3, 0.5)
            if not altura:
                self.assertEqual(caixas, [])
                alturas.append(None)
                continue
            caixa, = caixas
            self.assertAlmostEqual(caixa["posicao"][0], 0.5)
            self.assertAlmostEqual(caixa["posicao"][1], 300 / 360)
            self.assertFalse(caixa["cortada"])
            alturas.append(round(caixa["altura"] * 720))
        self.assertEqual(alturas, [360, 200, None, 360])

    def test_recorte_amplia_pessoa_pequena_e_retorna_a_mesma_caixa(self):
        integral = previsao()
        incluir(integral, 400, 200, 6, 12)
        recorte = Transformacao.criar((1280, 720), [0, 0, 1, 1], [0.5, 0.25, 0.75, 0.75])
        ampliada = previsao()
        # Recorte de 320 × 360, redimensionado para 568 × 640.
        incluir(ampliada, 284, 220 * 640 / 360, 12 * 568 / 320, 24 * 640 / 360)
        for saida, t in ((integral, self.t), (ampliada, recorte)):
            caixa, = decodificar(saida, t, 0.3, 0.5)
            np.testing.assert_allclose(caixa["caixa"], [794 / 1280, 388 / 720, 806 / 1280, 412 / 720])
            self.assertAlmostEqual(caixa["altura"] * 720, 24, places=4)

    def test_tres_grades_escore_da_pessoa_supressao_e_classe_incorreta(self):
        saida = previsao()
        incluir(saida, 140, 170, 100, 80, 8, 0.8, 0.8)
        incluir(saida, 142, 170, 100, 80, 16, 0.9, 0.9)
        incluir(saida, 500, 100, 40, 60, 32, 0.8, 0.5)
        incluir(saida, 300, 100, 40, 60, 8, 0.5, 0.5)
        outra = incluir(saida, 350, 100, 40, 60)
        saida[0, outra, 6] = 0.95
        primeira, segunda = decodificar(saida, self.t, 0.3, 0.5)
        self.assertAlmostEqual(primeira["objeto"], 0.9)
        self.assertAlmostEqual(primeira["classe_pessoa"], 0.9)
        self.assertAlmostEqual(primeira["escore"], 0.81, delta=1e-6)
        self.assertAlmostEqual(primeira["posicao"][0], 142 / 640)
        self.assertAlmostEqual(segunda["escore"], 0.4)
        self.assertAlmostEqual(segunda["posicao"][0], 500 / 640)
        self.assertEqual(len(decodificar(saida, self.t, 0.3, 0.99)), 3)

    def test_descarta_fundo_e_limita_caixa_que_cruza_a_borda(self):
        saida = previsao()
        incluir(saida, 200, 350, 100, 80)
        incluir(saida, 300, 520, 100, 80)
        caixa, = decodificar(saida, self.t, 0.3, 0.5)
        self.assertTrue(caixa["cortada"])
        self.assertEqual(caixa["caixa"][3], 1.0)
        self.assertEqual(caixa["posicao"][1], 1.0)
