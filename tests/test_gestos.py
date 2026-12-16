from copy import deepcopy
from fractions import Fraction
from importlib.util import find_spec
import unittest

from test_avisos import aberto, visita
from visao_doca.amostragem import amostrar
from visao_doca.gestos import Alcance, Corpo, Episodio, Sequencia, sem_disputa
from visao_doca.resultado import montar
from visao_doca.video import Faixa


class TestSequencia(unittest.TestCase):
    def test_docas_em_disputa_nao_duplicam_a_acao_ou_cortam_outro_rastro(self):
        inicial = Episodio("A", "r1", "base", 0, 5)
        outro = Episodio("B", "r2", "base", 5, 10)
        depois = Episodio("B", "r1", "base", 20, 25)
        disputa = [Episodio("A", "r1", "base", 5, 20),
                   Episodio("B", "r1", "base", 5, 10), Episodio("B", "r1", "base", 12, 15)]
        self.assertCountEqual(sem_disputa([depois, outro, *disputa, inicial]), [inicial, outro, depois])

    def test_amostras_do_gesto_breve_e_pts_irregulares(self):
        for hz in (10, 30):
            faixa = Faixa(30000, 12345, list(range(0, 120000, 30000 // hz)), 120000)
            for tempos, n in ((faixa.pts, 3 * hz // 10), (amostrar(faixa, 2, 0, None).pts, 0)):
                self.assertEqual(sum(33000 <= t < 42000 for t in tempos), n)
        faixa = Faixa(1000, 12345, [0, 490, 505, 999, 1040, 1190, 1320, 1400, 1510, 1990,
                                    2010, 2500, 2900, 3050, 3500], 4000)
        self.assertEqual(amostrar(faixa, 2, 0, None).pts,
                         [0, 505, 1040, 1510, 2010, 2500, 3050, 3500])

    def test_so_retorno_observado_com_vinculo_continuo_fecha_o_episodio(self):
        for interrupcao in ("nenhuma", "perda", "retomada", "oclusão", "salto"):
            with self.subTest(interrupcao=interrupcao):
                seq = Sequencia("A", 1000)
                seq.amostrar(0, {"r": (Corpo((300, 320), 120), False)})
                perto = Corpo((300, 288), 120)
                seq.amostrar(505, {"r": (perto, True)})
                curto = Alcance("base", (330, 225), frozenset(range(8)))
                seq.medir(859, {"r": curto})
                seq.medir(936, {"r": Alcance("base", (345, 245), frozenset(range(12)))})
                if interrupcao == "perda":
                    seq.amostrar(1000, {})
                if interrupcao == "oclusão":
                    seq.medir(1000, None)
                seq.amostrar(1010, {"r": (Corpo((330, 288), 120) if interrupcao == "salto"
                                           else perto, interrupcao != "retomada")})
                seq.medir(1120, {"r": curto})
                seq.medir(1190, {})
                esperado = [Episodio("A", "r", "base", 859, 1190)]
                self.assertEqual(seq.episodios, esperado if interrupcao == "nenhuma" else [])

    def test_troca_de_rastro_nao_comprova_retorno_nem_pico_do_outro_gesto(self):
        # A ponta de um gesto some no mesmo quadro em que o outro alcança o pico.
        curto = Alcance("base", (330, 225), frozenset(range(8)))
        pico = Alcance("base", (350, 241), frozenset(range(12)))
        vizinho = Alcance("base", (350, 232), frozenset(range(20, 28)))
        distante = Alcance("base", (474, 225), frozenset(range(40, 48)))
        for inversa in (False, True):
            for quadro in (None, 1300, 1400):
                with self.subTest(inversa=inversa, sobreposicao=quadro):
                    seq = Sequencia("A", 1000)

                    def medir(pts, **sinais):
                        seq.medir(pts, dict(sorted(sinais.items(), reverse=inversa)))

                    posicoes = {"r1": 304, "r2": 386, "r3": 448}
                    for pts, y in ((0, 318), (500, 288)):
                        seq.amostrar(pts, {r: (Corpo((x, y), 120), pts > 0)
                                           for r, x in posicoes.items()})
                    medir(1100, r1=curto)
                    medir(1200, r1=pico)
                    # Enquanto r1 continua visível, r2 pode ocupar o espaço que
                    # a ponta de r1 deixou ao recuar do pico.
                    inicial = vizinho.blocos | {11} if quadro == 1300 else vizinho.blocos
                    medir(1300, r1=curto, r2=vizinho._replace(blocos=inicial), r3=distante)
                    blocos = vizinho.blocos | {7} if quadro == 1400 else vizinho.blocos
                    medir(1400, r2=Alcance("base", (328, 232), blocos),
                          r3=distante._replace(ponta=(494, 241)))
                    medir(1500, r2=vizinho, r3=distante)
                    medir(1600)
                    esperados = [Episodio("A", "r3", "base", 1300, 1600)]
                    if quadro != 1400:
                        esperados.extend([Episodio("A", "r1", "base", 1100, 1400),
                                          Episodio("A", "r2", "base", 1300, 1600)])
                    self.assertCountEqual(seq.episodios, esperados)

    def test_perda_veta_o_bloco_em_disputa_so_naquele_quadro(self):
        ponta = Alcance("base", (330, 225), frozenset(range(8)))
        curto = Alcance("base", (350, 232), frozenset(range(20, 28)))
        pico = curto._replace(ponta=(328, 232))
        perdas = {"ausente": {}, "vínculo": {"a": (Corpo((304, 288), 120), False)},
                  "salto": {"a": (Corpo((304, 307), 120), True)}, "oculto": None}
        for perda, amostra in perdas.items():
            for inicio in (False, True):
                with self.subTest(perda=perda, inicio=inicio):
                    seq = Sequencia("A", 1000)
                    for pts, y in ((0, 318), (500, 288), (1000, 288)):
                        seq.amostrar(pts, {"a": (Corpo((304, y), 120), pts > 0),
                                           "b": (Corpo((386, y), 120), pts > 0)})
                    t = 1400 if amostra is None else 1500
                    seq.medir(t - 300, {"a": ponta})
                    seq.medir(t - 200, {"a": ponta._replace(ponta=(350, 241))})
                    seq.medir(t - 100, {"a": ponta} if inicio else {"a": ponta, "b": curto})
                    if amostra is None:
                        seq.interromper("a")
                    else:
                        seq.amostrar(t, {**amostra, "b": (Corpo((386, 288), 120), True)})
                    # Um bloco da ponta de a fica no início ou no pico de b.
                    disputa = (curto if inicio else pico)._replace(blocos=curto.blocos | {7})
                    seq.medir(t, {"b": disputa})
                    if inicio:
                        seq.medir(t + 50, {"b": pico})
                    seq.medir(t + 100, {"b": curto})
                    seq.medir(t + 200, {})
                    # Após um quadro livre, o mesmo bloco pode sustentar outro gesto.
                    seq.medir(t + 300, {"b": curto._replace(blocos=disputa.blocos)})
                    seq.medir(t + 400, {"b": pico})
                    seq.medir(t + 500, {"b": curto})
                    seq.medir(t + 600, {})
                    self.assertEqual(seq.episodios, [Episodio("A", "b", "base", t + 300, t + 600)])

    def test_contem_toda_a_acao_sem_dividir_visitas_ou_afetar_avisos(self):
        faixa = Faixa(30000, 1300, [], 1350000)
        linhas = {"A": [aberto(0, 45)], "B": [aberto(0, 45)]}
        visitas = [visita(0, 45, "trabalho"), visita(0, 45, "proximidade", nome="v2"),
                   visita(4, 6, "mesa", nome="v3"), visita(0, 45, "mesa", nome="v4", doca="B"),
                   visita(0, 45, "proximidade", nome="v5", rastro="r2")]
        base = montar("teste", faixa, linhas, deepcopy(visitas), {})
        episodios = [Episodio("A", r, "base", a, b) for r, a, b in
                     [("r1", 30551, 120000), ("r1", 120000, 130000), ("r1", 149000, 181000),
                      ("r3", 200000, 208000)]]
        dados = montar("teste", faixa, linhas, visitas, {}, episodios=episodios)
        for campo in ("docas", "presencas", "parametros"):
            self.assertEqual(dados[campo], base[campo])
        avisos = [o for o in dados["ocorrencias"] if o["decisao"] == "aviso"]
        for serie in (avisos, base["ocorrencias"]):
            for o in serie:
                del o["id"]
        self.assertEqual(avisos, base["ocorrencias"])
        acoes = [o for o in dados["ocorrencias"] if o["tipo"] == "interacao"]
        self.assertEqual(acoes[0]["inicio_s"], Fraction(30551, 30000))
        self.assertEqual([o["visita_id"] for o in acoes], ["v2", "v4", "v1", None])
        self.assertTrue(all(o["confirmacao_s"] is None and o["decisao"] == "revisao" for o in acoes))
        self.assertTrue(all(o["confianca"]["nivel"] == "media" for o in acoes))


@unittest.skipUnless(find_spec("numpy") and find_spec("PIL"), "Requer NumPy e Pillow")
class TestImagens(unittest.TestCase):
    def test_retorno_encoberto_por_sinal_atribuido_a_outra_pessoa(self):
        from ensaio_gestos import medir

        controle = medir("vizinha")[0]["presencas"]
        recuo = [("v1", 11, 14)]
        for oclusao in (None, (8, 10, 99)):
            # A faixa junto a r2 pode cobrir ou poupar a ponta de r1.
            for faixa, esperado in ((None, recuo), ((328, 220, 378, 236), []),
                                    ((336, 220, 378, 236), recuo)):
                with self.subTest(oclusao=oclusao, faixa=faixa):
                    dados, _ = medir("vizinha", oclusao=oclusao, cobertura=(370, 164, 410, 330),
                                     faixa_final=faixa)
                    self.assertEqual(dados["presencas"], controle)
                    self.assertEqual([(o["visita_id"], o["inicio_s"] * 10, o["fim_s"] * 10)
                                      for o in dados["ocorrencias"]], esperado)

    def test_oclusao_local_interrompe_so_o_gesto_do_rastro_encoberto(self):
        from cenas_gestos import faixa
        from ensaio_gestos import medir

        # A mesma cobertura pode atingir um dos dois corpos ou ficar longe deles.
        for hz in (10, 30):
            f = faixa(hz)
            controle = medir("dupla", f)[0]["presencas"]
            rastros = {v["id"]: p["rastro_id"] for p in controle for v in p["visitas"]}
            for x, visiveis in ((288, ["r2"]), (432, ["r1"]), (120, ["r1", "r2"])):
                area = (x, 166, x + 68, 324)
                # A volta na amostra de 1 s pode anteceder a extensão ou coincidir
                # com o pico do gesto que começou em 0,9 s.
                for inicio, fim, gesto in ((2, 4, 11), (7, 9, 11), (12, 13, 11), (14, 15, 11),
                                           (8, 10, 11), (8, 10, 9), (7, 9, 9)):
                    for tom in (0, 99, 255):
                        corte = (inicio, fim, tom)
                        with self.subTest(hz=hz, area=area, corte=corte, gesto=gesto):
                            dados, _ = medir("dupla", f, oclusao=corte, cobertura=area,
                                             inicio_gesto=gesto)
                            self.assertEqual(dados["presencas"], controle)
                            self.assertCountEqual(
                                [(rastros[o["visita_id"]], o["inicio_s"] * 10, o["fim_s"] * 10)
                                 for o in dados["ocorrencias"]],
                                [(r, gesto, gesto + 3) for r in visiveis])

    def test_oclusao_local_entre_amostras_exige_nova_aproximacao(self):
        from cenas_gestos import faixa
        from ensaio_gestos import medir

        for hz in (10, 30):
            for atraso, esperado in ((0, []), (10, [(21, 24)])):
                f = faixa(hz)
                controle = medir("base", f, atraso=atraso)[0]["presencas"]
                # Inclua uma cobertura rente à figura. O fundo ao lado continua visível.
                for area, fim in (((280, 160, 360, 325), 5), ((292, 198, 317, 319), 4)):
                    for tom in (0, 99, 255):
                        with self.subTest(hz=hz, area=area, tom=tom, atraso=atraso):
                            dados, _ = medir("base", f, oclusao=(2, fim, tom), atraso=atraso,
                                             cobertura=area)
                            self.assertEqual(dados["presencas"], controle)
                            self.assertEqual([(o["inicio_s"] * 10, o["fim_s"] * 10)
                                              for o in dados["ocorrencias"]], esperado)

    def test_mudanca_fora_do_corpo_pode_ocultar_a_ponta_ou_o_vao(self):
        from ensaio_gestos import medir

        # A mudança pequena no retorno só é distante se também poupar o alcance.
        for x, quantidade in ((328, 0), (380, 1)):
            dados, _ = medir("base", oclusao=(14, 15, 99), cobertura=(x, 216, x + 46, 232))
            self.assertEqual(len(dados["ocorrencias"]), quantidade)
        # Uma mudança ampla continua interrompendo a aproximação em toda a doca.
        dados, _ = medir("base", oclusao=(2, 3, 99), cobertura=(100, 64, 226, 209))
        self.assertEqual(dados["ocorrencias"], [])

    def test_recuperacao_sobre_a_ponta_ou_dois_corpos_nao_confirma_recuo(self):
        from cenas_fluxo import FRENTE
        from cenas_gestos import cena, desenhar, faixa
        from visao_doca.geometria import Transformacao
        from visao_doca.sinais_gesto import Regiao

        t = Transformacao.criar((640, 360), [0, 0, 1, 1], None)
        imagens = [im for im, _ in cena("base", faixa())]
        # A mudança junto a r2 fica separada, cobre a ponta de r1 ou une os corpos.
        for x, y, esperado in ((340, 216, {}), (328, 216, None), (320, 182, None)):
            with self.subTest(x=x, y=y):
                local = Regiao(FRENTE["vao"], t)
                corpos = {"r1": Corpo((304, 288), 120)}
                for imagem in imagens[9:12]:
                    rgb = imagem.tobytes()
                    self.assertFalse(local.ocultos(rgb, corpos))
                    sinais = local.medir(rgb, corpos)
                volta = imagens[14].copy()
                desenhar(volta, 366, 288)
                volta.paste((16,) * 3, (x, y, 366, y + 16))
                corpos["r2"] = Corpo((366, 288), 120)
                rgb = volta.tobytes()
                self.assertFalse(local.ocultos(rgb, corpos))
                self.assertEqual(local.medir(rgb, corpos, [sinais["r1"]]), esperado)

    def test_oclusao_com_contraste_e_deslocamento_normal_entre_amostras(self):
        from PIL import ImageDraw
        from cenas_fluxo import FRENTE, fundo
        from cenas_gestos import desenhar
        from visao_doca.geometria import Transformacao
        from visao_doca.sinais_gesto import Regiao

        t = Transformacao.criar((640, 360), [0, 0, 1, 1], None)
        local = Regiao(FRENTE["vao"], t)
        corpos = {"r1": Corpo((290, 318), 120)}
        for i in range(6):
            imagem = fundo(tipo="fechada")
            desenhar(imagem, 290 + 3*i, 318 - 6*i)
            if i == 5:
                corpos["r1"] = Corpo((305, 288), 120)
            self.assertFalse(local.ocultos(imagem.tobytes(), corpos))
        desenho = ImageDraw.Draw(imagem)
        for y in range(160, 300):
            tom = 96 + 48 * ((y // 8) % 2)
            desenho.line((280, y, 350, y), fill=(tom,) * 3)
        self.assertEqual(local.ocultos(imagem.tobytes(), corpos), {"r1"})

    def test_perda_entre_amostras_exige_nova_aproximacao_sem_cortar_visitas(self):
        from cenas_gestos import faixa
        from ensaio_gestos import medir

        # Início e fim da perda, atraso da cena e revisões em décimos de segundo.
        casos = [(2, 5, 0, []), (7, 8, 0, []), (7, 9, 0, []), (11, 12, 0, []),
                 (14, 15, 0, []), (18, 20, 0, [(11, 14)]), (7, 9, 10, [(21, 24)])]
        for hz in (10, 30):
            f = faixa(hz)
            controles = {a: medir("base", f, atraso=a)[0]["presencas"] for a in (0, 10)}
            for inicio, fim, atraso, esperado in casos:
                for tom in (0, 124, 255):
                    corte = (inicio, fim, tom)
                    with self.subTest(hz=hz, corte=corte, atraso=atraso):
                        dados, _ = medir("base", f, oclusao=corte, atraso=atraso)
                        self.assertEqual(dados["presencas"], controles[atraso])
                        self.assertEqual([(o["inicio_s"] * 10, o["fim_s"] * 10)
                                          for o in dados["ocorrencias"]], esperado)

    def test_nao_soma_extensoes_em_lados_opostos(self):
        from cenas_gestos import faixa
        from ensaio_gestos import medir

        for hz in (10, 30):
            for lado in (-1, 1):
                for alternar in (False, True):
                    with self.subTest(hz=hz, lado=lado, alternar=alternar):
                        dados, _ = medir("base", faixa(hz), lado=lado, alternar=alternar)
                        self.assertEqual(len(dados["ocorrencias"]), 0 if alternar else 1)

    def test_matriz(self):
        from ensaio_gestos import CASOS, contar, medir

        totais = []
        for caso, esperados in CASOS.items():
            with self.subTest(caso=caso):
                dados, controle = medir(caso)
                totais.append(contar(caso, controle) + contar(caso, dados))
                acoes = dados["ocorrencias"]
                if caso in ("sem aproximação", "sem retorno"):
                    esperados = []
                self.assertEqual(len(acoes), len(esperados))
                for o, (regiao, inicio, fim) in zip(sorted(acoes, key=lambda o: o["visita_id"]), esperados):
                    self.assertIn(regiao, " ".join(o["sinais"]))
                    self.assertEqual((o["inicio_s"] * 10, o["fim_s"] * 10), (inicio, fim))
                    self.assertIsNotNone(o["visita_id"])
                if caso == "dupla":
                    self.assertEqual(len({o["visita_id"] for o in acoes}), 2)
        self.assertEqual(tuple(map(sum, zip(*totais))), (10, 1, 7, 0, 10, 0, 7, 9, 2, 0, 0, 8, 2, 0))

    def test_movimento_com_dois_corpos_candidatos_e_regiao_pequena(self):
        from cenas_fluxo import FRENTE
        from cenas_gestos import cena, faixa
        from visao_doca.geometria import Transformacao
        from visao_doca.sinais_gesto import Regiao

        for quadro in ((640, 360), (80, 45)):
            with self.subTest(quadro=quadro):
                t = Transformacao.criar(quadro, [0, 0, 1, 1], None)
                local = Regiao(FRENTE["vao"], t)
                corpos = {"a": Corpo((304, 288), 120), "b": Corpo((324, 288), 120)}
                sinais = [local.medir(im.tobytes(), corpos) for im, _ in cena("base", faixa())]
                self.assertFalse(any(sinais))
                self.assertEqual(sinais[11:14], [None] * 3)

    def test_tempo_por_pts_e_corte_antes_da_lacuna(self):
        from cenas_gestos import faixa
        from ensaio_gestos import medir

        for hz in (10, 30):
            f = faixa(hz)
            dados, _ = medir("dois", f)
            self.assertEqual(len(dados["ocorrencias"]), 2)
            for acao, inicio in zip(dados["ocorrencias"], (1.1, 1.5)):
                self.assertAlmostEqual(float(acao["inicio_s"]), inicio, delta=1/hz)
                self.assertAlmostEqual(float(acao["fim_s"]), inicio + 0.3, delta=1/hz)
        f = faixa()
        f.pts[11:15] = [33333, 37101, 39002, 42001]
        dados, _ = medir("base", f)
        o, = dados["ocorrencias"]
        self.assertEqual((o["inicio_s"], o["fim_s"]), (Fraction(33333, 30000), Fraction(42001, 30000)))
        del f.pts[14:17]
        self.assertEqual(medir("base", f)[0]["ocorrencias"], [])
