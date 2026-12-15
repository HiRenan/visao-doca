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


requer_video = unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe") and find_spec("numpy") and find_spec("PIL"),
    "Requer FFmpeg, FFprobe, NumPy e Pillow",
)


@requer_video
class TestEvidencia(unittest.TestCase):
    VAO = [[0, 0], [1, 0], [1, 1], [0, 1]]

    def medir(self, imagens):
        from cenas_docas import gravar

        with tempfile.TemporaryDirectory() as pasta:
            entrada = Path(pasta) / "controle.mp4"
            config = Path(pasta) / "vista.json"
            saida = Path(pasta) / "saida.jsonl"
            dados = json.loads(EXEMPLO.read_bytes())
            vista = dados["calibracao"]["cam-1"]
            vista["area_util"] = [0, 0, 1, 1]
            vista["docas"]["d1"]["vao"] = self.VAO
            config.write_text(json.dumps(dados), encoding="utf-8")
            gravar(entrada, imagens)
            resposta = executar(entrada, "--camera", "cam-1", "--config", config, "--saida", saida)
            self.assertEqual(resposta.returncode, 0, resposta.stderr)
            meta, *quadros, resumo = map(json.loads, saida.read_bytes().splitlines())
        duracao = len(imagens) * 3000
        self.assertEqual(meta["metadados"]["duracao_pts"], duracao)
        self.assertEqual([q["pts"] for q in quadros], list(range(0, duracao, 3000)))
        self.assertEqual(sum(resumo["estado_pts"].values()), duracao)
        return [q["docas"]["d1"]["candidato"] for q in quadros], resumo

    def conferir_abertura_sem_contexto(self, imagens):
        candidatos, resumo = self.medir(imagens)
        duracao = len(imagens) * 3000
        self.assertEqual(resumo["estado_pts"]["aberta_sem_veiculo"], 0)
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], duracao)
        self.assertEqual(resumo["intervalos"][0]["inicio_pts"], 0)
        self.assertEqual(resumo["intervalos"][-1]["fim_pts"], duracao)
        for item in candidatos + resumo["intervalos"]:
            self.assertEqual(item["porta"], "aberta")
            self.assertIsNone(item["veiculo"])
        for trecho in resumo["intervalos"]:
            self.assertEqual(trecho["inicio_porta_pts"], 0)
            self.assertEqual(trecho["confirmacao_porta_pts"], 15000)
            self.assertIsNone(trecho["confirmacao_veiculo_pts"])
        return candidatos

    def test_uma_transicao_na_fronteira_nao_fecha_o_painel(self):
        from PIL import Image, ImageDraw

        imagens = []
        for altura in (83, 84, 85, 86):
            imagem = Image.new("RGB", (640, 400), (144,) * 3)
            for y, tom in ((13, 55), (31, 180), (altura, 85)):
                ImageDraw.Draw(imagem).rectangle((0, 4 * y, 639, 399), fill=(tom,) * 3)
            imagens.extend([imagem] * 10)
        candidatos, resumo = self.medir(imagens)
        self.assertEqual(resumo["estado_pts"]["fechada"], 0)
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], 120000)
        self.assertTrue(all(q["porta"] == "inconclusiva" for q in candidatos))
        self.assertTrue(all(t["confirmacao_porta_pts"] is None for t in resumo["intervalos"]))

    def test_silhueta_e_transicao_isolada_preservam_abertura_sem_confirmar_veiculo(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        fundo = cena("duvida", (640, 400), self.VAO)
        passagem = []
        for x in range(-12, 13, 4):
            quadro = fundo.copy()
            d = ImageDraw.Draw(quadro)
            d.ellipse((270 + x, 34, 370 + x, 100), fill=(77,) * 3)
            d.rectangle((192 + x, 96, 448 + x, 184), fill=(59,) * 3)
            d.rectangle((259 + x, 184, 381 + x, 290), fill=(59,) * 3)
            for perna in (259, 333):
                d.rectangle((perna + x, 290, perna + x + 48, 394), fill=(42,) * 3)
            passagem.append(quadro)
        faixa = fundo.copy()
        ImageDraw.Draw(faixa).rectangle((0, 0, 639, 115), fill=(65,) * 3)
        imagens = [fundo] * 10 + passagem + [fundo] * 10 + [faixa] * 10 + [fundo] * 10
        candidatos = self.conferir_abertura_sem_contexto(imagens)
        for i in (10, 27):
            self.assertIn("contornos independentes", candidatos[i]["motivo"])

    def test_espacos_entre_bracos_e_tronco_nao_comprovam_patio_livre(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        def silhueta(fundo, dx, preencher, tom):
            imagem = fundo.copy()
            desenho = ImageDraw.Draw(imagem)
            cor = (tom,) * 3

            def ponto(x, y):
                return round((x + dx) * imagem.width / 100), round(y * imagem.height / 100)

            desenho.ellipse((ponto(42, 5), ponto(58, 20)), fill=cor)
            desenho.rectangle((ponto(45, 16), ponto(55, 24)), fill=cor)
            desenho.polygon([ponto(37, 19), ponto(63, 19), ponto(60, 53), ponto(40, 53)], fill=cor)
            braco = [(38, 19), (32, 20), (12, 32), (38, 49), (42, 44), (20, 32), (39, 24)]
            for lado in (1, -1):
                desenho.polygon([ponto(50 + lado * (x - 50), y) for x, y in braco], fill=cor)
            for x in (40, 52):
                desenho.rectangle((ponto(x, 52), ponto(x + 8, 93)), fill=cor)
            if preencher:
                for x in (30, 70):
                    ImageDraw.floodfill(imagem, ponto(x, 32), cor)
            return imagem

        for tamanho, preencher, ciclos, tom in (
            ((400, 640), False, 1, 66), ((400, 640), True, 1, 66),
            ((640, 400), False, 4, 66), ((400, 640), False, 1, 180),
        ):
            with self.subTest(tamanho=tamanho, preencher=preencher, ciclos=ciclos, tom=tom):
                fundo = cena("duvida", tamanho, self.VAO)
                passagem = [silhueta(fundo, k / 4, preencher, tom) for k in (0, 1, 2, 3, 4, 3, 2)]
                self.conferir_abertura_sem_contexto([fundo] * 10 + passagem * ciclos + [fundo] * 10)


@requer_video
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
