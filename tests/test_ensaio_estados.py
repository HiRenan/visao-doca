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

    def medir(self, imagens, vao=None, *, taxa=10):
        from cenas_docas import gravar

        with tempfile.TemporaryDirectory() as pasta:
            entrada = Path(pasta) / "controle.mp4"
            config = Path(pasta) / "vista.json"
            saida = Path(pasta) / "saida.jsonl"
            dados = json.loads(EXEMPLO.read_bytes())
            vista = dados["calibracao"]["cam-1"]
            vista["area_util"] = [0, 0, 1, 1]
            vista["docas"]["d1"]["vao"] = vao or self.VAO
            config.write_text(json.dumps(dados), encoding="utf-8")
            gravar(entrada, imagens, taxa=taxa)
            resposta = executar(entrada, "--camera", "cam-1", "--config", config, "--saida", saida)
            self.assertEqual(resposta.returncode, 0, resposta.stderr)
            meta, *quadros, resumo = map(json.loads, saida.read_bytes().splitlines())
        passo = 30000 // taxa
        duracao = len(imagens) * passo
        self.assertEqual(meta["metadados"]["duracao_pts"], duracao)
        self.assertEqual(meta["metadados"]["escala_pts"], 30000)
        self.assertEqual(meta["metadados"]["primeiro_pts"], 0)
        self.assertEqual([(q["pts"], q["pts_original"], q["tempo_s"]) for q in quadros],
                         [(pts, pts, pts / 30000) for pts in range(0, duracao, passo)])
        self.assertEqual(sum(resumo["estado_pts"].values()), duracao)
        return [q["docas"]["d1"] for q in quadros], resumo

    def test_perspectiva_deslocada_perde_e_recupera_uma_lateral(self):
        from cenas_docas import INCLINADO, cena, pintar_faixa

        livre = cena("livre", (640, 360), INCLINADO, deslocamento=-14)
        oculto = livre.copy()
        pintar_faixa(oculto, INCLINADO, 2, 50, 32, 97, 130)
        for taxa in (10, 30):
            with self.subTest(taxa=taxa):
                imagens = [livre] * taxa + [oculto] * taxa + [livre] * taxa
                quadros, resumo = self.medir(imagens, INCLINADO, taxa=taxa)
                self.assertEqual([q["medidas"]["par_principal_valido"] for q in quadros],
                                 [True] * taxa + [False] * taxa + [True] * taxa)
                self.assertEqual([
                    (t["inicio_pts"], t["fim_pts"], t["porta"], t["veiculo"],
                     t["inicio_porta_pts"], t["confirmacao_porta_pts"], t["confirmacao_veiculo_pts"])
                    for t in resumo["intervalos"]
                ], [
                    (0, 30000, "aberta", False, 0, 15000, 15000),
                    (30000, 60000, "inconclusiva", None, None, None, None),
                    (60000, 90000, "aberta", False, 60000, 75000, 75000),
                ])

    def test_perspectiva_deslocada_recusa_ligacoes_externas(self):
        from cenas_docas import ligacoes_externas

        self.conferir_ligacoes((caso, controle, ligada, controle)
                               for caso, controle, ligada in ligacoes_externas())

    def test_perspectiva_deslocada_recusa_faixa_curta_entre_as_pontas(self):
        from cenas_docas import faixas_curtas

        self.conferir_ligacoes(faixas_curtas())

    def conferir_ligacoes(self, casos):
        from cenas_docas import RETO

        for caso, controle, ligada, final in casos:
            painel = caso == "painel"
            porta = "fechada" if painel else "inconclusiva"
            for taxa in (10, 30):
                with self.subTest(caso=caso, taxa=taxa):
                    imagens = [controle] * taxa + [ligada] * taxa + [final] * taxa
                    quadros, resumo = self.medir(imagens, RETO, taxa=taxa)
                    for q in quadros:
                        self.assertEqual(q["candidato"]["porta"], porta)
                        self.assertIsNone(q["candidato"]["veiculo"])
                    self.assertEqual([
                        (t["inicio_pts"], t["fim_pts"], t["porta"], t["veiculo"],
                         t["inicio_porta_pts"], t["confirmacao_porta_pts"], t["confirmacao_veiculo_pts"])
                        for t in resumo["intervalos"]
                    ], [(0, 90000, porta, None, 0 if painel else None, 15000 if painel else None, None)])

    def conferir_inconclusivo(self, quadros, resumo):
        duracao = len(quadros) * 3000
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], duracao)
        trechos = resumo["intervalos"]
        self.assertEqual(trechos[0]["limite_inicio"], "arquivo")
        self.assertEqual(trechos[-1]["limite_fim"], "arquivo")
        fim = 0
        for trecho in trechos:
            self.assertEqual(trecho["inicio_pts"], fim)
            self.assertGreater(trecho["fim_pts"], fim)
            fim = trecho["fim_pts"]
            self.assertEqual(trecho["porta"], "inconclusiva")
            for campo in ("veiculo", "inicio_porta_pts", "confirmacao_porta_pts",
                          "confirmacao_veiculo_pts"):
                self.assertIsNone(trecho[campo])
        self.assertEqual(fim, duracao)
        for quadro in quadros:
            self.assertEqual(quadro["candidato"]["porta"], "inconclusiva")
            self.assertIsNone(quadro["candidato"]["veiculo"])
            self.assertFalse(quadro["medidas"]["painel"]["bases_y"])

    def test_marcas_proximas_nao_confirmam_fechamento(self):
        from cenas_docas import INCLINADO, RETO, marcas_proximas

        for vao in (RETO, INCLINADO):
            with self.subTest(vao=vao):
                imagens = []
                for _, marca, luz, par, afastadas in marcas_proximas(vao):
                    imagens.extend([marca] * 10 + [par] * 10 + [marca] * 10)
                    imagens.extend([luz] * 10 + [afastadas] * 10)
                self.conferir_inconclusivo(*self.medir(imagens, vao))

    def test_transicao_interna_em_dois_passos_nao_confirma_fechamento(self):
        from cenas_docas import RETO, transicao_interna

        for refletida in (False, True):
            with self.subTest(refletida=refletida):
                fixa, par = transicao_interna(RETO, refletida=refletida)
                imagens = [fixa] * 10 + [par] * 10 + [fixa] * 10
                self.conferir_inconclusivo(*self.medir(imagens, RETO))

    def test_volta_do_patamar_nao_confirma_fechamento_com_marca_vizinha(self):
        from cenas_docas import RETO, marcas_no_patamar

        for tipo, antes, depois in marcas_no_patamar(RETO):
            with self.subTest(tipo=tipo):
                imagens = [antes] * 10 + [depois] * 10 + [antes] * 10
                self.conferir_inconclusivo(*self.medir(imagens, RETO))

    def test_volta_do_patamar_nao_confirma_fechamento_ao_prolongar_a_luz(self):
        from cenas_docas import RETO, luz_em_dois_saltos

        for saida in ((11, 11, 11), (11, 10, 9)):
            with self.subTest(saida=saida):
                curta = luz_em_dois_saltos(RETO, saida[:2])
                longa = luz_em_dois_saltos(RETO, saida)
                imagens = [curta] * 10 + [longa] * 10 + [curta] * 10
                self.conferir_inconclusivo(*self.medir(imagens, RETO))

    def test_volta_do_patamar_nao_confirma_fechamento_com_pico_na_ponta(self):
        from cenas_docas import RETO, luz_com_pico_na_ponta

        luz, pico = luz_com_pico_na_ponta(RETO)
        imagens = [luz] * 10 + [pico] * 10 + [luz] * 10
        self.conferir_inconclusivo(*self.medir(imagens, RETO))

    def conferir_fechamento_continuo(self, quadros, resumo):
        self.assertEqual(resumo["estado_pts"]["fechada"], 90000)
        for quadro in quadros:
            self.assertEqual(quadro["candidato"]["porta"], "fechada")
            self.assertIsNone(quadro["candidato"]["veiculo"])
        self.assertEqual(len(resumo["intervalos"]), 1)
        trecho = resumo["intervalos"][0]
        self.assertEqual((trecho["inicio_pts"], trecho["fim_pts"]), (0, 90000))
        self.assertEqual((trecho["porta"], trecho["veiculo"]), ("fechada", None))
        self.assertEqual(trecho["inicio_porta_pts"], 0)
        self.assertEqual(trecho["confirmacao_porta_pts"], 15000)
        self.assertIsNone(trecho["confirmacao_veiculo_pts"])

    def test_volta_do_patamar_preserva_fechamento_com_junta_distante(self):
        from cenas_docas import RETO, base_com_junta_distante

        normal, realce = base_com_junta_distante(RETO)
        _, mesmo_tom = base_com_junta_distante(RETO, contraste=26)
        for caso, antes in (("realce temporário", normal), ("junta variável", mesmo_tom),
                            ("realce e junta fixos", realce)):
            with self.subTest(caso=caso):
                imagens = [antes] * 10 + [realce] * 10 + [antes] * 10
                self.conferir_fechamento_continuo(*self.medir(imagens, RETO))

    def test_volta_do_patamar_preserva_fechamento_ao_suavizar_segunda_junta(self):
        from cenas_docas import RETO, base_com_junta_distante, pintar_faixa

        _, direta = base_com_junta_distante(RETO)
        pintar_faixa(direta, RETO, 0, 94, 100, 96, 86)
        suave = direta.copy()
        pintar_faixa(suave, RETO, 0, 94, 100, 95, 93)
        imagens = [direta] * 10 + [suave] * 10 + [direta] * 10
        self.conferir_fechamento_continuo(*self.medir(imagens, RETO))

    def test_transicao_interna_preserva_fechamento_com_sombra(self):
        from cenas_docas import RETO, base_suavizada

        base, sombra = base_suavizada(RETO)
        imagens = [base] * 10 + [sombra] * 10 + [base] * 10
        self.conferir_fechamento_continuo(*self.medir(imagens, RETO))

    def test_marcas_na_borda_da_base_nao_confirmam_fechamento(self):
        from cenas_docas import INCLINADO, RETO, marcas_na_borda

        for vao in (RETO, INCLINADO):
            for sinal in (-1, 1):
                with self.subTest(vao=vao, sinal=sinal):
                    isolada, par = marcas_na_borda(vao, sinal)
                    imagens = [isolada] * 10 + [par] * 10 + [isolada] * 10
                    self.conferir_inconclusivo(*self.medir(imagens, vao))

    def test_apoio_da_base_parcial_nao_confirma_fechamento(self):
        from cenas_docas import INCLINADO, RETO, apoios_parciais

        for vao in (RETO, INCLINADO):
            with self.subTest(vao=vao):
                imagens = []
                for _, _, original, alterada in apoios_parciais(vao):
                    imagens.extend([original] * 10 + [alterada] * 10 + [original] * 10)
                self.conferir_inconclusivo(*self.medir(imagens, vao))

    def test_apoio_da_base_completa_com_luz_ou_fechamento_temporario(self):
        from cenas_docas import INCLINADO, RETO, par_com_faixa, pintar_faixa

        for vao in (RETO, INCLINADO):
            with self.subTest(vao=vao):
                _, fechada = par_com_faixa("fechada", vao)
                iluminada = fechada.copy()
                pintar_faixa(iluminada, vao, 15, 85, 85, 87, 130)
                _, risco = par_com_faixa("sem base", vao)
                pintar_faixa(risco, vao, 0, 91, 100, 92, 74)
                completa = risco.copy()
                pintar_faixa(completa, vao, 0, 91, 100, 93, 74)
                self.assertEqual(completa.tobytes(), fechada.tobytes())
                imagens = [fechada] * 10 + [iluminada] * 10 + [fechada] * 10
                imagens.extend([risco] * 10 + [completa] * 10 + [risco] * 10)
                quadros, resumo = self.medir(imagens, vao)
                self.assertEqual(resumo["estado_pts"]["fechada"], 120000)
                self.assertEqual(resumo["estado_pts"]["inconclusivo"], 60000)
                for i, quadro in enumerate(quadros):
                    porta = "fechada" if i < 30 or 40 <= i < 50 else "inconclusiva"
                    self.assertEqual(quadro["candidato"]["porta"], porta)
                    self.assertIsNone(quadro["candidato"]["veiculo"])
                self.assertEqual([(t["inicio_pts"], t["fim_pts"], t["inicio_porta_pts"],
                                   t["confirmacao_porta_pts"]) for t in resumo["intervalos"]],
                                 [(0, 90000, 0, 15000), (90000, 120000, None, None),
                                  (120000, 150000, 120000, 135000), (150000, 180000, None, None)])
                for trecho in resumo["intervalos"]:
                    self.assertIsNone(trecho["veiculo"])
                    self.assertIsNone(trecho["confirmacao_veiculo_pts"])

    def test_marca_no_painel_nao_confirma_porta_nem_veiculo(self):
        from cenas_docas import marcas_no_painel

        for tipo, vao, original, alterada in marcas_no_painel():
            with self.subTest(tipo=tipo, vao=vao):
                quadros, resumo = self.medir([original] * 10 + [alterada] * 10 + [original] * 10, vao)
                self.conferir_inconclusivo(quadros, resumo)
                for quadro in quadros:
                    candidato = quadro["candidato"]
                    painel = quadro["medidas"]["painel"]
                    if tipo == "conflito":
                        self.assertIn("Conflito", candidato["motivo"])
                        self.assertEqual(painel["juntas_y"], [11, 23, 35, 48])
                    elif tipo == "sem base":
                        self.assertIn("sem fechamento", candidato["motivo"])
                    else:
                        self.assertFalse(painel["juntas_y"])

    def test_faixa_clara_nao_interrompe_fechamento_nem_confirma_abertura(self):
        from cenas_docas import RETO, par_com_faixa

        for tipo, porta, veiculo, estado in (
            ("fechada", "fechada", None, "fechada"),
            ("conflito", "inconclusiva", None, "inconclusivo"),
            ("sem base", "inconclusiva", None, "inconclusivo"),
            ("livre", "aberta", False, "aberta_sem_veiculo"),
        ):
            with self.subTest(tipo=tipo):
                normal, realce = par_com_faixa(tipo)
                quadros, resumo = self.medir([normal] * 10 + [realce] * 10 + [normal] * 10, RETO)
                for quadro in quadros:
                    candidato = quadro["candidato"]
                    self.assertEqual((candidato["porta"], candidato["veiculo"]), (porta, veiculo))
                    if tipo == "conflito":
                        self.assertIn("Conflito", candidato["motivo"])
                self.assertEqual(len(resumo["intervalos"]), 1)
                trecho = resumo["intervalos"][0]
                self.assertEqual((trecho["porta"], trecho["veiculo"]), (porta, veiculo))
                self.assertEqual(trecho["estado"], estado)
                self.assertEqual(resumo["estado_pts"][estado], 90000)
                self.assertEqual((trecho["inicio_pts"], trecho["fim_pts"]), (0, 90000))
                self.assertEqual((trecho["limite_inicio"], trecho["limite_fim"]), ("arquivo", "arquivo"))
                visivel = porta != "inconclusiva"
                self.assertEqual(trecho["inicio_porta_pts"], 0 if visivel else None)
                self.assertEqual(trecho["confirmacao_porta_pts"], 15000 if visivel else None)
                self.assertEqual(trecho["confirmacao_veiculo_pts"], 15000 if veiculo is not None else None)

    def conferir_abertura_sem_contexto(self, imagens):
        quadros, resumo = self.medir(imagens)
        candidatos = [q["candidato"] for q in quadros]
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
        quadros, resumo = self.medir(imagens)
        self.assertEqual(resumo["estado_pts"]["fechada"], 0)
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], 120000)
        self.assertTrue(all(q["candidato"]["porta"] == "inconclusiva" for q in quadros))
        self.assertTrue(all(t["confirmacao_porta_pts"] is None for t in resumo["intervalos"]))

    def test_arestas_internas_preservam_conflito_entre_painel_e_profundidade(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        piso = cena("livre", (400, 640), self.VAO)
        desenho = ImageDraw.Draw(piso)
        desenho.rectangle((0, 326, 399, 639), fill=(130,) * 3)
        desenho.polygon([(152, 326), (248, 326), (336, 640), (64, 640)], fill=(191,) * 3)
        for y in (10, 24, 40, 46):
            desenho.rectangle((0, round(y * 6.4), 399, round((y + 1) * 6.4) - 1), fill=(48,) * 3)
        desenho.rectangle((0, 614, 399, 639), fill=(81,) * 3)
        interno = piso.copy()
        ImageDraw.Draw(interno).polygon(
            [(192, 326), (208, 326), (276, 538), (124, 538)], fill=(71,) * 3,
        )

        quadros, resumo = self.medir([piso] * 10 + [interno] * 7 + [piso] * 10)
        motivo = "Conflito entre juntas do painel e profundidade."
        for i, quadro in enumerate(quadros):
            self.assertEqual(quadro["candidato"], {
                "porta": "inconclusiva", "veiculo": None, "motivo": motivo,
            })
            m = quadro["medidas"]
            self.assertEqual(m["painel"]["juntas_y"], [10, 24, 46])
            self.assertEqual(m["painel"]["bases_y"], [95])
            if 10 <= i < 17:
                self.assertLess(m["direita"]["x82"] - m["esquerda"]["x82"], 40)
                par = m["par_alternativo"]
                self.assertGreaterEqual(par["direita"]["x82"] - par["esquerda"]["x82"], 40)
                for lado in ("esquerda", "direita"):
                    self.assertGreaterEqual(par[lado]["apoio"], 0.8)
            else:
                self.assertNotIn("par_alternativo", m)
        self.assertEqual(resumo["estado_pts"]["fechada"], 0)
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], 81000)
        trecho, = resumo["intervalos"]
        self.assertEqual((trecho["inicio_pts"], trecho["fim_pts"]), (0, 81000))
        self.assertEqual((trecho["porta"], trecho["estado"]), ("inconclusiva", "inconclusivo"))
        self.assertEqual(trecho["motivo"], motivo)
        for campo in ("inicio_porta_pts", "confirmacao_porta_pts", "veiculo", "confirmacao_veiculo_pts"):
            self.assertIsNone(trecho[campo])

    def test_passagem_sobre_painel_interrompe_fechamento_sem_confirmar_abertura(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        painel = cena("fechada", (400, 640), self.VAO)

        def passagem(dx, tom):
            imagem = painel.copy()
            desenho = ImageDraw.Draw(imagem)
            cor = (tom,) * 3

            def ponto(x, y):
                return round((x + dx) * 4), round(y * 6.4)

            desenho.ellipse([ponto(43, 6), ponto(57, 21)], fill=cor)
            desenho.rectangle([ponto(46, 15), ponto(54, 25)], fill=cor)
            tronco = [(32, 25), (44, 20), (56, 20), (68, 25),
                      (62, 41), (60, 53), (40, 53), (38, 41)]
            desenho.polygon([ponto(x, y) for x, y in tronco], fill=cor)
            braco = [(35, 24), (42, 30), (34, 51), (27, 53)]
            perna = [(40, 51), (50, 51), (50, 56), (30, 86), (20, 86)]
            for lado in (-1, 1):
                for forma in (braco, perna):
                    desenho.polygon([ponto(50 + lado * (x - 50), y) for x, y in forma], fill=cor)
            for x in (16, 70):
                desenho.rectangle([ponto(x, 85), ponto(x + 14, 88)], fill=cor)
            return imagem

        figuras = [passagem(dx, 93) for dx in range(-3, 4)]
        claras = [passagem(dx, 175) for dx in range(-3, 4)]
        for nome, bloco in (("original", figuras), ("curta", figuras[2:4]),
                            ("longa", figuras * 4), ("clara", claras)):
            with self.subTest(cena=nome):
                self.conferir_conflito_no_painel(painel, bloco, [11, 23, 35, 48, 61, 74], 91)

    def test_marca_perto_da_ultima_junta_preserva_fechamento_e_conflito(self):
        from PIL import Image, ImageDraw

        vertices = [(41, 9), (59, 9), (59, 51), (80, 86), (20, 86), (41, 51)]
        for inteira in (False, True):
            with self.subTest(marca_inteira=inteira):
                painel = Image.new("RGB", (400, 640), (148,) * 3)
                desenho = ImageDraw.Draw(painel)
                for y, tom in ((12, 62), (28, 152), (49, 52), (91, 160)):
                    desenho.rectangle((0, round(y * 6.4), 399, 639), fill=(tom,) * 3)
                # A marca acrescenta a linha 42 a seis células da junta em 48.
                faixas = [(0, 399)] if inteira else [(0, 80), (320, 399)]
                for x0, x1 in faixas:
                    desenho.rectangle((x0, round(43 * 6.4), x1, round(49 * 6.4) - 1), fill=(199,) * 3)
                bloco = []
                for passo in range(-3, 4):
                    imagem = painel.copy()
                    placa = [(round((x + passo / 2) * 4), round(y * 6.4)) for x, y in vertices]
                    ImageDraw.Draw(imagem).polygon(placa, fill=(93,) * 3)
                    bloco.append(imagem)
                self.conferir_conflito_no_painel(painel, bloco, [11, 27, 48], 90)

    def conferir_conflito_no_painel(self, painel, bloco, juntas, base):
        quadros, resumo = self.medir([painel] * 10 + bloco + [painel] * 10)
        candidatos = [q["candidato"] for q in quadros]
        volta = 30000 + len(bloco) * 3000
        self.assertEqual(resumo["estado_pts"]["fechada"], 60000)
        self.assertEqual(resumo["estado_pts"]["inconclusivo"], volta - 30000)
        self.assertEqual([q["porta"] for q in candidatos],
                         ["fechada"] * 10 + ["inconclusiva"] * len(bloco) + ["fechada"] * 10)
        self.assertTrue(all(q["veiculo"] is None for q in candidatos))
        antes, durante, depois = resumo["intervalos"]
        for trecho, inicio, fim, porta, estado, inicio_porta, confirmacao in (
            (antes, 0, 30000, "fechada", "fechada", 0, 15000),
            (durante, 30000, volta, "inconclusiva", "inconclusivo", None, None),
            (depois, volta, volta + 30000, "fechada", "fechada", volta, volta + 15000),
        ):
            self.assertEqual((trecho["inicio_pts"], trecho["fim_pts"]), (inicio, fim))
            self.assertEqual((trecho["porta"], trecho["estado"]), (porta, estado))
            self.assertEqual(trecho["inicio_porta_pts"], inicio_porta)
            self.assertEqual(trecho["confirmacao_porta_pts"], confirmacao)
            self.assertIsNone(trecho["veiculo"])
            self.assertIsNone(trecho["confirmacao_veiculo_pts"])
        self.assertIn("Conflito entre arestas convergentes e juntas laterais", durante["motivo"])
        for quadro in quadros[10:-10]:
            self.assertEqual(quadro["candidato"]["motivo"], durante["motivo"])
            sinais = quadro["medidas"]["painel"]
            self.assertEqual(sinais["juntas_laterais_y"], juntas)
            self.assertEqual(sinais["bases_y"], [base])
            self.assertEqual(len(sinais["apoio_juntas_laterais"]), len(juntas))
            self.assertLess(len(sinais["juntas_y"]), 3)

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
