"""Separe a apresentação de sinais fornecidos da análise completa em CPU."""

from fractions import Fraction
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_apresentacao import exemplo
from test_avisos import aberto, visita
from test_processamento import inspecionar
from visao_doca import anotacao, video
from visao_doca.processamento import processar
from visao_doca.resultado import montar, picos


PESO = os.environ.get("VISAO_DOCA_YOLOX")
FERRAMENTAS = shutil.which("ffmpeg") and shutil.which("ffprobe")
EXTRAS = find_spec("PIL") and find_spec("numpy")


def sintetizar(entrada, config, cena):
    from cenas_docas import gravar
    from cenas_fluxo import FRENTE
    from cenas_presencas import DOCA

    imagens, opcoes = cena()
    gravar(entrada, imagens, **opcoes)
    vista = {"area_util": [0, 0, 1, 1], "docas": {"A": DOCA | FRENTE}}
    config.write_text(json.dumps({"cameras": {"ensaio": ["A"]}, "calibracao": {"ensaio": vista}}),
                      encoding="utf-8")


class ParSintetico(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory(prefix="visao anotada ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "privado.mp4"
        self.config = self.raiz / "config.json"
        self.destino = self.raiz / "par"
        self.copia = self.destino / "video.mp4"

    def conferir_tempos(self, dados):
        _, originais, base, esperado = inspecionar(self.entrada)
        descritor, tempos, passo, duracao = inspecionar(self.copia)
        self.assertEqual(passo, base)
        self.assertEqual(tempos, [t - originais[0] for t in originais])
        self.assertAlmostEqual(duracao, esperado, delta=passo)
        self.assertAlmostEqual(tempos[-1] + descritor["frames"][-1]["duration"] * passo,
                               esperado, delta=passo)
        self.assertAlmostEqual(float(esperado), dados["duracao_s"], delta=float(passo))
        self.assertEqual([s["codec_name"] for s in descritor["streams"]], ["h264"])
        self.assertEqual(descritor["format"]["tags"]["title"], dados["video_id"])
        self.assertNotIn("privado", str(descritor))
        self.assertNotIn("privado", str(dados))
        self.tempos = tempos

    def ler_marcas(self):
        """Decodifique as barras coloridas do painel em ordem de apresentação."""
        import numpy as np

        rgb = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(self.copia), "-vf", "crop=4:ih:646:0",
            "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-threads", "1",
            "-f", "rawvideo", "pipe:1",
        ], timeout=30)
        self.marcas = np.frombuffer(rgb, dtype=np.uint8).reshape(len(self.tempos), -1, 4, 3)
        self.assertTrue(all(self.barras(t, anotacao.DOCA) for t in self.tempos))

    def barras(self, t, cor):
        import numpy as np

        faixa = self.marcas[self.tempos.index(Fraction(str(t)))].astype(int)
        alvo = list(bytes.fromhex(cor[1:]))
        linhas = (np.abs(faixa - alvo).max(axis=2) < 27).all(axis=1)
        # Tolere as bordas da compressão. Cada barra mede 19 linhas.
        return round(linhas.sum() / 19)

    def executar(self, *extras):
        return subprocess.run([
            sys.executable, "-B", *extras, "-m", "visao_doca", "processar", str(self.entrada),
            "--camera", "ensaio", "--config", str(self.config), "--modelo", PESO,
            "--saida", str(self.destino),
        ], capture_output=True, timeout=180, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})


@unittest.skipUnless(FERRAMENTAS and EXTRAS, "Requer FFmpeg, FFprobe, Pillow e NumPy")
class TestApresentacaoControlada(ParSintetico):
    def apresentar(self, dados, quadros, amostras=None):
        from cenas_docas import gravar
        from cenas_fluxo import FRENTE
        from cenas_presencas import DOCA

        self.destino.mkdir()
        gravar(self.entrada, quadros, taxa=1)
        faixa = video.inspecionar(self.entrada)
        pontos = {t * faixa.escala: posicoes for t, posicoes in (amostras or {}).items()}
        anotacao.gravar(self.entrada, self.copia, faixa, {"docas": {"d1": DOCA | FRENTE}}, dados, pontos)
        self.conferir_tempos(dados)
        self.ler_marcas()

    def test_id_no_mp4_muda_junto_ao_ponto_certo_mesmo_com_cores_iguais(self):
        import numpy as np
        from cenas_fluxo import fundo

        faixa = video.Faixa(1, 0, list(range(24)), 24)
        visitas = [visita(0, 24, rastro=f"r{i}", nome=f"v{i}", doca="d1") for i in (1, 2, 3)]
        dados = montar("teste", faixa, {"d1": [aberto(0, 24)]}, visitas, {})
        alto, baixo = (.5, .76), (.5, .86)
        # Substitua só r1 por r3. Mantenha r2 fixo primeiro embaixo e depois em cima.
        pares = [{"r1": alto, "r2": baixo}, {"r3": alto, "r2": baixo},
                 {"r2": alto, "r1": baixo}, {"r2": alto, "r3": baixo}]
        self.apresentar(dados, [fundo()] * 24, {t: pares[t % 4] for t in range(24)})
        pixels = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(self.copia), "-vf", "crop=100:108:270:244",
            "-pix_fmt", "gray", "-threads", "1", "-f", "rawvideo", "pipe:1",
        ], timeout=30)
        cena = np.frombuffer(pixels, dtype=np.uint8).reshape(24, 108, 100).astype(int)
        # Separe em y=292, a meia distância dos centros y=274 e y=310.
        for t in (0, 20):  # antes e depois da confirmação
            for i, superior in ((t, True), (t + 2, False)):
                mudanca = np.abs(cena[i] - cena[i+1]) > 50
                cima, baixo = mudanca[:48].sum(), mudanca[48:].sum()
                alterado, fixo = (cima, baixo) if superior else (baixo, cima)
                self.assertGreater(alterado, 8)
                self.assertLess(fixo, 4)

    def test_duas_confirmacoes_transferencia_e_revisao_direta(self):
        import numpy as np
        from cenas_fluxo import fundo

        a, b = (.3, .7), (.5, .7)
        self.apresentar(exemplo("com"), [fundo()] * 36 + [fundo(tipo="fechada")] * 6,
                        {28: {"r1": a, "r2": b}, 30: {"r1": b, "r2": a}})
        self.assertEqual([self.barras(t, anotacao.AVISO) for t in (27, 28, 29, 30, 31, 32)],
                         [0, 2, 2, 4, 4, 0])
        self.assertEqual([self.barras(t, anotacao.TRANSFERENCIA) for t in (31, 32, 35, 36)],
                         [0, 1, 1, 0])
        self.assertEqual([self.barras(t, anotacao.REVISAO) for t in (37, 38, 39, 40)], [0, 2, 2, 0])

        # Sobre o fundo cinza, o laranja de r1 e o azul de r2 trocam de lado.
        rgb = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", str(self.copia), "-vf", "crop=140:12:186:246",
            "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "pipe:1",
        ], timeout=30)
        faixa = np.frombuffer(rgb, dtype=np.uint8).reshape(42, 12, 140, 3).astype(int)
        cor = faixa[..., 0] - faixa[..., 2]
        for t, esquerda, direita in ((28, 1, -1), (30, -1, 1)):
            self.assertGreater(esquerda * cor[t, :, :12].mean(), 15)
            self.assertGreater(direita * cor[t, :, -12:].mean(), 15)
        self.assertLess(np.abs(cor[29, :, :12]).mean(), 5)  # sem amostra
        self.assertLess(np.abs(cor[29, :, -12:]).mean(), 5)

    def test_obstrucao_sem_avisos(self):
        from cenas_fluxo import fundo

        self.apresentar(exemplo("sem"), [fundo()] * 38)
        self.assertEqual([self.barras(t, anotacao.INCERTO) for t in (17, 18, 19, 20, 21)],
                         [0, 1, 1, 1, 0])
        self.assertFalse(any(self.barras(t, anotacao.AVISO) for t in self.tempos))

    def test_confirmacao_entre_quadros_e_marcador_somente_no_ultimo_pts_do_trecho(self):
        from cenas_docas import gravar
        from cenas_fluxo import FRENTE, fundo

        self.destino.mkdir()
        tempos = [0, 2999, 3006, 3012, 3100]
        expressao = "+".join(f"{t}*eq(N,{i})" for i, t in enumerate(tempos))
        gravar(self.entrada, [fundo()] * 5, taxa=100, filtro=f"setpts='{expressao}'")
        faixa = video.inspecionar(self.entrada)
        self.assertEqual(faixa.pts, [300 * t for t in tempos])
        for fim in (31, 30.04, 30):
            with self.subTest(fim=fim):
                self.copia = self.destino / f"{fim}.mp4"
                linha = [aberto(0, fim), aberto(fim, Fraction(faixa.duracao, faixa.escala), veiculo=True)]
                dados = montar("teste", faixa, {"A": linha}, [], {})
                anotacao.gravar(self.entrada, self.copia, faixa, {"docas": {"A": FRENTE}}, dados, {})
                self.conferir_tempos(dados)
                self.ler_marcas()
                self.assertEqual([t * 100 for t in self.tempos if self.barras(t, anotacao.MARCADOR)],
                                 [] if fim == 31 else [2999])
                self.assertEqual([t * 100 for t in self.tempos if self.barras(t, anotacao.AVISO)],
                                 [3006, 3012] if fim == 31 else [])

    def test_caixas_controladas_a_dois_hz_sem_repetir_inferencia_por_doca_ou_quadro(self):
        from cenas_fluxo import espera
        from cenas_presencas import VERSOES, pessoa

        sintetizar(self.entrada, self.config, espera)
        # Mesmo rastro nas três zonas. Só em A existe uma mesa em [2, 6).
        config = json.loads(self.config.read_bytes())
        docas = config["calibracao"]["ensaio"]["docas"]
        docas["B"] = {k: v for k, v in docas["A"].items() if k != "mesa"}
        config["cameras"]["ensaio"].append("B")
        self.config.write_text(json.dumps(config), encoding="utf-8")
        with (patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
              patch("visao_doca.observacao.versoes", return_value=VERSOES),
              patch("visao_doca.yolox.Detector") as detector):
            detectar = detector.return_value.detectar
            detectar.side_effect = [[pessoa(600 if 4 <= i < 12 else 599)] for i in range(62)]
            processar(str(self.entrada), "ensaio", str(self.config), str(self.destino),
                      modelo="simulado.onnx")
        detector.assert_called_once()
        self.assertEqual(detectar.call_count, 62)
        dados = json.loads((self.destino / "resultado.json").read_bytes())
        self.conferir_tempos(dados)
        self.assertEqual(picos(dados), {"A": 1, "B": 1})
        pessoas = [o for o in dados["ocorrencias"] if o["tipo"] == "permanencia"]
        self.assertEqual([(o["doca_id"], o["inicio_s"], o["confirmacao_s"], o["fim_s"])
                          for o in pessoas], [("B", 0, 20, 30.6), ("A", 6, 26, 30.6)])
        self.ler_marcas()
        self.assertEqual([self.barras(t, anotacao.AVISO) for t in (19.8, 20, 25.8, 26, 30, 30.6)],
                         [0, 2, 2, 4, 8, 4])

    def test_audio_metadados_reordenacao_e_tempo_fracionario(self):
        from cenas_fluxo import FRENTE

        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30000/1001:d=0.5",
            "-f", "lavfi", "-i", "sine=d=1", "-vf", r"setpts=PTS+30+4*gte(N\,6)",
            "-c:v", "libx264", "-bf", "3", "-threads:v", "1", "-fps_mode", "passthrough",
            "-metadata", "title=privado", "-metadata:s:v", "handler_name=privado",
            "-movie_timescale", "30000", "-video_track_timescale", "30000", str(self.entrada),
        ], check=True, timeout=20)
        faixa = video.inspecionar(self.entrada)
        linha = [aberto(0, Fraction(faixa.duracao, faixa.escala))]
        dados = montar("teste", faixa, {"d1": linha}, [], {})
        self.destino.mkdir()
        anotacao.gravar(self.entrada, self.copia, faixa, {"docas": {"d1": FRENTE}}, dados, {})
        self.conferir_tempos(dados)
        self.assertEqual(self.tempos[6] - self.tempos[5], Fraction(5005, 30000))

    def test_matriz_da_fonte_nao_gira_a_cena_calibrada_nem_o_painel(self):
        from cenas_docas import gravar
        from cenas_fluxo import FRENTE, fundo

        self.destino.mkdir()
        fonte = self.raiz / "base.mp4"
        gravar(fonte, [fundo(), fundo(tipo="fechada")])

        def faixa_de_video(arquivo):
            return json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries",
                "stream=width,height:stream_side_data=rotation,side_data_type", "-of", "json",
                str(arquivo),
            ], timeout=15))["streams"][0]

        tamanhos = set()
        for giro in (0, 90, -90):
            with self.subTest(giro=giro):
                self.entrada = self.raiz / f"origem{giro}.mp4"
                self.copia = self.destino / f"copia{giro}.mp4"
                subprocess.run([
                    "ffmpeg", "-v", "error", "-display_rotation", str(giro), "-i", str(fonte),
                    "-c", "copy", str(self.entrada),
                ], check=True, timeout=15)
                if giro:
                    self.assertEqual(faixa_de_video(self.entrada)["side_data_list"][0]["rotation"], giro)
                faixa = video.inspecionar(self.entrada)
                dados = montar("teste", faixa, {"A": [aberto(0, 0.2)]}, [], {})
                anotacao.gravar(self.entrada, self.copia, faixa, {"docas": {"A": FRENTE}}, dados, {})
                self.conferir_tempos(dados)
                copia = faixa_de_video(self.copia)
                tipos = [s["side_data_type"] for s in copia.get("side_data_list", [])]
                self.assertNotIn("Display Matrix", tipos)
                tamanhos.add((copia["width"], copia["height"]))
                self.ler_marcas()  # decodificação padrão com painel à direita
        self.assertEqual(len(tamanhos), 1)


@unittest.skipUnless(FERRAMENTAS and EXTRAS and PESO and find_spec("onnxruntime"),
                     "Requer opcionais de análise, FFmpeg, FFprobe e VISAO_DOCA_YOLOX")
class TestAnaliseCPU(ParSintetico):
    def analisar(self, cena):
        sintetizar(self.entrada, self.config, cena)
        original = self.entrada.read_bytes()
        resposta = self.executar()
        self.assertEqual(resposta.returncode, 0, resposta.stderr)
        self.assertIn("com análise visual", resposta.stdout)
        self.assertEqual(self.entrada.read_bytes(), original)
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config, self.destino})
        self.assertEqual({p.name for p in self.destino.iterdir()}, {"video.mp4", "resultado.json"})
        dados = json.loads((self.destino / "resultado.json").read_bytes())
        self.assertEqual(dados["versao"], "1.0")
        self.conferir_tempos(dados)
        self.ler_marcas()
        doca, = dados["docas"]
        self.assertEqual(doca["id"], "A")
        r = doca["resumo"]
        self.assertAlmostEqual(sum(r["estado_s"].values()), dados["duracao_s"])
        self.assertLessEqual(r["espera_s"] + r["pausa_com_veiculo_s"],
                             r["estado_s"]["aberta_com_veiculo"] + r["estado_s"]["aberta_sem_veiculo"])
        fim = 0
        for trecho in doca["linha_do_tempo"]:
            self.assertEqual(fim, trecho["inicio_s"])
            self.assertTrue(trecho["sinais"] and trecho["fluxo"])
            fim = trecho["fim_s"]
            self.assertGreater(fim, trecho["inicio_s"])
        self.assertEqual(fim, dados["duracao_s"])
        return dados["ocorrencias"], doca["linha_do_tempo"], r

    def test_espera_confirmada_aos_30_s(self):
        from cenas_fluxo import espera

        ocorrencias, linha, resumo = self.analisar(espera)
        o, = ocorrencias
        self.assertEqual((o["id"], o["doca_id"], o["tipo"]), ("o1", "A", "espera_doca"))
        self.assertEqual((o["inicio_s"], o["confirmacao_s"], o["fim_s"]), (0, 30, 31))
        self.assertEqual((o["limite_inicio"], o["limite_fim"]), ("arquivo", "arquivo"))
        self.assertEqual(resumo["espera_s"], 31)
        self.assertEqual([self.barras(t, anotacao.AVISO) for t in (29.8, 30, 30.8)], [0, 2, 2])

    def test_obstrucao_sem_fechar_a_porta(self):
        from cenas_fluxo import obstrucao

        ocorrencias, linha, resumo = self.analisar(obstrucao)
        self.assertEqual(ocorrencias, [])
        self.assertEqual(resumo["espera_s"], 2)
        self.assertTrue(all(t["porta"] == "aberta" for t in linha))
        self.assertEqual([(t["inicio_s"], t["fim_s"]) for t in linha
                          if t["fluxo"] == "nao_observavel"], [(1, 1.6)])
        self.assertEqual([self.barras(t, anotacao.INCERTO) for t in (0.9, 1, 1.5, 1.6)], [0, 1, 1, 0])
        self.assertFalse(any(self.barras(t, anotacao.AVISO) for t in self.tempos))

    def test_travessias_e_fechamento_irregulares(self):
        from cenas_fluxo import ida_e_volta

        ocorrencias, linha, resumo = self.analisar(ida_e_volta)
        self.assertEqual(ocorrencias, [])
        self.assertEqual([(t["inicio_s"], t["fim_s"]) for t in linha
                          if t["fluxo"] == "transferencia"], [(1.3, 2.4), (2.9, 4)])
        self.assertEqual((resumo["estado_s"]["fechada"], resumo["espera_s"]), (0.8, 2.7))
        self.assertEqual([self.barras(t, anotacao.TRANSFERENCIA)
                          for t in (1.2, 1.3, 2.3, 2.4, 2.8, 2.9, 3.9, 4)], [0, 1, 1, 0]*2)
        self.assertEqual([self.barras(t, anotacao.FECHADA) for t in (4.8, 4.9)], [0, 1])

    def test_sem_opcionais_nao_publica_par_vazio(self):
        from cenas_fluxo import obstrucao

        sintetizar(self.entrada, self.config, obstrucao)
        resposta = self.executar("-S")
        self.assertEqual(resposta.returncode, 1)
        self.assertIn("NumPy", resposta.stderr)
        self.assertNotIn("privado", resposta.stderr)
        self.assertFalse(self.destino.exists())
