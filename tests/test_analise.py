from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_geometria import EXEMPLO
from visao_doca import ErroProcessamento
from visao_doca.__main__ import main
from visao_doca.video import Faixa


class TestFalhasAnalise(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "privado.mp4"
        self.entrada.write_bytes(b"original")
        self.destino = self.raiz / "par"
        self.modelo = self.raiz / "privado.onnx"
        self.config = self.raiz / "config.json"
        self.config.write_bytes(EXEMPLO.read_bytes())
        self.argumentos = ["processar", str(self.entrada), "--camera", "cam-1",
                           "--config", str(self.config), "--saida", str(self.destino),
                           "--modelo", str(self.modelo)]
        self.faixa = Faixa(1000, 0, [0, 100], 200, (640, 360))

    def recusar(self, trecho):
        antes = set(self.raiz.iterdir())
        with redirect_stdout(StringIO()) as saida, redirect_stderr(StringIO()) as erro:
            self.assertEqual(main(self.argumentos), 1)
        self.assertEqual(saida.getvalue(), "")
        self.assertIn(trecho, erro.getvalue())
        self.assertNotIn("privado", erro.getvalue())
        self.assertNotIn(str(self.raiz), erro.getvalue())
        self.assertEqual(set(self.raiz.iterdir()), antes)
        self.assertEqual(self.entrada.read_bytes(), b"original")

    def test_peso_ausente_invalido_e_argumento_vazio_nao_desativam_a_analise(self):
        with patch("visao_doca.processamento.inspecionar", return_value=self.faixa):
            self.recusar("Modelo indisponível")
            self.modelo.write_bytes(b"incorreto")
            self.recusar("Peso divergente")
            self.argumentos[-1] = ""
            self.recusar("caminhos locais")

    def test_destino_ocupado_e_calibracao_ausente(self):
        self.destino.mkdir()
        self.recusar("destino já existe")
        self.destino.rmdir()
        self.config.write_text(json.dumps({"cameras": {"cam-1": ["d1"]}}))
        self.recusar("calibracao")

    def test_erro_intermediario_remove_temporarios_e_preserva_vizinho(self):
        (self.raiz / ".visao-doca-outra").mkdir()

        def falhar(entrada, arquivo, *args):
            arquivo.write_bytes(b"parcial")
            raise ErroProcessamento("Falha na inferência local.")

        with (patch("visao_doca.processamento.inspecionar", return_value=self.faixa),
              patch("visao_doca.analise.observar", side_effect=falhar)):
            self.recusar("inferência")

    def test_falha_apos_gravar_video_nao_publica_parcial(self):
        def falhar(entrada, video, *args):
            video.write_bytes(b"parcial")
            raise OSError("privado")

        with (patch("visao_doca.processamento.inspecionar", return_value=self.faixa),
              patch("visao_doca.analise.analisar", return_value=({}, {})),
              patch("visao_doca.anotacao.gravar", side_effect=falhar)):
            self.recusar("Falha ao gravar")
