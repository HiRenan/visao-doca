from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from importlib.util import find_spec
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cenas_presencas import DOCA, VERSOES, gravar, pessoa, sintetizar
from test_amostragem import video_irregular
from test_geometria import EXEMPLO
from visao_doca.__main__ import main as executar_cli
from visao_doca.geometria import Transformacao
from visao_doca.observacao import observar
from visao_doca.presencas import main
from visao_doca.video import Faixa


class TestArquivoPresencas(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="visao presencas ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "privado.jsonl"
        self.saida = self.raiz / "presencas.jsonl"
        self.argumentos = [str(self.entrada), "--saida", str(self.saida)]

    def sem_extras(self):
        ambiente = {**os.environ, "PATH": str(self.raiz), "PYTHONIOENCODING": "utf-8"}
        ambiente.pop("VISAO_DOCA_YOLOX", None)
        resposta = subprocess.run(
            [sys.executable, "-S", "-m", "visao_doca.presencas", *self.argumentos],
            cwd=EXEMPLO.parents[2], capture_output=True, encoding="utf-8", env=ambiente, timeout=15,
        )
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        self.assertEqual(resposta.stderr, "")
        self.assertNotIn("privado", resposta.stdout)
        self.assertNotIn(b"privado", self.saida.read_bytes())
        return list(map(json.loads, self.saida.read_bytes().splitlines()))

    def recusar(self, argumentos=None, codigo=1):
        originais = {p: p.read_bytes() for p in self.raiz.iterdir()}
        with redirect_stdout(StringIO()) as saida, redirect_stderr(StringIO()) as erros:
            self.assertEqual(main(argumentos or self.argumentos), codigo)
        self.assertTrue(erros.getvalue())
        self.assertNotIn("privado", erros.getvalue())
        self.assertEqual(saida.getvalue(), "")
        self.assertEqual({p: p.read_bytes() for p in self.raiz.iterdir()}, originais)
        return erros.getvalue()

    def test_ajuda_uso_caminhos_e_recusa_de_sobrescrita(self):
        with redirect_stdout(StringIO()) as saida:
            self.assertEqual(main(["--help"]), 0)
        self.assertIn("--saida", saida.getvalue())
        self.recusar([str(self.entrada)], codigo=2)
        self.recusar()
        self.recusar(["rtsp:privado", "--saida", str(self.saida)])
        sintetizar(self.entrada, [(0, [])], 100)
        self.recusar([str(self.entrada), "--saida", str(self.entrada)])
        self.recusar([str(self.entrada), "--saida", str(self.raiz / "outra" / "destino")])
        self.saida.write_bytes(b"anterior")
        self.assertIn("destino já existe", self.recusar())

    def test_sem_extras_conserva_duracao_e_origem_fracionarias(self):
        # O quociente decimal arredonda para cima em 4 004 e para baixo em 5 005.
        for duracao in (4004, 5005):
            with self.subTest(duracao=duracao):
                serie = [(p, [pessoa(720)]) for p in range(0, duracao, 1001)]
                sintetizar(self.entrada, serie, duracao, escala=30000, hz=30)
                dados = self.sem_extras()
                self.assertEqual(dados[0]["metadados"]["video"]["primeiro_pts"], 1201)
                visita = next(d["visita"] for d in dados if "visita" in d)
                self.assertEqual((visita["inicio_pts"], visita["fim_pts"]), (0, duracao))
                self.assertEqual(visita["limite_fim"], "arquivo")
                self.assertEqual(visita["fim_s"], duracao / 30000)
                self.saida.unlink()

    def test_truncamento_excesso_chave_repetida_hash_e_contagem(self):
        sintetizar(self.entrada, [(0, []), (100, [])], 200)
        original = self.entrada.read_bytes()
        linhas = original.splitlines(keepends=True)
        for arquivo in (
            b"", b"\xff\n", b"[]\n", original[:-1], b"".join(linhas[:-1]), original + b"\n",
            original.replace(b'"pts": 100', b'"pts": 101'),
            original.replace(b'"pts": 0', b'"pts": 0, "pts": 0'),
            original.replace(b'"amostras": 2', b'"amostras": 1'),
            original.replace(b'"pessoas": []', b'"pessoas": [null]'),
            original.replace(b'"tempo_s": 0.0', b'"tempo_s": NaN'),
        ):
            with self.subTest(tamanho=len(arquivo)):
                self.entrada.write_bytes(arquivo)
                self.recusar()
        self.entrada.write_bytes(original.replace(b'"camera": "ensaio"', b'"camera": "outra"'))
        self.assertIn("SHA-256", self.recusar())

    def test_recusa_duplicata_e_sobreposicao_impossivel_apos_supressao(self):
        for x, iou in ((736, 0.45), (741, 0.45), (756, 0.5 - 1e-12)):
            with self.subTest(x=x, iou=iou):
                self.saida.unlink(missing_ok=True)
                serie = [(0, [pessoa(736)]), (500, [pessoa(736), pessoa(x)]), (1000, [pessoa(736)])]
                sintetizar(self.entrada, serie, 1500, hz=2, iou=iou)
                self.assertIn("IoU", self.recusar())

    def test_aceita_igualdade_de_iou_inclusive_apos_recorte_e_ordem_invertida(self):
        for x, distancia, iou in ((736, 20, 0.5), (736, 5, 0.9), (736, 0, 1), (710, 20, 0.5)):
            with self.subTest(x=x, distancia=distancia, iou=iou):
                caixas = [pessoa(x), pessoa(x + distancia)]
                sintetizar(self.entrada, [(0, caixas), (100, caixas[::-1])], 200,
                           recorte=[0.6, 0.2, 0.87, 0.91], iou=iou)
                dados = self.sem_extras()
                self.assertEqual([len(d["pessoas"]) for d in dados if "pts" in d], [2, 2])
                self.saida.unlink()

    def test_escore_e_minimo_na_precisao_do_detector(self):
        p = dict(pessoa(700), objeto=0.9999995231628418, classe_pessoa=0.5, escore=0.4999997615814209)
        for minimo in (0.499999765, 0.4999997764825821):
            sintetizar(self.entrada, [(0, [p])], 100, confianca=minimo)
            self.assertEqual(len(self.sem_extras()[1]["pessoas"]), 1)
            self.saida.unlink()
        for minimo, escore in ((0.5, p["escore"]), (0.49999977648258215, p["escore"]),
                               (0.49, 0.4999997913837433)):
            with self.subTest(minimo=minimo, escore=escore):
                self.saida.unlink(missing_ok=True)
                sintetizar(self.entrada, [(0, [dict(p, escore=escore)])], 100, confianca=minimo)
                self.assertIn("escore", self.recusar())

    def test_fatores_convertidos_antes_do_produto_no_limiar(self):
        # Com o fator maior, o produto atinge o mínimo de 0,3. Com 0,48, fica um passo abaixo.
        for campo in ("objeto", "classe_pessoa"):
            p = dict(pessoa(700), objeto=0.625, classe_pessoa=0.625)
            for fator, escore, minimo, aceita in (
                (0.48000001907348633, 0.30000001192092896, 0.3, True),
                (0.48, 0.30000001192092896, 0.3, False),
                (0.48, 0.29999998211860657, 0.3, False),
                (0.48, 0.29999998211860657, 0.29, True),
                (0.47999998927116394, 0.29999998211860657, 0.3, False),
                (0.47999998927116394, 0.29999998211860657, 0.29, True),
            ):
                with self.subTest(campo=campo, fator=fator, escore=escore, minimo=minimo):
                    self.saida.unlink(missing_ok=True)
                    p[campo], p["escore"] = fator, escore
                    sintetizar(self.entrada, [(0, [p])], 500, hz=2, confianca=minimo)
                    if aceita:
                        dados = self.sem_extras()
                        mesa, = [d["resumo"] for d in dados if d.get("resumo", {}).get("zona") == "mesa"]
                        self.assertEqual(mesa["ocupacao_s"], 0.5)
                    else:
                        self.assertIn("escore", self.recusar())

    def test_recusa_produto_decimal_acima_do_produto_do_detector(self):
        p = dict(pessoa(700), objeto=0.8, classe_pessoa=0.9, escore=0.72)
        sintetizar(self.entrada, [(0, [p])], 500, hz=2, confianca=0.72)
        self.assertIn("escore", self.recusar())

    @unittest.skipUnless(find_spec("numpy"), "Confronto com o detector requer NumPy")
    def test_escores_sinteticos_conferem_com_o_tensor_do_detector(self):
        from test_yolox import incluir, previsao
        from visao_doca.yolox import decodificar

        t = Transformacao.criar((1000, 500), [0, 0, 1, 1], None)
        tensor = previsao()
        incluir(tensor, 448, 160, 32, 128, objeto=0.8, pessoa=0.9)
        self.assertEqual(decodificar(tensor, t, 0.72, 0.45), [])
        detectada, = decodificar(tensor, t, 0.71, 0.45)
        sintetica = pessoa(700)
        for campo in ("objeto", "classe_pessoa", "escore"):
            self.assertEqual(sintetica[campo], detectada[campo])

    def test_iou_no_limiar_apos_transformacao_inversa_do_recorte(self):
        recorte = [0.6, 0.2, 0.87, 0.91]
        t = Transformacao.criar((1000, 500), [0, 0, 1, 1], recorte)
        caixas = []
        # No detector as duas larguras são 3 px e a interseção mede 2 px.
        # No quadro original a IoU calculada diretamente passa um pouco de 0,5.
        for x in (120, 121):
            a, b = t.original((x, 150))
            c, d = t.original((x + 3, 300))
            caixas.append(dict(pessoa(700), caixa=[a, b, c, d], posicao=[(a + c) / 2, d], altura=d - b))
        sintetizar(self.entrada, [(0, caixas)], 100, recorte=recorte, iou=0.5)
        self.assertEqual(len(self.sem_extras()[1]["pessoas"]), 2)

    def test_rodape_recalculado_nao_esconde_incompatibilidades(self):
        sintetizar(self.entrada, [(0, [pessoa(730)]), (100, [])], 200)
        cabecalho, amostra, final, _ = map(json.loads, self.entrada.read_bytes().splitlines())
        for caminho, valor in (
            ("formato", "observacoes-2"), ("camera", []), ("calibracao.docas", []),
            ("calibracao.docas.A.mesa", None), ("transformacao.versao", 1),
            ("transformacao.recorte_px", [0, 0, 999, 500]), ("video.escala_pts", 0),
            ("video.primeiro_pts", False), ("video.duracao_pts", 0), ("video.quadro_px", [1, 0]),
            ("amostragem.hz", 0), ("amostragem.fim_s", 0.3), ("amostragem.inicio_s", 0.01),
            ("detector.confianca", 0.9), ("detector.sha256", "outro"), ("versoes", {}),
        ):
            with self.subTest(caminho=caminho):
                copia = deepcopy(cabecalho)
                alvo = copia["metadados"]
                *partes, campo = caminho.split(".")
                for chave in partes:
                    alvo = alvo[chave]
                alvo[campo] = valor
                gravar(self.entrada, [copia, amostra, final])
                self.recusar()
        for campo, valor in (
            ("caixa", [0, 0, 0, 0]), ("altura", 0.8), ("posicao", [0.2, 0.5]),
            ("cortada", True), ("zonas", {}), ("escore", 0.5), ("objeto", True),
            ("classe_pessoa", 2),
        ):
            with self.subTest(campo=campo):
                adulterada = deepcopy(amostra)
                adulterada["pessoas"][0][campo] = valor
                gravar(self.entrada, [cabecalho, adulterada, final])
                self.recusar()
        for registros in (
            [], [final], [amostra, amostra], [final, amostra], [dict(amostra, pts=False)],
            [amostra, dict(final, tempo_s=0.11)], [amostra, dict(final, pts=200, tempo_s=0.2)],
            [amostra, dict(final, pts=99, tempo_s=0.099)], [dict(amostra, pessoas=[{}])],
        ):
            with self.subTest(registros=registros):
                gravar(self.entrada, [cabecalho, *registros])
                self.recusar()

    @unittest.skipUnless(find_spec("numpy"), "O produtor com caixas simuladas requer NumPy")
    def test_produtor_com_caixa_decodificada_em_recorte_e_fim_fracionario(self):
        from test_yolox import incluir, previsao
        from visao_doca.yolox import decodificar

        origem = self.raiz / "sintetico.mp4"
        origem.write_bytes(b"quadros simulados")
        faixa = Faixa(30000, 1201, [0, 1001, 2002, 3003], 4004, (1000, 500))
        vista = {"area_util": [0, 0, 1, 1], "docas": {"A": DOCA}}
        opcoes = SimpleNamespace(camera="ensaio", hz=30.0, inicio=0.0, fim=None, modelo="simulado",
                                 recorte=[0.1, 0.1, 0.9, 0.9], confianca=0.3, iou=0.45, reutilizar=False)
        t = Transformacao.criar(faixa.quadro, vista["area_util"], opcoes.recorte)
        tensor = previsao()
        incluir(tensor, 480, 160, 40, 160)
        with (
            patch("visao_doca.observacao.versoes", return_value=VERSOES),
            patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
            patch("visao_doca.observacao.quadros_rgb", return_value=[(p, b"") for p in faixa.pts]),
            patch("visao_doca.yolox.Detector") as detector,
        ):
            detector.return_value.detectar.return_value = decodificar(tensor, t, 0.3, 0.45)
            observar(origem, self.entrada, opcoes, faixa, vista, t)
        origem.unlink()
        dados = self.sem_extras()
        mesa, = [d["visita"] for d in dados if d.get("visita", {}).get("zona") == "mesa"]
        self.assertEqual((mesa["inicio_pts"], mesa["fim_pts"]), (0, 4004))

    @unittest.skipUnless(
        os.getenv("VISAO_DOCA_YOLOX") and shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "Requer FFmpeg, FFprobe e VISAO_DOCA_YOLOX para o produtor",
    )
    def test_arquivo_real_do_produtor_em_mp4_sintetico_com_pts_irregulares(self):
        origem = self.raiz / "sintetico.mp4"
        video_irregular(origem)
        with redirect_stdout(StringIO()):
            self.assertEqual(executar_cli([
                "observar", str(origem), "--camera", "cam-1", "--config", str(EXEMPLO),
                "--modelo", os.environ["VISAO_DOCA_YOLOX"], "--saida", str(self.entrada), "--hz", "5",
            ]), 0)
        origem.unlink()
        dados = self.sem_extras()
        self.assertEqual([d["pts"] for d in dados if "pts" in d], [0, 500, 600, 1200])
        self.assertEqual([d["pts"] for d in dados if d.get("cobertura") == "lacuna"], [0, 600])

    @unittest.skipUnless(
        os.getenv("VISAO_DOCA_YOLOX") and shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "Requer FFmpeg, FFprobe e VISAO_DOCA_YOLOX para o produtor",
    )
    def test_mp4_com_corte_no_ultimo_pts_em_segundos(self):
        origem = self.raiz / "sintetico.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "testsrc2=size=384x216:rate=30000/1001:duration=0.30", "-vf", "setpts=PTS+30",
            "-c:v", "libx264", "-bf", "0", "-threads", "1", "-video_track_timescale", "30000",
            "-movie_timescale", "30000", str(origem),
        ], check=True, timeout=15)
        with redirect_stdout(StringIO()):
            self.assertEqual(executar_cli([
                "observar", str(origem), "--camera", "cam-1", "--config", str(EXEMPLO),
                "--modelo", os.environ["VISAO_DOCA_YOLOX"], "--saida", str(self.entrada), "--hz", "30",
                "--inicio", "0.13", "--fim", "0.13346666666666668", "--confianca", "0.0001",
                "--recorte", "0.2", "0.15", "0.8", "0.85",
            ]), 0)
        origem.unlink()
        dados = self.sem_extras()
        amostra, = [d for d in dados if "pts" in d]
        self.assertEqual(amostra["pts"], 4004)
        self.assertTrue(any(p["zonas"] and not p["cortada"] for p in amostra["pessoas"]))
        self.assertEqual([d["visita"]["zona"] for d in dados if "visita" in d], [])
        for d in dados:
            if "resumo" in d:
                self.assertEqual(d["resumo"]["ocupacao_s"], 0)
