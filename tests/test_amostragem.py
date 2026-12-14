from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from visao_doca import ErroProcessamento
from visao_doca.amostragem import amostrar, quadros_rgb
from visao_doca.geometria import Transformacao
from visao_doca.video import Faixa, inspecionar


class TestAmostragem(unittest.TestCase):
    def setUp(self):
        self.faixa = Faixa(1000, 1200, [0, 100, 500, 600, 700, 1200], 1300)

    def test_primeiro_pts_de_cada_periodo_sem_repetir_apos_lacuna(self):
        self.assertEqual(amostrar(self.faixa, 5, 0, None).pts, [0, 500, 600, 1200])
        self.assertEqual(amostrar(self.faixa, 30, 0, None).pts, self.faixa.pts)
        self.assertEqual(amostrar(self.faixa, 2.5, 0.1, 1.2).pts, [100, 500])
        self.assertEqual(amostrar(self.faixa, 5, 0.15, 1.3).pts, [500, 600, 1200])
        self.assertEqual(amostrar(self.faixa, 1, 0.6, 0.7).pts, [600])

    def test_frequencia_invalida_intervalo_vazio_ou_sem_quadros(self):
        for parametros in (
            (0, 0, 1), (-2, 0, 1), (float("inf"), 0, 1), (5, float("nan"), 1),
            (5, -1, 1), (5, 0.1, 0.1), (5, 1, 1.4), (5, 0.2, 0.5), (5, 1.25, None),
        ):
            with self.subTest(parametros=parametros), self.assertRaises(ErroProcessamento):
                amostrar(self.faixa, *parametros)


def video_irregular(entrada):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "testsrc2=size=320x180:rate=10:duration=0.6", "-vf",
        r"setpts=PTS+12+3*gte(N\,2)+4*gte(N\,5)", "-c:v", "libx264", "-bf", "0",
        "-threads", "1", "-fps_mode", "passthrough", "-video_track_timescale", "1000",
        str(entrada),
    ], check=True, timeout=15)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requer FFmpeg e FFprobe")
class TestQuadros(unittest.TestCase):
    def test_verifica_pts_decodificados_contra_a_selecao_inclusive_em_lacunas(self):
        with tempfile.TemporaryDirectory() as pasta:
            entrada = Path(pasta) / "video.mp4"
            video_irregular(entrada)
            faixa = inspecionar(entrada)
            self.assertEqual(faixa.inicio, 1200)
            self.assertEqual(faixa.quadro, (320, 180))
            t = Transformacao.criar(faixa.quadro, [0.1, 0.1, 0.9, 0.9], None)
            for hz, inicio, fim, esperados in (
                (5, 0, None, [0, 500, 600, 1200]),
                (5, 0.15, None, [500, 600, 1200]),
                (2.5, 0.1, 1.2, [100, 500]),
            ):
                with self.subTest(hz=hz, inicio=inicio):
                    alvo = amostrar(faixa, hz, inicio, fim)
                    quadros = list(quadros_rgb(entrada, t, alvo))
                    self.assertEqual([pts for pts, rgb in quadros], esperados)
                    for pts, rgb in quadros:
                        self.assertEqual(len(rgb), 640 * 360 * 3)

            alvo.pts[1] += 1
            with self.assertRaisesRegex(ErroProcessamento, "PTS"):
                list(quadros_rgb(entrada, t, alvo))
