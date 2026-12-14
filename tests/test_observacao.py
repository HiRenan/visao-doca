from contextlib import redirect_stderr, redirect_stdout
import hashlib
from importlib.metadata import PackageNotFoundError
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

from test_amostragem import video_blocos, video_irregular
from test_geometria import EXEMPLO
from visao_doca import ErroProcessamento
from visao_doca.__main__ import main
from visao_doca.observacao import SHA256, ler_pesos


def sem_extras(*argumentos):
    return subprocess.run(
        [sys.executable, "-S", "-m", "visao_doca", *argumentos],
        cwd=EXEMPLO.parents[2], env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True, encoding="utf-8", timeout=30,
    )


class TestOpcionais(unittest.TestCase):
    def test_projetar_recusa_regioes_sem_vertices_suficientes_antes_de_ler_o_video(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            config = raiz / "calibracao.json"
            saida = raiz / "contornos.png"
            for campo, exigencia in (
                ("vao", "quatro vértices"),
                ("trabalho", "pelo menos três vértices"),
                ("proximidade", "pelo menos três vértices"),
                ("mesa", "pelo menos três vértices"),
                ("direcao_carga", "origem e destino"),
            ):
                for pontos in ([], [[0.4, 0.5]]):
                    with self.subTest(campo=campo, pontos=pontos):
                        dados = json.loads(EXEMPLO.read_bytes())
                        dados["calibracao"]["cam-1"]["docas"]["d1"][campo] = pontos
                        config.write_text(json.dumps(dados), encoding="utf-8")
                        resposta = sem_extras(
                            "projetar", str(raiz / "sintetico.mp4"), "--camera", "cam-1",
                            "--config", str(config), "--saida", str(saida),
                        )
                        self.assertEqual(resposta.returncode, 1)
                        self.assertNotIn("Traceback", resposta.stderr)
                        self.assertIn(campo, resposta.stderr)
                        self.assertIn(exigencia, resposta.stderr)
                        self.assertEqual(resposta.stdout, "")
                        self.assertFalse(saida.exists())

    def test_ajudas_sem_dependencias(self):
        for comando in ([], ["verificar"], ["processar"], ["projetar"], ["observar"]):
            with self.subTest(comando=comando):
                resposta = sem_extras(*comando, "--help")
                self.assertEqual(resposta.returncode, 0, resposta.stderr)
                self.assertIn("Uso", resposta.stdout)
        erro = sem_extras("observar", "nome privado.mp4", "--camera", "outra")
        self.assertEqual(erro.returncode, 2)
        self.assertIn("--modelo", erro.stderr)
        self.assertNotIn("privado", erro.stderr)

    def test_peso_ausente_tamanho_e_hash_divergentes(self):
        with tempfile.TemporaryDirectory() as pasta:
            peso = Path(pasta) / "privado.onnx"
            with self.assertRaisesRegex(ErroProcessamento, "Modelo indisponível"):
                ler_pesos(peso)
            peso.write_bytes(b"invalido")
            with self.assertRaisesRegex(ErroProcessamento, "Peso divergente"):
                ler_pesos(peso)
            with peso.open("wb") as arquivo:
                arquivo.truncate(35858002)
            with self.assertRaisesRegex(ErroProcessamento, "SHA-256"):
                ler_pesos(peso)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requer FFmpeg e FFprobe")
class TestEtapasVisuais(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="visao doca ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "nome privado.mp4"
        video_irregular(self.entrada)
        self.config = self.raiz / "config.json"
        shutil.copyfile(EXEMPLO, self.config)
        self.saida = self.raiz / "medidas.jsonl"
        self.comuns = [str(self.entrada), "--camera", "cam-1", "--config", str(self.config)]
        self.argumentos = [
            "observar", *self.comuns, "--saida", str(self.saida),
            "--modelo", str(self.raiz / "privado.onnx"), "--hz", "5",
        ]

    def executar(self, *opcoes, erro=None):
        with redirect_stderr(StringIO()) as erros, redirect_stdout(StringIO()) as saida:
            codigo = main([*self.argumentos, *opcoes])
        if erro:
            self.assertEqual(codigo, 1)
            self.assertIn(erro, erros.getvalue())
            self.assertNotIn("privado", erros.getvalue())
            self.assertEqual(saida.getvalue(), "")
        else:
            self.assertEqual(codigo, 0, erros.getvalue())
            self.assertEqual(erros.getvalue(), "")
        return saida.getvalue()

    def test_falhas_preservam_entrada_e_nao_criam_saida(self):
        original = self.entrada.read_bytes()
        self.executar(erro="Modelo indisponível")
        self.executar("--iou", "nan", erro="--iou")
        self.executar("--confianca", "-1", erro="--confianca")
        self.executar("--recorte", "0", "0", "1", "1", erro="--recorte")
        self.executar("--fim", "0", erro="início")
        self.executar("--hz", "0", erro="--hz")
        with patch.dict(os.environ, PATH=str(self.raiz)):
            self.executar(erro="ffprobe ausente")
        self.assertEqual(original, self.entrada.read_bytes())
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config})

    def test_sem_extras_informa_dependencias_e_preserva_o_par_publico(self):
        resposta = sem_extras("projetar", *self.comuns, "--saida", str(self.saida))
        self.assertEqual(resposta.returncode, 1)
        self.assertIn("Pillow", resposta.stderr)
        self.assertFalse(self.saida.exists())
        resposta = sem_extras("verificar")
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        self.assertIn("2/2", resposta.stdout)
        pasta = self.raiz / "resultado"
        resposta = sem_extras("processar", *self.comuns, "--saida", str(pasta))
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        self.assertEqual({p.name for p in pasta.iterdir()}, {"video.mp4", "resultado.json"})
        dados = json.loads((pasta / "resultado.json").read_bytes())
        self.assertEqual(dados["versao"], "1.0")
        self.assertEqual(dados["presencas"], [])
        self.assertNotIn("calibracao", dados)
        with patch("visao_doca.observacao.ler_pesos"), patch(
            "visao_doca.observacao.version", side_effect=PackageNotFoundError
        ):
            self.executar(erro="NumPy")
        self.assertFalse(self.saida.exists())

    @unittest.skipUnless(find_spec("PIL"), "Projeção requer Pillow")
    def test_projecao_em_recorte_com_borda_e_fundo(self):
        from PIL import Image

        self.argumentos = ["projetar", *self.comuns, "--saida", str(self.raiz / "projecao.png")]
        self.executar("--recorte", "0.2", "0.15", "0.8", "0.85")
        with Image.open(self.raiz / "projecao.png") as imagem:
            self.assertEqual(imagem.size, (640, 640))
            self.assertEqual(imagem.getpixel((400, 420)), (114, 114, 114))
            # A seta em x = 0,48 começa em y = 0,48 e termina em 0,72.
            self.assertEqual(imagem.getpixel((298, 273)), (255, 255, 255))
            self.assertEqual(imagem.getpixel((300, 378)), (0, 237, 255))
        self.executar(erro="destino já existe")

    @unittest.skipUnless(find_spec("numpy"), "Simulação requer NumPy")
    def test_troca_antes_ou_depois_da_primeira_amostra_nao_publica_jsonl(self):
        with (
            patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
            patch("visao_doca.observacao.versoes", return_value={}),
            patch("visao_doca.yolox.Detector") as detector,
        ):
            detector.return_value.detectar.return_value = []
            for troca in ("tamanho", "formato"):
                entrada = self.raiz / f"{troca}.mp4"
                video_blocos(entrada, troca)
                self.argumentos[1] = str(entrada)
                for inicio in ("1.2", "0"):
                    with self.subTest(troca=troca, inicio=inicio):
                        originais = set(self.raiz.iterdir())
                        self.executar(
                            "--hz", "2", "--inicio", inicio, "--fim", "2.3",
                            "--saida", str(self.raiz / f"{troca}-{inicio}.jsonl"),
                            erro="dimensões" if troca == "tamanho" else "formato de pixels",
                        )
                        self.assertEqual(set(self.raiz.iterdir()), originais)

    @unittest.skipUnless(find_spec("numpy"), "Simulação requer NumPy")
    def test_reuso_recusa_transformacao_antiga_mesmo_com_rodape_integro(self):
        with (
            patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
            patch("visao_doca.observacao.versoes", return_value={}),
            patch("visao_doca.yolox.Detector") as detector,
        ):
            detector.return_value.detectar.return_value = []
            self.executar()
            atual = self.saida.read_bytes()
            cabecalho, *amostras, rodape = atual.splitlines(keepends=True)
            antigo = json.loads(cabecalho)
            antigo["metadados"]["transformacao"]["versao"] = 1
            corpo = (json.dumps(antigo, sort_keys=True, ensure_ascii=False) + "\n").encode()
            corpo += b"".join(amostras)
            fim = json.loads(rodape)
            fim["sha256"] = hashlib.sha256(corpo).hexdigest()
            anterior = corpo + (json.dumps(fim, sort_keys=True) + "\n").encode()
            self.saida.write_bytes(anterior)
            self.executar("--reutilizar", erro="incompatíveis")
            self.assertEqual(self.saida.read_bytes(), anterior)
            self.saida.write_bytes(atual)
            self.assertIn("Reuso confirmado", self.executar("--reutilizar"))
            detector.assert_called_once()

    @unittest.skipUnless(find_spec("numpy"), "Simulação requer NumPy")
    def test_reuso_confere_pts_conteudo_e_medicao_independente_da_politica(self):
        with (
            patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
            patch("visao_doca.observacao.versoes", return_value={"numpy": "teste"}),
            patch("visao_doca.yolox.Detector") as detector,
        ):
            detector.return_value.detectar.side_effect = [
                [], [{"posicao": [0.48, 0.7]}], [], [],
            ]
            self.executar()
            original = self.saida.read_bytes()
            meta, *registros, rodape = map(json.loads, original.splitlines())
            self.assertEqual(meta["metadados"]["detector"]["sha256"], SHA256)
            self.assertNotIn(b"privado", original)
            self.assertEqual(rodape["amostras"], 4)
            self.assertEqual([r["tempo_s"] for r in registros], [0, 0.5, 0.6, 1.2])
            self.assertEqual([r["pts"] for r in registros], [0, 500, 600, 1200])
            self.assertEqual(registros[0]["pessoas"], [])
            zonas = registros[1]["pessoas"][0]["zonas"]
            self.assertEqual(zonas, {"d1": ["trabalho", "proximidade"]})
            self.executar(erro="destino já existe")

            dados = json.loads(self.config.read_bytes())
            dados["parametros"] = {"permanencia_s": 60}
            self.config.write_text(json.dumps(dados), encoding="utf-8")
            self.assertIn("Reuso confirmado", self.executar("--reutilizar"))
            for parametros in (
                ("--hz", "10"), ("--inicio", "0.1"), ("--fim", "1.1"),
                ("--confianca", "0.4"), ("--iou", "0.8"),
                ("--recorte", "0.2", "0.15", "0.8", "0.85"),
            ):
                with self.subTest(parametros=parametros):
                    self.executar("--reutilizar", *parametros, erro="incompatíveis")
            with patch("visao_doca.observacao.SHA256", "outro"):
                self.executar("--reutilizar", erro="incompatíveis")
            dados["calibracao"]["cam-1"]["area_util"][0] = 0.03
            self.config.write_text(json.dumps(dados), encoding="utf-8")
            self.executar("--reutilizar", erro="incompatíveis")
            shutil.copyfile(EXEMPLO, self.config)
            with self.entrada.open("ab") as arquivo:
                arquivo.write(b"\x00\x00\x00\x08free")
            self.executar("--reutilizar", erro="incompatíveis")
            self.assertEqual(self.saida.read_bytes(), original)
            detector.assert_called_once()
            self.assertEqual(detector.return_value.detectar.call_count, 4)

    @unittest.skipUnless(find_spec("numpy"), "Simulação requer NumPy")
    def test_falha_remove_parcial_e_reuso_recusa_truncamento_alteracao_ou_excesso(self):
        with (
            patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
            patch("visao_doca.observacao.versoes", return_value={}),
            patch("visao_doca.yolox.Detector") as detector,
        ):
            detector.return_value.detectar.side_effect = [[], ErroProcessamento("inferência")]
            self.executar(erro="inferência")
            self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config})
            detector.return_value.detectar.side_effect = None
            detector.return_value.detectar.return_value = []
            self.executar()
            dados = self.saida.read_bytes()
            for adulterado in (
                dados[:-10], dados + b"extra", dados.replace(b'"pts": 500', b'"pts": 501'),
                dados.replace(b'"pessoas": []', b'"pessoas": [{}]'),
            ):
                self.saida.write_bytes(adulterado)
                self.executar("--reutilizar", erro="incompatíveis")
                self.assertEqual(self.saida.read_bytes(), adulterado)

    @unittest.skipUnless(os.getenv("VISAO_DOCA_YOLOX"), "Defina VISAO_DOCA_YOLOX para o ensaio ONNX")
    def test_onnx_local_em_video_sintetico(self):
        self.argumentos += ["--modelo", os.environ["VISAO_DOCA_YOLOX"]]
        self.executar()
        registros = list(map(json.loads, self.saida.read_bytes().splitlines()))
        self.assertEqual([r["pts"] for r in registros[1:-1]], [0, 500, 600, 1200])
        self.assertIn("Reuso confirmado", self.executar("--reutilizar"))
        resposta = sem_extras(*self.argumentos, "--reutilizar")
        self.assertEqual(resposta.returncode, 1)
        self.assertIn("ONNX Runtime", resposta.stderr)
