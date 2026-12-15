from contextlib import redirect_stderr
from importlib.util import find_spec
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_amostragem import video_blocos
from test_geometria import EXEMPLO
from visao_doca import ErroProcessamento
from visao_doca.estados import main


def executar(*argumentos, sem_extras=False):
    return subprocess.run(
        [sys.executable, *(["-S"] if sem_extras else []), "-m", "visao_doca.estados", *argumentos],
        cwd=EXEMPLO.parents[2], env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True, encoding="utf-8", timeout=30,
    )


class TestEntrada(unittest.TestCase):
    def test_ajuda_uso_e_ausencia_do_numpy(self):
        ajuda = executar("--help", sem_extras=True)
        self.assertEqual(ajuda.returncode, 0, ajuda.stderr)
        self.assertIn("NumPy", ajuda.stdout)
        erro = executar("privado.mp4", sem_extras=True)
        self.assertEqual(erro.returncode, 2)
        self.assertNotIn("privado", erro.stderr)
        with tempfile.TemporaryDirectory() as pasta:
            entrada = Path(pasta) / "privado.mp4"
            entrada.touch()
            saida = Path(pasta) / "novo.jsonl"
            erro = executar(entrada, "--camera", "cam-1", "--config", EXEMPLO,
                            "--saida", saida, sem_extras=True)
            self.assertEqual(erro.returncode, 1)
            self.assertIn("NumPy", erro.stderr)
            self.assertNotIn("privado", erro.stderr)
            self.assertFalse(saida.exists())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe")
                     and find_spec("numpy") and find_spec("PIL"), "Requer FFmpeg, FFprobe, NumPy e Pillow")
class TestEnsaio(unittest.TestCase):
    def setUp(self):
        from cenas_docas import duas_docas

        pasta = tempfile.TemporaryDirectory(prefix="docas ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "privado.mp4"
        self.config = self.raiz / "calibracao.json"
        self.saida = self.raiz / "diagnostico.jsonl"
        duas_docas(self.entrada, self.config)
        self.argumentos = [
            str(self.entrada), "--camera", "ensaio", "--config", str(self.config), "--saida", str(self.saida),
        ]

    def ler(self):
        resposta = executar(*self.argumentos)
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        dados = self.saida.read_bytes()
        self.assertNotIn(b"privado", dados)
        return list(map(json.loads, dados.splitlines()))

    def test_duas_docas_pts_variavel_passagem_lacuna_e_corte(self):
        inicio, *quadros, a, b = self.ler()
        meta = inicio["metadados"]
        self.assertEqual((meta["primeiro_pts"], meta["escala_pts"], meta["duracao_pts"]),
                         (36000, 30000, 147000))
        self.assertEqual([q["pts"] for q in quadros],
                         [3000 * (n + (n >= 6) + 5 * (n >= 35)) for n in range(43)])
        for quadro in quadros:
            self.assertEqual(quadro["pts_original"], 36000 + quadro["pts"])
            self.assertEqual(quadro["tempo_s"], quadro["pts"] / 30000)
            self.assertIn("medidas", quadro["docas"]["A"])
            self.assertTrue(quadro["docas"]["B"]["candidato"]["veiculo"])
        self.assertEqual([a["doca"], b["doca"]], ["A", "B"])
        for doca in (a, b):
            self.assertEqual(sum(doca["estado_pts"].values()), 147000)
            self.assertEqual(doca["intervalos"][0]["inicio_pts"], 0)
            self.assertEqual(doca["intervalos"][-1]["fim_pts"], 147000)
            for anterior, atual in zip(doca["intervalos"], doca["intervalos"][1:]):
                self.assertEqual(anterior["fim_pts"], atual["inicio_pts"])
        self.assertEqual([(i["inicio_s"], i["estado"]) for i in a["intervalos"]], [
            (0, "fechada"), (0.9, "aberta_sem_veiculo"), (1.7, "inconclusivo"),
            (1.9, "aberta_sem_veiculo"), (2.6, "aberta_com_veiculo"), (3.4, "inconclusivo"),
            (3.5, "inconclusivo"), (4.1, "inconclusivo"), (4.7, "inconclusivo"),
        ])
        self.assertEqual(a["intervalos"][5]["porta"], "aberta")
        self.assertEqual(a["intervalos"][7]["confirmacao_porta_s"], 4.6)
        self.assertEqual(a["intervalos"][-1]["porta"], "inconclusiva")
        self.assertEqual([(i["inicio_s"], i["estado"]) for i in b["intervalos"]], [
            (0, "aberta_com_veiculo"), (3.5, "inconclusivo"), (4.1, "aberta_com_veiculo"),
        ])

    def test_renomear_video_e_camera_preserva_medidas_e_intervalos(self):
        antes = self.ler()
        novo = self.entrada.rename(self.raiz / "outro.mp4")
        texto = self.config.read_text(encoding="utf-8")
        self.config.write_text(texto.replace("ensaio", "outra"), encoding="utf-8")
        self.argumentos[0] = str(novo)
        self.argumentos[2] = "outra"
        self.saida = self.raiz / "outro.jsonl"
        self.argumentos[-1] = str(self.saida)
        depois = self.ler()
        antes[0]["metadados"]["camera"] = "outra"
        self.assertEqual(antes, depois)

    def test_falha_apos_primeiro_quadro_sem_parcial_ou_sobrescrita(self):
        def falhar(entrada, t, amostras):
            yield 0, bytes(t.tamanho[0] * t.tamanho[1] * 3)
            raise ErroProcessamento("PTS divergentes.")

        with patch("visao_doca.estados.quadros_rgb", falhar), redirect_stderr(StringIO()) as erro:
            self.assertEqual(main(self.argumentos), 1)
            self.assertIn("PTS", erro.getvalue())
        self.assertEqual(set(self.raiz.iterdir()), {self.config, self.entrada})
        self.saida.write_bytes(b"anterior")
        resposta = executar(*self.argumentos)
        self.assertEqual(resposta.returncode, 1)
        self.assertIn("destino já existe", resposta.stderr)
        self.assertEqual(self.saida.read_bytes(), b"anterior")

    def test_troca_de_dimensoes_ao_longo_do_arquivo(self):
        entrada = self.raiz / "troca privada.mp4"
        video_blocos(entrada, "tamanho")
        resposta = executar(entrada, *self.argumentos[1:])
        self.assertEqual(resposta.returncode, 1)
        self.assertIn("dimensões", resposta.stderr)
        self.assertNotIn("privada", resposta.stderr)
        self.assertFalse(self.saida.exists())

    def test_ferramentas_ausentes_e_entrada_invalida(self):
        with patch.dict(os.environ, PATH=str(self.raiz)):
            resposta = executar(*self.argumentos)
            self.assertEqual(resposta.returncode, 1)
            self.assertIn("ffprobe ausente", resposta.stderr)
        for entrada, mensagem in (("rtsp:privado", "caminhos locais"), ("inexistente.mp4", "indisponível")):
            resposta = executar(entrada, *self.argumentos[1:])
            self.assertEqual(resposta.returncode, 1)
            self.assertIn(mensagem, resposta.stderr)
            self.assertNotIn("privado", resposta.stderr)
            self.assertEqual(resposta.stdout, "")
        self.assertEqual(set(self.raiz.iterdir()), {self.config, self.entrada})
