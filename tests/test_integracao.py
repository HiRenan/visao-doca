from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class TestVideoSintetico(unittest.TestCase):
    def test_metadados_de_um_segundo_a_dez_quadros_por_segundo(self):
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if ffmpeg is None:
            self.skipTest("FFmpeg ausente no PATH")
        if ffprobe is None:
            self.skipTest("FFprobe ausente no PATH")

        with tempfile.TemporaryDirectory(prefix="visao doca ") as pasta:
            video = Path(pasta) / "video sintetico.mkv"
            subprocess.run(
                [
                    ffmpeg, "-nostdin", "-v", "error",
                    "-f", "lavfi", "-i", "color=c=blue:size=64x48:rate=10:duration=1",
                    "-c:v", "ffv1", "-threads", "1", str(video),
                ],
                check=True,
                timeout=15,
            )
            metadados = subprocess.check_output(
                [
                    ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
                    "-show_entries", "stream=width,height,avg_frame_rate,nb_read_frames:format=duration",
                    "-of", "json", str(video),
                ],
                stdin=subprocess.DEVNULL,
                timeout=15,
            )

        dados = json.loads(metadados)
        faixa, = dados["streams"]
        self.assertEqual((faixa["width"], faixa["height"]), (64, 48))
        self.assertEqual(int(faixa["nb_read_frames"]), 10)
        self.assertEqual(Fraction(faixa["avg_frame_rate"]), 10)
        self.assertEqual(Fraction(dados["format"]["duration"]), 1)
