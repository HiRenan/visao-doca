from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from visao_doca import avisos, estados, intervalos, operacao
from visao_doca.amostragem import Amostras, quadros_rgb
from visao_doca.geometria import Transformacao
from visao_doca.video import inspecionar


def ensaiar(entrada, doca):
    from visao_doca import fluxo
    from visao_doca.sinais_doca import Grade

    faixa = inspecionar(entrada)
    t = Transformacao.criar(faixa.quadro, [0, 0, 1, 1], None)
    amostras = Amostras(faixa, faixa.pts)
    grade = Grade(doca["vao"], t)
    leituras = [estados.decidir(grade.medir(rgb)) for _, rgb in quadros_rgb(entrada, t, amostras)]
    portas = intervalos.resumir(faixa, leituras)["intervalos"]
    fluxos = fluxo.estimar(faixa, t, doca, quadros_rgb(entrada, t, amostras), portas)
    linha = operacao.linha_do_tempo(faixa, portas, fluxos)
    medidas = avisos.medir("A", Fraction(faixa.duracao, faixa.escala), linha, escala_pts=faixa.escala)
    return faixa, linha, medidas


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe")
                     and find_spec("numpy") and find_spec("PIL"),
                     "Requer FFmpeg, FFprobe, NumPy e Pillow")
class TestEnsaioFluxo(unittest.TestCase):
    def analisar(self, imagens, **opcoes):
        from cenas_docas import gravar
        from cenas_fluxo import FRENTE

        with TemporaryDirectory() as pasta:
            entrada = Path(pasta) / "entrada.mp4"
            gravar(entrada, imagens, **opcoes)
            return ensaiar(entrada, FRENTE)

    def test_passagem_retomada_e_fechamento_com_pts_irregulares(self):
        from cenas_fluxo import fundo, travessia

        base = fundo()
        imagens = ([base] * 12 + travessia(base) + [base] * 5 + travessia(base, True)
                   + [base] * 9 + [fundo(tipo="fechada")] * 8)
        faixa, linha, medidas = self.analisar(imagens, filtro=r"setpts=PTS+12+gte(N\,8)")
        self.assertEqual((faixa.inicio, faixa.duracao, faixa.escala), (36000, 171000, 30000))
        self.assertEqual([(t["inicio_s"], t["fim_s"]) for t in linha if t["fluxo"] == "transferencia"],
                         [(1.3, 2.4), (2.9, 4)])
        self.assertEqual(medidas.resumo["operacao_s"], Fraction(22, 10))
        self.assertEqual(medidas.resumo["estado_s"]["fechada"], Fraction(8, 10))
        self.assertEqual(medidas.resumo["espera_s"], Fraction(27, 10))
        self.assertEqual(avisos.decidir(medidas), [])

    def test_obstrucao_interrompe_sem_fechar_a_porta(self):
        from cenas_fluxo import bloco, fundo

        base = fundo()
        imagens = [base] * 10 + [bloco(base, 320, 252, 270, 90)] * 6 + [base] * 10
        _, linha, medidas = self.analisar(imagens)
        self.assertEqual([(t["inicio_s"], t["fim_s"]) for t in linha if t["fluxo"] == "nao_observavel"],
                         [(1, 1.6)])
        self.assertTrue(all(t["porta"] == "aberta" for t in linha))
        self.assertEqual(medidas.resumo["espera_s"], 2)
        self.assertEqual(avisos.decidir(medidas, espera_doca_s=1.5), [])

    def test_espera_de_31_s_com_trafego_paralelo_na_parte_visivel(self):
        from cenas_fluxo import fundo, paralelo

        base = fundo()
        # A circulação central mantém as arestas laterais da abertura expostas.
        imagens = [base] * 74 + paralelo(base)[4:11] + [base] * 74
        _, linha, medidas = self.analisar(imagens, taxa=5)
        self.assertEqual({t["fluxo"] for t in linha}, {"sem_transferencia"})
        self.assertEqual(medidas.resumo["espera_s"], 31)
        aviso, = avisos.decidir(medidas)
        self.assertEqual((aviso["inicio_s"], aviso["confirmacao_s"], aviso["fim_s"]), (0, 30, 31))
