import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from visao_doca import ErroProcessamento
from visao_doca.processamento import caminho_local, processar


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
        self.assertIn("processar", resultado.stdout)

    def test_ajuda_de_processamento(self):
        resultado = executar_cli("processar", "--help")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        for termo in ("--camera", "--config", "--saida", "MP4", "JSON"):
            self.assertIn(termo, resultado.stdout)

    def test_argumentos_incompletos_nao_expoem_a_entrada(self):
        resultado = executar_cli("processar", "nome privado.mp4")
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("--camera", resultado.stderr)
        self.assertNotIn("privado", resultado.stderr)

    def test_path_vazio_identifica_as_duas_ausencias(self):
        with tempfile.TemporaryDirectory() as vazio:
            resultado = executar_cli("verificar", PATH=vazio)
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertIn("ffmpeg", resultado.stdout)
        self.assertIn("ffprobe", resultado.stdout)
        self.assertIn("PATH", resultado.stdout)
        self.assertIn("0/2", resultado.stdout)
        self.assertEqual(resultado.stderr, "")


class TestProtecaoDosArquivos(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="visao doca ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "nome privado.mp4"
        self.entrada.write_bytes(b"original")
        self.config = self.raiz / "config privada.json"
        self.config.write_text('{"cameras":{"c1":["d1"]}}', encoding="utf-8")
        self.destino = self.raiz / "saida"

    def conferir_erro(self, trecho, **ambiente):
        resultado = executar_cli(
            "processar", str(self.entrada), "--camera", "c1", "--config", str(self.config),
            "--saida", str(self.destino), **ambiente,
        )
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertIn(trecho, resultado.stderr)
        self.assertNotIn("privad", resultado.stderr)
        self.assertEqual(resultado.stdout, "")
        self.assertEqual(self.entrada.read_bytes(), b"original")

    def test_rejeita_protocolos_e_caminhos_de_rede_antes_de_abrir(self):
        for caminho in ("rtsp:camera", "pipe:0", "//servidor/video", r"\\servidor\video"):
            with self.subTest(caminho=caminho), self.assertRaises(ErroProcessamento):
                caminho_local(caminho)

    def test_camera_ausente_e_configuracoes_invalidas(self):
        for texto, trecho in (
            ('{"cameras":{"c2":["d1"]}}', "Câmera ausente"),
            ('{"cameras":{"c1":[]}}', "lista de docas"),
            ('{"cameras":{"c1":["d1","d1"]}}', "lista de docas"),
            ('{"cameras":{"c1":[" "]}}', "lista de docas"),
            ('{"cameras":{"c1":[1]}}', "lista de docas"),
            ("{", "JSON"),
        ):
            with self.subTest(texto=texto):
                self.config.write_text(texto, encoding="utf-8")
                self.conferir_erro(trecho)
                self.assertFalse(self.destino.exists())

    def test_chave_de_camera_repetida_falha_antes_de_ler_o_video(self):
        for texto in (
            '{"cameras":{"c1":["d1"],"c1":["d2"]}}',
            r'{"cameras":{"c1":["d1"],"\u00631":["d2"]}}',
            '{"cameras":{"c1":["d1"],"outra":["d2"],"outra":["d3"]}}',
        ):
            with self.subTest(texto=texto):
                self.config.write_text(texto, encoding="utf-8")
                self.conferir_erro("chave repetida", PATH=str(self.raiz))
                self.assertFalse(self.destino.exists())

    def test_sem_ferramentas_nao_publica_nada(self):
        self.conferir_erro("ffprobe ausente no PATH", PATH=str(self.raiz))
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config})

    def test_preserva_pasta_existente_e_original_como_destino(self):
        self.destino.mkdir()
        guardado = self.destino / "resultado.json"
        guardado.write_bytes(b"anterior")
        self.conferir_erro("destino já existe")
        self.assertEqual(guardado.read_bytes(), b"anterior")
        self.destino = self.entrada
        self.conferir_erro("destino já existe")

    def test_falha_ao_gravar_json_remove_so_os_temporarios_da_execucao(self):
        vizinho = self.raiz / ".visao-doca-outra"
        vizinho.mkdir()

        def gerar_video(origem, destino, video_id):
            destino.write_bytes(b"video")
            return 1.0

        with (
            patch("visao_doca.processamento.gerar_video", side_effect=gerar_video),
            patch.object(Path, "write_text", side_effect=OSError("dado privado")),
            self.assertRaisesRegex(ErroProcessamento, "Falha ao gravar") as erro,
        ):
            processar(str(self.entrada), "c1", str(self.config), str(self.destino))
        self.assertNotIn("privado", str(erro.exception))
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config, vizinho})
