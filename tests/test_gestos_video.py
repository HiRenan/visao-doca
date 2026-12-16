from importlib.util import find_spec
import json
import unittest
from unittest.mock import patch

from cenas_presencas import VERSOES
from test_video_anotado import EXTRAS, FERRAMENTAS, PESO, ParSintetico, sintetizar
from visao_doca import ErroProcessamento, anotacao, video
from visao_doca.apresentacao import quadros
from visao_doca.processamento import processar


@unittest.skipUnless(FERRAMENTAS and EXTRAS, "Requer FFmpeg, FFprobe, Pillow e NumPy")
class TestGestosVideo(ParSintetico):
    def controlado(self, x=304, altura=120):
        from cenas_gestos import caixa

        with (patch("visao_doca.observacao.ler_pesos", return_value=b"simulado"),
              patch("visao_doca.observacao.versoes", return_value=VERSOES),
              patch("visao_doca.yolox.Detector") as detector):
            detectar = detector.return_value.detectar
            detectar.side_effect = [[caixa(x, 318 if i == 0 else 288, 120 if i < 3 else altura)]
                                    for i in range(5)]
            processar(str(self.entrada), "ensaio", str(self.config), str(self.destino),
                      modelo="simulado.onnx")
        self.assertEqual(detectar.call_count, 5)
        return json.loads((self.destino / "resultado.json").read_bytes())

    def conferir_acao(self, dados):
        self.assertEqual(dados["versao"], "1.0")
        self.assertEqual([o["tipo"] for o in dados["ocorrencias"]], ["interacao"])
        o, = dados["ocorrencias"]
        self.assertEqual((o["inicio_s"], o["fim_s"]), (1.1, 1.4))
        self.assertEqual((o["decisao"], o["confirmacao_s"]), ("revisao", None))
        self.assertIn("base", " ".join(o["sinais"]))
        self.assertEqual((o["limite_inicio"], o["limite_fim"]), ("observado", "observado"))
        self.assertEqual(o["confianca"]["nivel"], "media")
        self.assertEqual([p["zona"] for p in dados["presencas"]], ["critica", "circulacao"])
        self.assertEqual(o["visita_id"], dados["presencas"][0]["visitas"][0]["id"])
        self.assertEqual([p["duracao_ativa_s"] for p in dados["presencas"]], [2.5, 2.5])
        self.assertEqual(dados["docas"][0]["resumo"]["estado_s"]["fechada"], 2.5)
        self.assertEqual(dados["docas"][0]["resumo"]["ocupacao_s"], 2.5)
        for t, cenas in quadros(dados, video.inspecionar(self.entrada)):
            painel = " ".join(linha for _, linha in anotacao.painel(t, cenas))
            for texto in ("REVISÃO  o1  |  interação / " + o["visita_id"], o["motivo"],
                          *o["sinais"], "Confiança heurística média", "Fim em 1,4 s"):
                self.assertEqual(texto in painel, 11 <= 10*t < 14)
        self.conferir_tempos(dados)
        self.ler_marcas()
        self.assertEqual([t for t in self.tempos if self.barras(t, anotacao.REVISAO)],
                         self.tempos[11:14])
        self.assertTrue(all(self.barras(t, anotacao.REVISAO) == 2 for t in self.tempos[11:14]))

    def test_revisao_entre_amostras_com_porta_fechada(self):
        from cenas_gestos import breve

        sintetizar(self.entrada, self.config, breve)
        self.conferir_acao(self.controlado())

    def test_manchas_alternadas_sem_percurso_comum(self):
        from cenas_gestos import lateral

        sintetizar(self.entrada, self.config, lambda: lateral("manchas"))
        dados = self.controlado(448)
        self.assertTrue(dados["presencas"])
        self.assertEqual(dados["ocorrencias"], [])

    def test_recuo_precisa_vir_da_imagem_mesmo_quando_a_caixa_muda(self):
        from cenas_gestos import lateral

        for caso in ("estático", "recuo"):
            imagens, opcoes = lateral(caso)
            if caso == "estático":
                self.assertEqual(len({im.tobytes() for im in imagens[13:17]}), 1)
            self.entrada = self.raiz / f"{caso}.mp4"
            sintetizar(self.entrada, self.config, lambda: (imagens, opcoes))
            for altura in (120, 140, 150):
                with self.subTest(caso=caso, altura=altura):
                    self.destino = self.raiz / f"{caso}-{altura}"
                    self.copia = self.destino / "video.mp4"
                    dados = self.controlado(448, altura)
                    acoes = [(o["inicio_s"], o["fim_s"]) for o in dados["ocorrencias"]]
                    self.assertEqual(acoes, [(1.2, 1.7)] if caso == "recuo" else [])
                    self.conferir_tempos(dados)
                    self.ler_marcas()
                    self.assertEqual([t for t in self.tempos if self.barras(t, anotacao.REVISAO)],
                                     self.tempos[12:17] if caso == "recuo" else [])

    def test_falha_na_regiao_nao_publica_parcial(self):
        from cenas_gestos import breve

        sintetizar(self.entrada, self.config, breve)
        with (patch("visao_doca.sinais_gesto.Regiao.medir", side_effect=ValueError),
              self.assertRaisesRegex(ErroProcessamento, "dados e tempos")):
            self.controlado()
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config})

    @unittest.skipUnless(PESO and find_spec("onnxruntime"), "Requer YOLOX local e ONNX Runtime")
    def test_cli_com_detector_real_sobre_desenhos(self):
        from cenas_gestos import breve, silhueta

        for i, cena in enumerate((silhueta, lambda: silhueta(False), breve)):
            with self.subTest(caso=i):
                self.entrada = self.raiz / f"entrada{i}.mp4"
                self.destino = self.raiz / f"par{i}"
                self.copia = self.destino / "video.mp4"
                sintetizar(self.entrada, self.config, cena)
                resposta = self.executar()
                self.assertEqual(resposta.returncode, 0, resposta.stderr)
                dados = json.loads((self.destino / "resultado.json").read_bytes())
                if i == 0:
                    self.conferir_acao(dados)
                else:
                    self.conferir_tempos(dados)
                    self.ler_marcas()
                    self.assertFalse(any(self.barras(t, anotacao.REVISAO) for t in self.tempos))
                    self.assertFalse(dados["ocorrencias"])
                    # Sem extensão na silhueta. No desenho geométrico perde-se a pessoa.
                    self.assertEqual(bool(dados["presencas"]), i == 1)
