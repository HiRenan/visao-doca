import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


RAIZ = Path(__file__).resolve().parents[1]


def executar_cli(*argumentos, **ambiente):
    return subprocess.run(
        [sys.executable, "-m", "visao_doca", *argumentos],
        cwd=RAIZ,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **ambiente},
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )


class TestEntradaDaCLI(unittest.TestCase):
    def test_ajuda_descreve_o_comando_em_portugues(self):
        resultado = executar_cli("--help")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("verificar", resultado.stdout)
        self.assertIn("versões", resultado.stdout)
        self.assertIn("FFmpeg", resultado.stdout)
        self.assertIn("FFprobe", resultado.stdout)

    def test_path_vazio_identifica_as_duas_ausencias(self):
        with tempfile.TemporaryDirectory() as vazio:
            resultado = executar_cli("verificar", PATH=vazio)
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertIn("ffmpeg", resultado.stdout)
        self.assertIn("ffprobe", resultado.stdout)
        self.assertIn("PATH", resultado.stdout)
        self.assertIn("0/2", resultado.stdout)
        self.assertEqual(resultado.stderr, "")
