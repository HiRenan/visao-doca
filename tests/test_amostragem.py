import hashlib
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


def video_blocos(entrada, troca=None):
    # Mude uma propriedade no segundo bloco sem recodificar a concatenação.
    blocos = []
    for cor in ("blue", "yellow", "red", "green"):
        maior = (cor != "blue" and troca == "tamanho") or (cor == "blue" and troca == "reducao")
        tamanho = "640x360" if maior else "320x180"
        formato = "yuv444p" if cor != "blue" and troca == "formato" else "yuv420p"
        blocos.append(subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            f"color=c={cor}:s={tamanho}:r=10:d=1", "-pix_fmt", formato,
            "-c:v", "libx264", "-bf", "0", "-threads", "1", "-f", "h264", "pipe:1",
        ], timeout=15))
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-framerate", "10", "-f", "h264", "-i", "pipe:0",
        "-c", "copy", "-video_track_timescale", "1000", str(entrada),
    ], input=b"".join(blocos), check=True, timeout=15)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requer FFmpeg e FFprobe")
class TestQuadros(unittest.TestCase):
    def test_confere_cores_e_tempos_e_recusa_troca_anterior_ao_intervalo(self):
        with tempfile.TemporaryDirectory() as pasta:
            for troca in (None, "tamanho", "reducao", "formato"):
                with self.subTest(troca=troca):
                    entrada = Path(pasta) / f"blocos-{troca}.mp4"
                    video_blocos(entrada, troca)
                    faixa = inspecionar(entrada)
                    t = Transformacao.criar(faixa.quadro, [0.05, 0.1, 0.95, 0.9], None)
                    # Uma troca posterior não invalida as amostras do primeiro bloco.
                    inicio = quadros_rgb(entrada, t, amostrar(faixa, 2, 0, 1))
                    azuis = [(p, rgb[2] > 250) for p, rgb in inicio]
                    self.assertEqual(azuis, [(0, True), (500, True)])
                    amostras = amostrar(faixa, 2, 1.2, 2.3)
                    self.assertEqual(amostras.pts, [1200, 1700, 2200])
                    quadros = quadros_rgb(entrada, t, amostras)
                    if troca:
                        with self.assertRaisesRegex(ErroProcessamento, "dimensões|formato de pixels"):
                            list(quadros)
                    else:
                        # Em RGB, tolere as pequenas diferenças da conversão de YUV.
                        cores = [(p, tuple(c > 200 for c in rgb[:3])) for p, rgb in quadros]
                        amarelo, vermelho = (True, True, False), (True, False, False)
                        self.assertEqual(cores, [(1200, amarelo), (1700, amarelo), (2200, vermelho)])

    def test_decimais_no_video_do_guia_com_reordenacao_e_origem_deslocada(self):
        with tempfile.TemporaryDirectory() as pasta:
            for deslocamento in (0, 12):
                entrada = Path(pasta) / f"guia-{deslocamento}.mp4"
                subprocess.run([
                    "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=10:duration=3", "-vf", f"setpts=PTS+{deslocamento}",
                    "-c:v", "libx264", "-threads", "1", "-video_track_timescale", "10240",
                    str(entrada),
                ], check=True, timeout=15)
                faixa = inspecionar(entrada)
                self.assertEqual(faixa.inicio, deslocamento * 1024)
                t = Transformacao.criar(faixa.quadro, [0, 0, 1, 1], None)
                # Referência independente, sem filtro temporal, em ordem de apresentação.
                hashes = subprocess.check_output([
                    "ffmpeg", "-nostdin", "-v", "error", "-i", str(entrada),
                    "-vf", "scale=640:360:flags=bilinear", "-fps_mode", "passthrough",
                    "-pix_fmt", "rgb24", "-threads", "1", "-f", "framehash", "pipe:1",
                ], timeout=15, text=True)
                referencias = [
                    linha.rsplit(",", 1)[1].strip()
                    for linha in hashes.splitlines() if linha.startswith("0,")
                ]
                for hz, inicio, indices in (
                    (1, 0.3, [3, 13, 23]),
                    (1, 0.30000000000000004, [4, 14, 24]),
                    (3.333333333333333, 0, [0, 4, 7, 10, 13, 16, 19, 22, 25, 28]),
                ):
                    with self.subTest(deslocamento=deslocamento, hz=hz, inicio=inicio):
                        esperados = [i * 1024 for i in indices]
                        amostras = amostrar(faixa, hz, inicio, None)
                        self.assertEqual(amostras.pts, esperados)
                        obtidos = [
                            (p, hashlib.sha256(rgb).hexdigest())
                            for p, rgb in quadros_rgb(entrada, t, amostras)
                        ]
                        self.assertEqual(obtidos, [(i * 1024, referencias[i]) for i in indices])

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
