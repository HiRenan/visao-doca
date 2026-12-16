from importlib.util import find_spec
from itertools import combinations, product
import unittest

from visao_doca import ErroProcessamento
from visao_doca.estados import decidir, juntas_distribuidas
from visao_doca.geometria import Transformacao
from visao_doca.intervalos import Leitura, resumir
from visao_doca.video import Faixa


FECHADA = Leitura("fechada", None, "Painel")
LIVRE = Leitura("aberta", False, "Piso")
VEICULO = Leitura("aberta", True, "Compartimento")
INCERTA = Leitura("aberta", None, "Sem contexto")
OCULTA = Leitura("inconclusiva", None, "Oclusão")


class TestTempo(unittest.TestCase):
    def conferir(self, faixa, leituras, esperados):
        resultado = resumir(faixa, leituras)
        trechos = resultado["intervalos"]
        self.assertEqual(
            [(t["inicio_pts"], t["fim_pts"], t["estado"]) for t in trechos], esperados,
        )
        totais = resultado["estado_pts"]
        self.assertEqual(sum(totais.values()), faixa.duracao)
        self.assertEqual(set(totais), {
            "fechada", "aberta_com_veiculo", "aberta_sem_veiculo", "inconclusivo",
        })
        self.assertEqual(trechos[0]["limite_inicio"], "arquivo")
        self.assertEqual(trechos[-1]["limite_fim"], "arquivo")
        return trechos

    def test_mesmos_instantes_a_dez_e_trinta_quadros_por_segundo(self):
        for fps in (10, 30):
            with self.subTest(fps=fps):
                faixa = Faixa(30000, 3000, list(range(0, 90000, 30000 // fps)), 90000)
                trechos = self.conferir(faixa, [FECHADA] * fps + [LIVRE] * fps + [VEICULO] * fps, [
                    (0, 30000, "fechada"), (30000, 60000, "aberta_sem_veiculo"),
                    (60000, 90000, "aberta_com_veiculo"),
                ])
                self.assertEqual(trechos[0]["confirmacao_porta_pts"], 15000)
                self.assertEqual(trechos[1]["limite_inicio"], "observado")
                self.assertEqual(trechos[2]["inicio_porta_pts"], 30000)
                self.assertEqual(trechos[2]["confirmacao_porta_pts"], 45000)
                self.assertEqual(trechos[2]["confirmacao_veiculo_pts"], 75000)

    def test_abertura_continua_apesar_de_duvida_e_troca_curta_de_veiculo(self):
        faixa = Faixa(1000, 0, list(range(0, 1500, 100)), 1500)
        trechos = self.conferir(faixa, [LIVRE] * 3 + [INCERTA] * 4 + [VEICULO] * 6 + [LIVRE] * 2, [
            (0, 300, "inconclusivo"), (300, 700, "inconclusivo"),
            (700, 1300, "aberta_com_veiculo"), (1300, 1500, "inconclusivo"),
        ])
        for t in trechos:
            self.assertEqual(t["porta"], "aberta")
            self.assertEqual(t["confirmacao_porta_pts"], 500)
        self.assertIsNone(trechos[0]["veiculo"])
        self.assertIsNone(trechos[-1]["confirmacao_veiculo_pts"])
        self.assertEqual(trechos[2]["confirmacao_veiculo_pts"], 1200)

    def test_lacuna_nao_empresta_tempo_e_ultimo_quadro_longo(self):
        faixa = Faixa(1000, 1200, [0, 250, 500, 620, 1300, 1500, 1700, 1800], 2200)
        trechos = self.conferir(faixa, [FECHADA] * 8, [
            (0, 620, "fechada"), (620, 1300, "inconclusivo"),
            (1300, 1800, "inconclusivo"), (1800, 2200, "inconclusivo"),
        ])
        self.assertEqual(trechos[0]["limite_fim"], "lacuna")
        self.assertEqual(trechos[2]["limite_inicio"], "lacuna")
        self.assertIsNone(trechos[2]["confirmacao_porta_pts"])
        self.assertIn("lacuna", trechos[-1]["motivo"].lower())

    def test_oclusao_e_corte_antes_de_confirmar(self):
        faixa = Faixa(1001, 77, [0, 200, 400, 500, 600, 800, 1000, 1100, 1101], 1150)
        trechos = self.conferir(faixa, [FECHADA] * 4 + [OCULTA] + [FECHADA] * 4, [
            (0, 600, "inconclusivo"), (600, 800, "inconclusivo"), (800, 1150, "inconclusivo"),
        ])
        self.assertTrue(all(t["porta"] == "inconclusiva" for t in trechos))
        self.conferir(Faixa(1000, 500, [0], 100), [VEICULO], [(0, 100, "inconclusivo")])

    def test_primeiro_pts_apos_limiar_fracionario_e_cadencia_baixa(self):
        faixa = Faixa(1001, 0, [0, 200, 400, 500, 501], 601)
        trechos = self.conferir(faixa, [LIVRE] * 5, [(0, 601, "aberta_sem_veiculo")])
        self.assertEqual(trechos[0]["confirmacao_veiculo_pts"], 501)
        with self.assertRaisesRegex(ErroProcessamento, "contagem"):
            resumir(faixa, [FECHADA] * 4)
        lenta = Faixa(2, 40, [0, 1, 2, 3], 4)
        self.conferir(lenta, [FECHADA] * 4, [(0, 4, "inconclusivo")])


CONTROLES = {
    "fechada": ("fechada", None),
    "livre": ("aberta", False),
    "veiculo": ("aberta", True),
    "duvida": ("aberta", None),
    "lateral coberta": ("aberta", None),
    "soleira coberta": ("aberta", None),
    "parcial": ("aberta", None),
    "corredor": ("aberta", None),
    **{tipo: ("inconclusiva", None) for tipo in (
        "lisa", "baixo contraste", "saturada", "sem base", "mascara", "centro",
        "passagem", "reflexo", "moldura", "conflito",
    )},
}


def analisar(imagem, vao):
    from visao_doca.sinais_doca import Grade

    t = Transformacao.criar(imagem.size, [0, 0, 1, 1], None)
    medidas = Grade(vao, t).medir(imagem.resize(t.tamanho).tobytes())
    return decidir(medidas), medidas


@unittest.skipUnless(find_spec("numpy") and find_spec("PIL"), "Requer NumPy e Pillow")
class TestSinais(unittest.TestCase):
    def test_marcas_proximas_nao_compartilham_contraste_ou_espessura(self):
        from cenas_docas import INCLINADO, RETO, marcas_proximas

        for vao, polaridade in product((RETO, INCLINADO), (-1, 1)):
            for tipo, marca, luz, par, afastadas in marcas_proximas(vao, polaridade):
                for caso, imagem in (("marca", marca), ("luz", luz), ("afastadas", afastadas), ("par", par)):
                    with self.subTest(vao=vao, polaridade=polaridade, tipo=tipo, caso=caso):
                        leitura, medidas = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], ("inconclusiva", None))
                        self.assertIn("sem fechamento", leitura.motivo)
                        painel = medidas["painel"]
                        self.assertEqual(painel["juntas_y"], [11, 23, 35, 48, 61, 74])
                        self.assertFalse(painel["bases_y"])
                        self.assertFalse(painel["base_continua"])

    def test_transicao_interna_em_dois_passos_separa_as_marcas(self):
        from cenas_docas import INCLINADO, RETO, transicao_interna

        casos = product((RETO, INCLINADO), (-1, 1), (False, True), (6, 7, 8, 14))
        for vao, sinal, refletida, passo in casos:
            with self.subTest(vao=vao, sinal=sinal, refletida=refletida, passo=passo):
                _, par = transicao_interna(vao, sinal, refletida, passo)
                leitura, medidas = analisar(par, vao)
                self.assertEqual(leitura[:2], ("inconclusiva", None))
                self.assertFalse(medidas["painel"]["bases_y"])

    def test_volta_do_patamar_nao_soma_a_marca_vizinha(self):
        from cenas_docas import INCLINADO, RETO, marcas_no_patamar

        for vao, sinal, refletida in product((RETO, INCLINADO), (-1, 1), (False, True)):
            for tipo, antes, depois in marcas_no_patamar(vao, sinal, refletida):
                with self.subTest(vao=vao, sinal=sinal, refletida=refletida, tipo=tipo):
                    for imagem in (antes, depois):
                        leitura, medidas = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], ("inconclusiva", None))
                        self.assertFalse(medidas["painel"]["bases_y"])

    def test_volta_do_patamar_nao_usa_a_saida_intermediaria_da_luz(self):
        from cenas_docas import RETO, luz_em_dois_saltos

        for saida, sem in product(((11, 11, 11), (11, 10, 9)), (None, "fixa", "central", "variavel")):
            for sinal, refletida in product((-1, 1), (False, True)):
                with self.subTest(saida=saida, sem=sem, sinal=sinal, refletida=refletida):
                    imagem = luz_em_dois_saltos(RETO, saida, sinal, refletida, sem)
                    leitura, medidas = analisar(imagem, RETO)
                    self.assertEqual(leitura[:2], ("inconclusiva", None))
                    self.assertFalse(medidas["painel"]["bases_y"])

    def test_volta_do_patamar_acompanha_a_luz_ate_a_ultima_amostra(self):
        from cenas_docas import RETO, luz_em_dois_saltos, pintar_faixa

        # O fundo só reaparece em 96. O que há depois da grade é irrelevante.
        imagem = luz_em_dois_saltos(RETO, (11,) * 5)
        leitura, medidas = analisar(imagem, RETO)
        self.assertEqual(leitura[:2], ("inconclusiva", None))
        pintar_faixa(imagem, RETO, 0, 97, 100, 100, 255)
        self.assertEqual(analisar(imagem, RETO), (leitura, medidas))

        # A queda de 111 até 97 passa por 107 sem se sustentar ali.
        pintar_faixa(imagem, RETO, 0, 96, 100, 97, 97)
        self.assertEqual(analisar(imagem, RETO)[0][:2], ("inconclusiva", None))

    def test_volta_do_patamar_separa_outra_marca_apos_a_saida_da_luz(self):
        from cenas_docas import RETO, base_com_junta_distante, pintar_faixa

        # Com brilho -12, o gradiente de 10 é exato nas duas polaridades.
        casos = (
            (14, 14, 0, "fechada"),
            (7, 14, 0, "fechada"),
            (7, 7, 0, "inconclusiva"),
            (4, 10, -12, "fechada"),
            (4, 9, -12, "inconclusiva"),
        )
        for sinal, refletida in product((-1, 1), (False, True)):
            _, base = base_com_junta_distante(RETO, polaridade=sinal, refletida=refletida)
            y = 74 if refletida else 94
            inicio = y + 1 if refletida else y
            for entrada, contraste, brilho, porta in casos:
                with self.subTest(sinal=sinal, refletida=refletida, entrada=entrada, contraste=contraste):
                    imagem = base.copy()
                    pintar_faixa(imagem, RETO, 0, y, 100, y + 2, 100 - sinal * contraste)
                    pintar_faixa(imagem, RETO, 0, inicio, 100, inicio + 1, 100 - sinal * entrada)
                    leitura, medidas = analisar(imagem.point(lambda v: v + brilho), RETO)
                    self.assertEqual(leitura[:2], (porta, None))
                    self.assertEqual(medidas["painel"]["bases_y"], [87] if porta == "fechada" else [])

        # Uma nova subida também separa o reflexo do retorno anterior.
        _, reflexo = base_com_junta_distante(RETO)
        pintar_faixa(reflexo, RETO, 0, 94, 100, 95, 115)
        pintar_faixa(reflexo, RETO, 0, 95, 100, 97, 93)
        self.assertEqual(analisar(reflexo, RETO)[0][:2], ("fechada", None))

    def test_volta_do_patamar_exige_retorno_da_segunda_junta_suavizada(self):
        from cenas_docas import RETO, base_com_junta_distante, pintar_faixa

        _, imagem = base_com_junta_distante(RETO)
        pintar_faixa(imagem, RETO, 0, 94, 100, 95, 93)
        pintar_faixa(imagem, RETO, 0, 95, 100, 96, 86)
        # Em 96 a queda pode continuar plana, subir só 7 ou chegar a
        # outra luz. Só o fundo em 100 comprova a volta na última célula.
        for tom in (86, 93, 114, 100):
            with self.subTest(tom=tom):
                pintar_faixa(imagem, RETO, 0, 96, 100, 97, tom)
                leitura, medidas = analisar(imagem, RETO)
                self.assertEqual(leitura[:2], ("fechada" if tom == 100 else "inconclusiva", None))
                ruido = imagem.copy()
                pintar_faixa(ruido, RETO, 0, 97, 100, 100, 255)
                self.assertEqual(analisar(ruido, RETO), (leitura, medidas))

    def test_volta_do_patamar_separa_retorno_suavizado_de_luz_distante(self):
        from cenas_docas import RETO, base_com_junta_distante, luz_em_dois_saltos, pintar_faixa

        # A entrada começa na ponta da busca. A queda e a volta de 14
        # níveis ocupam dois passos cada, todos visíveis na grade.
        _, junta = base_com_junta_distante(RETO, refletida=True)
        for y, tom in ((75, 93), (74, 86), (73, 93)):
            pintar_faixa(junta, RETO, 0, y, 100, y + 1, tom)
        self.assertEqual(analisar(junta, RETO)[0][:2], ("fechada", None))

        # A luz desce por 107, 100 e 96. Após uma ou duas células em
        # 100, um pico isolado em 111 não comprova a volta ao fundo.
        luz = luz_em_dois_saltos(RETO, (7, 7, 7), refletida=True)
        pintar_faixa(luz, RETO, 0, 79, 100, 80, 96)
        for y in (76, 77):
            with self.subTest(y=y):
                pico = luz.copy()
                pintar_faixa(pico, RETO, 0, y, 100, y + 1, 111)
                self.assertEqual(analisar(pico, RETO)[0][:2], ("inconclusiva", None))

    def test_volta_do_patamar_confere_o_pico_na_ponta_da_busca(self):
        from cenas_docas import RETO, luz_com_pico_na_ponta, pintar_faixa

        for sinal in (-1, 1):
            luz, pico = luz_com_pico_na_ponta(RETO, sinal)
            # A volta pode terminar em 72. Só a célula 71 confere o
            # apoio desse pico. Uma volta que começa em 71 chega tarde.
            casos = ((luz, ()), (luz, (73,)), (pico, ()), (pico, (70,)), (luz, (71, 70)))
            for imagem, linhas in casos:
                with self.subTest(sinal=sinal, pico=imagem is pico, linhas=linhas):
                    teste = imagem.copy()
                    for y in linhas:
                        pintar_faixa(teste, RETO, 0, y, 100, y + 1, 100 + sinal * 11)
                    leitura, medidas = analisar(teste, RETO)
                    self.assertEqual(leitura[:2], ("inconclusiva", None))
                    self.assertEqual(medidas["painel"]["apoio_base"], [0, 0, 0])

            pintar_faixa(pico, RETO, 0, 71, 100, 72, 100 + sinal * 11)
            self.assertEqual(analisar(pico, RETO)[0][:2], ("fechada", None))

    def test_volta_do_patamar_preserva_base_com_junta_distante_na_janela(self):
        from cenas_docas import RETO, base_com_junta_distante, pintar_faixa

        # A volta de 10 + 10 + 6 chega ao fundo antes da junta.
        for contraste, sinal, refletida in product((0, 14, 26), (-1, 1), (False, True)):
            with self.subTest(contraste=contraste, sinal=sinal, refletida=refletida):
                _, imagem = base_com_junta_distante(RETO, contraste, sinal, refletida)
                if refletida:
                    pintar_faixa(imagem, RETO, 0, 93, 100, 94, 100 + sinal)
                leitura, medidas = analisar(imagem, RETO)
                self.assertEqual(leitura[:2], ("fechada", None))
                self.assertEqual(medidas["painel"]["bases_y"], [87])
                self.assertEqual(medidas["painel"]["apoio_base"], [1, 1, 1])

    def test_volta_do_patamar_exige_fundo_antes_da_inversao(self):
        from cenas_docas import RETO, base_com_junta_distante, pintar_faixa

        # A volta chega ao fundo em 92. Duas células ainda não cobrem
        # um gradiente completo, mesmo com mais fundo depois da junta.
        for y, porta in ((94, "inconclusiva"), (95, "fechada")):
            with self.subTest(y=y):
                _, imagem = base_com_junta_distante(RETO, contraste=0, refletida=True)
                pintar_faixa(imagem, RETO, 0, y, 100, y + 2, 86)
                self.assertEqual(analisar(imagem, RETO)[0][:2], (porta, None))

    def test_volta_do_patamar_nao_confunde_luz_espessa_com_fundo(self):
        from cenas_docas import RETO, pintar_faixa, transicao_interna

        # A luz dura sete células. O fundo pode variar entre os dois lados.
        for sinal, fundo, luz in product((-1, 1), (0, -2), (14, 11)):
            with self.subTest(sinal=sinal, fundo=fundo, luz=luz):
                _, imagem = transicao_interna(RETO, sinal)
                tom = 100 + sinal * fundo
                pintar_faixa(imagem, RETO, 0, 76, 100, 85, tom)
                pintar_faixa(imagem, RETO, 0, 77, 100, 84, tom + sinal * luz)
                pintar_faixa(imagem, RETO, 0, 81, 100, 82, tom + sinal * (luz - 1))
                leitura, medidas = analisar(imagem, RETO)
                self.assertEqual(leitura[:2], ("inconclusiva", None))
                self.assertFalse(medidas["painel"]["bases_y"])

                # Na outra borda, a saída de 118 para 107 ainda não
                # alcançou o fundo 100. O contraste da faixa continua 18.
                pintar_faixa(imagem, RETO, 0, 89, 100, 91, 100 + sinal * 18)
                pintar_faixa(imagem, RETO, 0, 91, 100, 92, 100 + sinal * 7)
                self.assertEqual(analisar(imagem, RETO)[0][:2], ("inconclusiva", None))

    def test_volta_do_patamar_confere_o_fundo_do_lado_da_marca(self):
        from cenas_docas import RETO, pintar_faixa, transicao_interna

        # A saída do risco volta a 98. O fundo da outra borda vale 100.
        _, risco = transicao_interna(RETO)
        pintar_faixa(risco, RETO, 0, 82, 100, 85, 98)
        pintar_faixa(risco, RETO, 0, 83, 100, 84, 109)
        self.assertEqual(analisar(risco, RETO)[0][:2], ("inconclusiva", None))

        # A inversão de 7 + 7 termina na última amostra válida, em 96.
        _, suave = transicao_interna(RETO, refletida=True)
        pintar_faixa(suave, RETO, 0, 93, 100, 95, 114)
        pintar_faixa(suave, RETO, 0, 95, 100, 96, 107)
        self.assertEqual(analisar(suave, RETO)[0][:2], ("inconclusiva", None))

    def test_transicao_interna_preserva_base_suavizada_com_sombra(self):
        from cenas_docas import INCLINADO, RETO, base_suavizada, pintar_faixa

        for vao, sinal in product((RETO, INCLINADO), (-1, 1)):
            base, sombra = base_suavizada(vao, sinal)
            luz = base.copy()
            pintar_faixa(luz, vao, 0, 86, 100, 88, 100 + sinal * 14)
            deslocada = base.copy()
            pintar_faixa(deslocada, vao, 0, 87, 100, 89, 100 + sinal * 14)
            for caso, imagem in (("base", base), ("sombra", sombra), ("luz", luz), ("deslocada", deslocada)):
                with self.subTest(vao=vao, sinal=sinal, caso=caso):
                    leitura, medidas = analisar(imagem, vao)
                    self.assertEqual(leitura[:2], ("fechada", None))
                    self.assertTrue(medidas["painel"]["base_continua"])

    def test_marcas_na_borda_da_base_consideram_os_dois_extremos(self):
        from cenas_docas import INCLINADO, RETO, marcas_na_borda, pintar_faixa

        # A última dupla reflete a de 83–90 junto ao fim da grade útil.
        faixas = ((81, 87, 90), (82, 87, 90), (83, 87, 90), (84, 87, 90), (83, 90, 93), (89, 91, 96))
        for vao, sinal, faixa in product((RETO, INCLINADO), (-1, 1), faixas):
            with self.subTest(vao=vao, sinal=sinal, faixa=faixa):
                _, par = marcas_na_borda(vao, sinal, *faixa)
                leitura, medidas = analisar(par, vao)
                self.assertEqual(leitura[:2], ("inconclusiva", None))
                self.assertFalse(medidas["painel"]["bases_y"])
                # Distribua cada borda externa por dois passos de sete níveis.
                inicio, _, fim = faixa
                pintar_faixa(par, vao, 0, inicio, 100, inicio + 1, 100 + sinal * 7)
                pintar_faixa(par, vao, 0, fim - 1, 100, fim, 100 - sinal * 7)
                self.assertEqual(analisar(par, vao)[0][:2], ("inconclusiva", None))

    def test_marcas_na_borda_da_base_ignoram_junta_distante(self):
        from cenas_docas import RETO, par_com_faixa, pintar_faixa

        # A base suavizada volta ao fundo. A junta em 74 fica longe da entrada.
        _, imagem = par_com_faixa("sem base", RETO)
        for y, tom in enumerate((86, 74, 93), start=91):
            pintar_faixa(imagem, RETO, 0, y, 100, y + 1, tom)
        self.assertEqual(analisar(imagem, RETO)[0][:2], ("fechada", None))

    def test_marcas_proximas_preservam_uma_borda_suavizada(self):
        from cenas_docas import INCLINADO, RETO, par_com_faixa, pintar_faixa

        for vao, sinal, y in product((RETO, INCLINADO), (-1, 1), (91, 94)):
            with self.subTest(vao=vao, sinal=sinal, y=y):
                _, imagem = par_com_faixa("sem base", vao)
                # Uma transição de 26 níveis distribuída por dois passos.
                pintar_faixa(imagem, vao, 0, y, 100, y + 1, 100 + sinal * 14)
                pintar_faixa(imagem, vao, 0, y + 1, 100, 100, 100 + sinal * 26)
                leitura, medidas = analisar(imagem, vao)
                self.assertEqual(leitura[:2], ("fechada", None))
                self.assertTrue(medidas["painel"]["base_continua"])

    def test_apoio_da_base_exige_contraste_e_espessura_na_mesma_faixa(self):
        from cenas_docas import INCLINADO, RETO, apoios_parciais, par_com_faixa, pintar_faixa

        for vao in (RETO, INCLINADO):
            for tipo, marca, original, alterada in apoios_parciais(vao):
                with self.subTest(vao=vao, tipo=tipo, marca=marca):
                    for imagem in (original, alterada):
                        leitura, medidas = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], ("inconclusiva", None))
                        painel = medidas["painel"]
                        self.assertFalse(painel["bases_y"])
                        self.assertFalse(painel["base_continua"])
                        if tipo == "sem base":
                            self.assertEqual(painel["juntas_y"], [11, 23, 35, 48, 61, 74])

            for tom in (112, 118):
                _, imagem = par_com_faixa("sem base", vao)
                pintar_faixa(imagem, vao, 0, 85, 100, 87, tom)
                self.assertEqual(analisar(imagem, vao)[0][:2], ("inconclusiva", None))
                # A sombra fica a um nível do corte, mas há outra faixa distinta.
                pintar_faixa(imagem, vao, 0, 92, 100, 94, 77)
                self.assertEqual(analisar(imagem, vao)[0][:2], ("inconclusiva", None))
            _, fechada = par_com_faixa("fechada", vao)
            pintar_faixa(fechada, vao, 15, 85, 85, 87, 130)
            leitura, medidas = analisar(fechada, vao)
            self.assertEqual(leitura[:2], ("fechada", None))
            self.assertEqual(medidas["painel"]["bases_y"], [91])

    def test_apoio_da_base_insuficiente_nao_libera_abertura_em_conflito(self):
        from cenas_docas import INCLINADO, RETO, par_com_faixa, pintar_faixa

        for vao, tipo in product((RETO, INCLINADO), ("duvida", "conflito")):
            with self.subTest(vao=vao, tipo=tipo):
                _, imagem = par_com_faixa(tipo, vao)
                if tipo == "conflito":
                    pintar_faixa(imagem, vao, 30, 7, 70, 50, 100)
                for y in ((91,) if tipo == "conflito" else (10, 24, 37, 47)):
                    pintar_faixa(imagem, vao, 0, y, 100, y + 1, 74)
                    pintar_faixa(imagem, vao, 20, y, 80, y + 2, 74)
                leitura, medidas = analisar(imagem, vao)
                self.assertTrue(medidas["par_principal_valido"])
                self.assertEqual(leitura[:2], ("inconclusiva", None))
                self.assertIn("Conflito", leitura.motivo)

    def test_marca_no_painel_preserva_juntas_fortes_e_nao_cria_base(self):
        import numpy as np
        from cenas_docas import marcas_no_painel

        for tipo, vao, original, alterada in marcas_no_painel():
            with self.subTest(tipo=tipo, vao=vao):
                tons = np.asarray(original)[:, :, 0]
                marca = tons != np.asarray(alterada)[:, :, 0]
                self.assertTrue(marca.any())
                self.assertFalse(np.isin(tons[marca], [60, 74]).any())
                antes, sinais = analisar(original, vao)
                depois, medidas = analisar(alterada, vao)
                self.assertEqual(antes[:2], ("inconclusiva", None))
                self.assertEqual(depois, antes)
                painel = medidas["painel"]
                self.assertFalse(painel["base_continua"])
                for chave in ("juntas_y", "juntas_laterais_y", "bases_y"):
                    self.assertEqual(painel[chave], sinais["painel"][chave])
                if tipo == "conflito":
                    self.assertEqual(painel["juntas_y"], [11, 23, 35, 48])
                    self.assertEqual(painel["juntas_laterais_y"], [11, 23, 35, 48, 61, 74])
                    self.assertIn("Conflito", depois.motivo)

    def test_marca_no_painel_com_centro_oculto_preserva_laterais_e_base(self):
        from cenas_docas import INCLINADO, RETO, par_com_faixa, pintar_faixa

        for vao in (RETO, INCLINADO):
            with self.subTest(vao=vao):
                _, imagem = par_com_faixa("fechada", vao, contraste=40)
                pintar_faixa(imagem, vao, 0, 55, 100, 85, 100)
                pintar_faixa(imagem, vao, 0, 40, 100, 44, 72)
                pintar_faixa(imagem, vao, 32, 20, 68, 81, 176)
                leitura, medidas = analisar(imagem, vao)
                self.assertEqual(leitura[:2], ("inconclusiva", None))
                painel = medidas["painel"]
                self.assertEqual(painel["juntas_laterais_y"], [11, 23, 35, 48])
                self.assertEqual(painel["bases_y"], [91])

    def test_marca_no_painel_exige_espessura_e_contraste_na_propria_base(self):
        from cenas_docas import RETO, par_com_faixa, pintar_faixa

        for altura, tom, fechada in ((1, 60, False), (2, 86, False), (2, 74, True)):
            with self.subTest(altura=altura, tom=tom):
                _, imagem = par_com_faixa("sem base", contraste=26)
                pintar_faixa(imagem, RETO, 0, 90, 100, 90 + altura, tom)
                leitura, medidas = analisar(imagem, RETO)
                painel = medidas["painel"]
                self.assertEqual(painel["juntas_y"], [11, 23, 35, 48, 61, 74])
                self.assertEqual(painel["base_continua"], fechada)
                self.assertEqual(bool(painel["bases_y"]), fechada)
                self.assertEqual(leitura.porta, "fechada" if fechada else "inconclusiva")

    def test_faixa_clara_entre_juntas_preserva_painel_e_conflito(self):
        import numpy as np
        from cenas_docas import INCLINADO, RETO, par_com_faixa

        tipos = ("fechada", "sem base", "mascara", "conflito", "livre")
        casos = product(tipos, (RETO, INCLINADO), (26, 40, 60), (-12, 0, 12))
        for tipo, vao, contraste, brilho in casos:
            with self.subTest(tipo=tipo, vao=vao, contraste=contraste, brilho=brilho):
                normal, realce = par_com_faixa(tipo, vao, contraste, brilho)
                tons = np.asarray(normal)[:, :, 0]
                alterados = tons != np.asarray(realce)[:, :, 0]
                self.assertTrue(alterados.any())
                self.assertFalse((tons[alterados] == 100 - contraste + brilho).any())
                antes, original = analisar(normal, vao)
                depois, medidas = analisar(realce, vao)
                self.assertEqual(antes[:2], CONTROLES[tipo])
                self.assertEqual(depois, antes)
                if tipo == "fechada":
                    self.assertEqual(len(medidas["painel"]["juntas_y"]), 6)
                    self.assertTrue(medidas["painel"]["base_continua"])
                if tipo == "conflito":
                    self.assertIn("Conflito", depois.motivo)
                for chave in ("juntas_y", "juntas_laterais_y", "bases_y"):
                    self.assertEqual(medidas["painel"][chave], original["painel"][chave])

    def test_faixa_clara_so_muda_o_limiar_das_horizontais_do_painel(self):
        from cenas_docas import RETO, par_com_faixa

        for contraste in (10, 23, 24, 25):
            with self.subTest(contraste=contraste):
                _, imagem = par_com_faixa("fechada", contraste=contraste)
                leitura, medidas = analisar(imagem, RETO)
                self.assertEqual(leitura.porta, "fechada" if contraste >= 24 else "inconclusiva")
                self.assertAlmostEqual(medidas["contraste"], 239 - (100 - contraste), places=4)
                # Mesmo com juntas visíveis, o contorno e o piso mantêm o limiar do vão.
                self.assertEqual(medidas["contorno"]["travessas"][1], 0)
                self.assertEqual(medidas["densidade_bordas"][1], 0)

    def test_faixa_clara_mais_larga_preserva_conflito(self):
        from PIL import ImageDraw
        from cenas_docas import RETO, par_com_faixa, projetar

        imagem, _ = par_com_faixa("conflito")
        # A faixa entre duas juntas ocupa mais de 5% da grade.
        faixa = [(4, 39), (96, 39), (96, 45), (4, 45)]
        ImageDraw.Draw(imagem).polygon(projetar(RETO, imagem.size, faixa), fill=(231,) * 3)
        leitura, medidas = analisar(imagem, RETO)
        self.assertTrue(medidas["par_principal_valido"])
        self.assertEqual(leitura[:2], ("inconclusiva", None))
        self.assertIn("Conflito", leitura.motivo)

    def test_faixa_clara_em_painel_com_iluminacao_desigual(self):
        from PIL import ImageDraw
        from cenas_docas import RETO, par_com_faixa, projetar

        # Entre a última junta e a base, o tom sobe de 100 para 103.
        # O contraste com as juntas é de 23 no restante e de 26 nesse trecho.
        faixa = [(0, 79), (100, 79), (100, 86), (0, 86)]
        for imagem in par_com_faixa("fechada", contraste=23):
            ImageDraw.Draw(imagem).polygon(projetar(RETO, imagem.size, faixa), fill=(103,) * 3)
            self.assertEqual(analisar(imagem, RETO)[0].porta, "fechada")

    def test_faixa_clara_e_sombras_finas_nao_bastam_para_fechar_o_vao(self):
        from PIL import ImageDraw
        from cenas_docas import RETO, par_com_faixa, projetar

        _, imagem = par_com_faixa("lisa")
        for y in (10, 24, 37, 47, 91):
            faixa = [(0, y), (100, y), (100, y + 1), (0, y + 1)]
            ImageDraw.Draw(imagem).polygon(projetar(RETO, imagem.size, faixa), fill=(74,) * 3)
        leitura, medidas = analisar(imagem, RETO)
        self.assertEqual(leitura[:2], ("inconclusiva", None))
        self.assertFalse(medidas["painel"]["base_continua"])

    def test_perspectiva_deslocada_exige_apoio_em_cada_lateral(self):
        from cenas_docas import INCLINADO, RETO, cena

        for tipo, distancia in (("livre", 14), ("veiculo", 9), ("duvida", 14), ("soleira coberta", 9)):
            for vao, dx in product((RETO, INCLINADO), (-distancia, distancia)):
                with self.subTest(tipo=tipo, vao=vao, dx=dx):
                    imagem = cena(tipo, (640, 360), vao, deslocamento=dx)
                    leitura, m = analisar(imagem, vao)
                    self.assertEqual(leitura[:2], CONTROLES[tipo])
                    self.assertTrue(m["par_principal_valido"])
                    self.assertGreaterEqual(m["direita"]["x82"] - m["esquerda"]["x82"], 40)
                    for lado in ("esquerda", "direita"):
                        self.assertGreaterEqual(m[lado]["apoio"], 22 / 27)
                        if tipo == "livre":
                            self.assertGreaterEqual(m[lado]["apoio_base"], 0.75)

    def test_perspectiva_deslocada_nao_une_marcas_ou_objetos(self):
        from PIL import ImageDraw
        from cenas_docas import INCLINADO, RETO, cena, pintar_faixa, projetar

        for vao in (RETO, INCLINADO):
            def faixa(imagem, topo, base):
                pontos = [(topo, 51), (topo + 4, 51), (base + 4, 100), (base, 100)]
                ImageDraw.Draw(imagem).polygon(projetar(vao, imagem.size, pontos), fill=(201,) * 3)

            for tipo in ("fechada", "lisa", "sem base"):
                imagem = cena(tipo, (640, 360), vao)
                faixa(imagem, 46, 90)
                with self.subTest(vao=vao, tipo=tipo):
                    leitura, m = analisar(imagem, vao)
                    self.assertNotEqual(leitura.porta, "aberta")
                    self.assertFalse(m["par_principal_valido"])
                # Uma junta quase vertical, uma segunda faixa ou duas marcas
                # ligadas ao fundo por um traço transversal.
                for topo, ligar in ((12, False), (24, False), (24, True)):
                    duas = imagem.copy()
                    faixa(duas, topo, 10)
                    if ligar:
                        pintar_faixa(duas, vao, topo, 50, 50, 52, 201)
                    with self.subTest(vao=vao, tipo=tipo, topo=topo, ligar=ligar):
                        leitura, m = analisar(duas, vao)
                        self.assertNotEqual(leitura.porta, "aberta")
                        self.assertFalse(m["par_principal_valido"])

            for tipo in ("passagem", "conflito", "reflexo"):
                for dx in (-14, 14):
                    with self.subTest(vao=vao, tipo=tipo, dx=dx):
                        imagem = cena(tipo, (640, 360), vao, deslocamento=dx)
                        self.assertEqual(analisar(imagem, vao)[0][:2], ("inconclusiva", None))

    def test_perspectiva_deslocada_recusa_junta_quase_vertical(self):
        from PIL import ImageDraw
        from cenas_docas import INCLINADO, RETO, cena, pintar_faixa, projetar

        for vao in (RETO, INCLINADO):
            imagem = cena("lisa", (640, 360), vao)
            forma = [(20, 51), (46, 51), (90, 100), (10, 100)]
            ImageDraw.Draw(imagem).polygon(projetar(vao, imagem.size, forma), fill=(201,) * 3)
            pintar_faixa(imagem, vao, 0, 91, 100, 93, 60)
            self.assertEqual(analisar(imagem, vao)[0][:2], ("inconclusiva", None))

    def test_perspectiva_deslocada_recusa_ligacoes_externas(self):
        from PIL import ImageOps
        from cenas_docas import INCLINADO, RETO, ligacoes_externas

        for vao, faixa, inverter in (
            (RETO, (65, 67, 40), False), (INCLINADO, (73, 74, 40), False),
            (RETO, (53, 56, 40), True),
        ):
            for caso, controle, ligada in ligacoes_externas(vao, faixa):
                porta = "fechada" if caso == "painel" else "inconclusiva"
                for nome, imagem in (("controle", controle), ("ligada", ligada)):
                    with self.subTest(vao=vao, faixa=faixa, caso=caso, imagem=nome):
                        if inverter:
                            imagem = ImageOps.mirror(ImageOps.invert(imagem))
                        leitura, m = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], (porta, None))
                        self.assertFalse(m["par_principal_valido"])
                        self.assertLess(min(m[lado]["apoio"] for lado in ("esquerda", "direita")), 0.8)

    def test_perspectiva_deslocada_recusa_faixa_no_fundo(self):
        from cenas_docas import RETO, ligacoes_externas

        # A faixa pode se confundir com as marcas ou trocar de polaridade
        # ao passar do interior para o exterior de cada lateral.
        for faixa in ((37, 51, 200), (15, 51, 170), (15, 51, 242)):
            with self.subTest(faixa=faixa):
                _, _, ligada = next(ligacoes_externas(RETO, faixa))
                self.assertEqual(analisar(ligada, RETO)[0][:2], ("inconclusiva", None))

    def test_perspectiva_deslocada_recusa_faixa_curta_entre_as_pontas(self):
        from PIL import ImageOps
        from cenas_docas import INCLINADO, RETO, faixas_curtas

        for vao, altura, inverter in product((RETO, INCLINADO), (2, 4, 8), (False, True)):
            for caso, controle, inteira, partida in faixas_curtas(vao, altura):
                for nome, imagem in (("controle", controle), ("inteira", inteira), ("partida", partida)):
                    with self.subTest(vao=vao, altura=altura, caso=caso, imagem=nome, inverter=inverter):
                        if inverter:
                            imagem = ImageOps.invert(imagem)
                        leitura, m = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], ("inconclusiva", None))
                        self.assertFalse(m["par_principal_valido"])

    def test_perspectiva_deslocada_preserva_piso_com_realce_distante(self):
        from cenas_docas import RETO, cena, pintar_faixa

        for tipo, dx in (("livre", -14), ("veiculo", -9)):
            with self.subTest(tipo=tipo):
                imagem = cena(tipo, (640, 360), RETO, deslocamento=dx)
                pintar_faixa(imagem, RETO, 26, 24, 54, 31, 231)
                self.assertEqual(analisar(imagem, RETO)[0][:2], CONTROLES[tipo])

    def test_obliquas_preservam_pares_validos_e_apoios_das_retas(self):
        import numpy as np
        from visao_doca.sinais_doca import obliquas

        def linha(x, passo=5, n=27):
            mascara = np.zeros((100, 100), dtype=bool)
            for y in range(56, 56 + n):
                coluna = round(x + (82 - y) * passo / 20)
                if 3 <= coluna < 50:
                    mascara[y, coluna] = True
            return mascara

        def referencia(mascara, direita):
            retas = []
            for passo, x in product(range(5, 23), range(3, 50)):
                if 20 * x + 26 * passo >= 1000:
                    continue
                inclinacao = passo / 20
                apoio = exatos = base = 0
                for y in (*range(56, 83), *range(85, 97)):
                    coluna = round(x + (82 - y) * inclinacao)
                    if 3 <= coluna < 50:
                        perto = any(mascara[y, max(3, coluna - 2):min(50, coluna + 3)])
                        if y <= 82:
                            apoio += perto
                            exatos += int(mascara[y, coluna])
                        else:
                            base += perto
                reta = {
                    "x82": 99 - x if direita else x,
                    "inclinacao": inclinacao if direita else -inclinacao,
                    "apoio": apoio / 27, "apoio_base": base / 12,
                }
                retas.append(((apoio, exatos), reta))
            melhor = max(retas, key=lambda r: r[0])[1]
            return melhor, [r for (n, _), r in retas if n >= 22]

        vazia = linha(3, n=0)
        interna = linha(35)
        duas = interna | linha(16, passo=10, n=22)
        empate = interna | linha(20, passo=9)
        # As duas retas têm 26 apoios e 25 pontos exatos. O ponto em 49
        # não pode desempatar a favor da reta que arredonda para 50.
        limite = linha(14, n=26) | linha(43)
        limite[56, 49] = limite[81, 15] = limite[82, 45] = True
        limite[81, 14] = limite[82, 43] = False
        ruido = np.random.default_rng(821).random((100, 100)) < 0.07
        casos = [
            (vazia, vazia), (vazia, interna), (linha(14, n=21), interna),
            (linha(14, n=22), interna), (duas, interna), (duas, duas),
            (empate, interna), (interna, empate), (limite, linha(4, n=41)),
            (ruido, ruido), (duas | ruido, interna | ruido),
            (linha(33), linha(33)), (linha(33), linha(32)), (linha(32), linha(32)),
            (linha(30), linha(30)), (linha(30), linha(29)), (linha(29), linha(29)),
        ]
        for i, (esq, direita) in enumerate(casos):
            with self.subTest(caso=i):
                sinais = obliquas(esq, direita[:, ::-1])
                a, esquerdas = referencia(esq, False)
                b, direitas = referencia(direita, True)
                self.assertEqual((sinais["esquerda"], sinais["direita"]), (a, b))
                pares = [(e, d) for e, d in product(esquerdas, direitas) if d["x82"] - e["x82"] >= 40]
                principal = (a, b) in pares
                self.assertEqual(sinais["par_principal_valido"], principal)
                if pares and not principal:
                    par = sinais["par_alternativo"]
                    self.assertIn((par["esquerda"], par["direita"]), pares)
                    self.assertEqual(par["direita"]["x82"] - par["esquerda"]["x82"],
                                     max(d["x82"] - e["x82"] for e, d in pares))
                else:
                    self.assertNotIn("par_alternativo", sinais)

    def test_par_alternativo_so_sustenta_conflito(self):
        import numpy as np
        from cenas_docas import RETO, cena
        from visao_doca.sinais_doca import obliquas

        def medir(x):
            lado = np.zeros((100, 100), dtype=bool)
            for y in range(56, 83):
                lado[y, round(x + (82 - y) / 4)] = True
            return obliquas(lado, lado[:, ::-1])

        # Com a tolerância, a maior separação elegível passa de 39 para 41.
        sem_par, alternativa = medir(33), medir(32)
        self.assertNotIn("par_alternativo", sem_par)
        self.assertIn("par_alternativo", alternativa)
        _, fechada = analisar(cena("fechada"), RETO)
        self.assertEqual(decidir({**fechada, **sem_par}).porta, "fechada")
        self.assertIn("Conflito", decidir({**fechada, **alternativa}).motivo)
        laterais = {**fechada["painel"], "juntas_y": []}
        leitura = decidir({**fechada, **alternativa, "painel": laterais})
        self.assertIn("juntas laterais", leitura.motivo)
        sem_base = {**laterais, "bases_y": [], "base_continua": False}
        leitura = decidir({**fechada, **alternativa, "painel": sem_base})
        self.assertEqual(leitura[:2], ("inconclusiva", None))
        self.assertNotIn("Conflito", leitura.motivo)
        for tipo in ("livre", "duvida", "veiculo"):
            _, medidas = analisar(cena(tipo), RETO)
            leitura = decidir({**medidas, **alternativa})
            self.assertEqual(leitura[:2], ("inconclusiva", None))
            self.assertNotIn("Conflito", leitura.motivo)

    def test_contornos_ligados_fora_do_fundo_nao_sao_independentes(self):
        import numpy as np
        from visao_doca.sinais_doca import detalhes_fundo

        bordas = np.zeros((100, 94), dtype=bool)
        for x in (10, 40, 70):
            bordas[12:55, x:x + 2] = True
        separados = detalhes_fundo(bordas)
        self.assertEqual(separados["detalhe_fundo"], separados["detalhe_independente"])
        # Uma ponte acima do piso une as três partes, inclusive pelas diagonais.
        bordas[55, 12:70] = True
        unidos = detalhes_fundo(bordas)
        self.assertEqual(unidos["detalhe_fundo"], separados["detalhe_fundo"])
        self.assertEqual(unidos["detalhe_independente"], [0, 0, 0])

    def test_contornos_internos_so_contam_quando_expostos_ao_exterior(self):
        import numpy as np
        from visao_doca.sinais_doca import detalhes_fundo

        bordas = np.zeros((100, 94), dtype=bool)
        for x in (10, 40, 70):
            bordas[12:47, x:x + 2] = True
        expostos = detalhes_fundo(bordas)["detalhe_independente"]
        self.assertGreater(min(expostos), 0.04)
        # A moldura empata entre as laterais e fecha por uma diagonal no alto.
        bordas[[5, 61], 1:93] = True
        bordas[5:62, [1, 92]] = True
        bordas[5, 1] = False
        internos = detalhes_fundo(bordas)
        self.assertEqual(internos["detalhe_independente"], [0, 0, 0])
        bordas[5, 2] = False
        abertos = detalhes_fundo(bordas)
        self.assertEqual(abertos["detalhe_fundo"], internos["detalhe_fundo"])
        self.assertEqual(abertos["detalhe_independente"], expostos)
        # Se a moldura termina na base do recorte, a abertura inferior
        # sozinha ainda pode pertencer ao interior de uma obstrução.
        bordas[61] = False
        bordas[61:97, [1, 92]] = True
        dois_lados = detalhes_fundo(bordas)
        self.assertEqual(dois_lados["detalhe_independente"], dois_lados["detalhe_fundo"])
        bordas[5, 2] = True
        self.assertEqual(detalhes_fundo(bordas)["detalhe_independente"], [0, 0, 0])

    def test_placa_com_furos_ou_marcas_preserva_duvida_sobre_veiculo(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        vao = [[0, 0], [1, 0], [1, 1], [0, 1]]
        placa = cena("duvida", (400, 640), vao)
        ImageDraw.Draw(placa).rectangle((40, 38, 360, 294), fill=(65,) * 3)
        leitura, lisa = analisar(placa, vao)
        self.assertEqual(leitura[:2], ("aberta", None))
        faixa = Faixa(1000, 0, list(range(0, 700, 100)), 700)
        for forma in ("elipse", "retângulo"):
            for tom in (130, 200):
                with self.subTest(forma=forma, tom=tom):
                    imagem = placa.copy()
                    desenho = ImageDraw.Draw(imagem)
                    marcar = desenho.ellipse if forma == "elipse" else desenho.rectangle
                    for x in (80, 200, 320):
                        marcar((x - 24, 90, x + 24, 243), fill=(tom,) * 3)
                    leitura, medidas = analisar(imagem, vao)
                    self.assertNotEqual(medidas["detalhe_fundo"], lisa["detalhe_fundo"])
                    self.assertEqual(leitura[:2], ("aberta", None))
                    self.assertEqual(medidas["detalhe_independente"], lisa["detalhe_independente"])
                    resumo = resumir(faixa, [leitura] * 7)
                    self.assertEqual(resumo["estado_pts"]["inconclusivo"], 700)
                    self.assertIsNone(resumo["intervalos"][0]["confirmacao_veiculo_pts"])

    def test_ligacao_na_margem_descartada_nao_altera_as_medidas(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        vao = [[0, 0], [1, 0], [1, 1], [0, 1]]
        imagem = cena("duvida", (400, 640), vao)
        desenho = ImageDraw.Draw(imagem)
        for x in (56, 180, 304):
            desenho.rectangle((x, 0, x + 40, 256), fill=(65,) * 3)
        _, separadas = analisar(imagem, vao)
        desenho.rectangle((56, 0, 344, 11), fill=(65,) * 3)
        self.assertEqual(analisar(imagem, vao)[1], separadas)
        # A ligação só fica visível quando alcança a área interna do vão.
        desenho.rectangle((56, 0, 344, 37), fill=(65,) * 3)
        leitura, unidas = analisar(imagem, vao)
        self.assertEqual(unidas["detalhe_fundo"], separadas["detalhe_fundo"])
        self.assertEqual(leitura[:2], ("aberta", None))

    def test_juntas_e_base_precisam_de_sinais_distintos(self):
        from PIL import Image, ImageDraw
        from cenas_docas import INCLINADO, RETO

        def painel(vao, juntas, base):
            imagem = Image.new("RGB", (400, 300), (145,) * 3)
            a, b, c, d = vao

            def ponto(p, q, y):
                return tuple(round(dim * (v + (w - v) * y / 100))
                             for dim, v, w in zip(imagem.size, p, q))

            def faixa(inicio, fim, tom):
                vertices = [ponto(a, d, inicio), ponto(b, c, inicio),
                            ponto(b, c, fim), ponto(a, d, fim)]
                ImageDraw.Draw(imagem).polygon(vertices, fill=(tom,) * 3)

            for y in juntas:
                faixa(y, y + 2, 58)
            if base is not None:
                faixa(base, 100, 88)
            return analisar(imagem, vao)

        for vao in (RETO, INCLINADO):
            for base in (None, 83, 84, 85, 86, 91):
                with self.subTest(vao=vao, base=base):
                    leitura, medidas = painel(vao, (16, 34), base)
                    self.assertEqual(leitura.porta, "inconclusiva")
                    sinais = medidas["painel"]
                    self.assertLessEqual(len(sinais["juntas_y"]) + sinais["base_continua"], 3)
            for base in (None, 90, 91, 92):
                with self.subTest(vao=vao, base_independente=base):
                    leitura, _ = painel(vao, (16, 34, 61, 82), base)
                    self.assertEqual(leitura.porta, "fechada" if base else "inconclusiva")

    def test_juntas_proximas_preservam_qualquer_distribuicao_possivel(self):
        import numpy as np
        from visao_doca.sinais_doca import painel

        for centros in (
            (), (11, 27), (11, 27, 48), (11, 27, 41, 48), (11, 27, 42, 48),
            (21, 36, 53, 59), (11, 18, 25, 32, 38, 41, 44, 48),
            (7, 25, 49), (8, 14, 45), (8, 15, 44), (8, 15, 45),
            (10, 38, 45), (10, 39, 45), (11, 38, 45),
            (44, 51, 83), (45, 52, 83), (30, 49, 84),
        ):
            with self.subTest(centros=centros):
                existe = any(
                    8 <= a < 45 <= c <= 83 and b - a >= 7 and c - b >= 7 and c - a >= 35
                    for a, b, c in combinations(centros, 3)
                )
                mascara = np.zeros((100, 100), dtype=bool)
                mascara[91, 3:97] = True
                for i, y in enumerate(centros):
                    mascara[y, 3:97] = True
                    mascara[y, 20:20 + i] = False  # Apoio central distinto por linha.
                sinais = painel(mascara)
                self.assertEqual(sinais["bases_y"], [91])
                for chave in ("juntas_y", "juntas_laterais_y"):
                    juntas = sinais[chave]
                    self.assertTrue(all(y in centros and 8 <= y <= 83 for y in juntas))
                    self.assertTrue(all(b - a >= 7 for a, b in zip(juntas, juntas[1:])))
                    self.assertEqual(juntas_distribuidas(juntas), existe)
                self.assertEqual(sinais["apoio_juntas_laterais"], [
                    [1, mascara[y, 20:80].mean(), 1] for y in sinais["juntas_laterais_y"]
                ])

    def test_placa_sobre_painel_preserva_conflito_em_outra_projecao(self):
        import numpy as np
        from PIL import ImageDraw
        from cenas_docas import INCLINADO, cena

        inteiro = [[0, 0], [1, 0], [1, 1], [0, 1]]
        vertices = [(41, 9), (59, 9), (59, 51), (80, 86), (20, 86), (41, 51)]
        for vao, tamanho in ((inteiro, (400, 640)), (INCLINADO, (840, 490))):
            a, b, c, d = np.array(vao)

            def ponto(x, y):
                u, v = x / 100, y / 100
                posicao = (1 - v) * ((1 - u) * a + u * b) + v * ((1 - u) * d + u * c)
                return tuple(np.rint(posicao * tamanho).astype(int))

            for tom in (93, 179):
                with self.subTest(tamanho=tamanho, tom=tom):
                    for passo in range(-3, 4):
                        imagem = cena("fechada", tamanho, vao)
                        placa = [ponto(x + passo / 2, y) for x, y in vertices]
                        ImageDraw.Draw(imagem).polygon(placa, fill=(tom,) * 3)
                        leitura, medidas = analisar(imagem, vao)
                        self.assertEqual(leitura[:2], ("inconclusiva", None))
                        self.assertIn("Conflito", leitura.motivo)
                        sinais = medidas["painel"]
                        self.assertLess(len(sinais["juntas_y"]), 3)
                        self.assertGreaterEqual(len(sinais["juntas_laterais_y"]), 3)
                        self.assertTrue(sinais["base_continua"])

    def test_conflito_lateral_exige_alinhamento_distribuicao_e_base_propria(self):
        import numpy as np
        from cenas_docas import RETO, cena
        from visao_doca.sinais_doca import alargar, painel

        # Isole as horizontais, mantendo as medições reais de cada abertura.
        juntas = [13, 32, 63]

        def linhas(esquerda, direita, base=True):
            mascara = np.zeros((100, 100), dtype=bool)
            mascara[esquerda, 3:20] = True
            mascara[direita, 80:97] = True
            if base:
                mascara[91, 3:97] = True
            return mascara

        # A mesma faixa atravessa o limite. Só o extremo inferior tem apoio central.
        sobreposta = linhas([13, 32], [13, 32], base=False)
        sobreposta[81:87, 3:20] = sobreposta[81:87, 80:97] = True
        sobreposta[86, 20:80] = True
        controles = [
            linhas([], []), linhas([32], [32]), linhas(juntas, [18, 37, 68]),
            linhas(juntas, juntas, base=False), linhas([9, 21, 40], [9, 21, 40]),
            linhas([32, 45, 60], [32, 45, 60]), sobreposta,
        ]
        sinais = painel(alargar(linhas(juntas, juntas)))
        self.assertEqual(sinais["juntas_y"], [])
        self.assertEqual(sinais["juntas_laterais_y"], juntas)
        self.assertEqual(sinais["apoio_juntas_laterais"], [[1, 0, 1]] * 3)
        self.assertEqual(sinais["bases_y"], [91])
        deslocadas = painel(alargar(linhas(juntas, [15, 34, 65])))
        self.assertEqual(deslocadas["juntas_laterais_y"], [14, 33, 64])
        for tipo in ("duvida", "livre", "veiculo"):
            original, medidas = analisar(cena(tipo), RETO)
            self.assertEqual(original[:2], CONTROLES[tipo])
            for i, controle in enumerate(controles):
                with self.subTest(tipo=tipo, controle=i):
                    self.assertEqual(decidir({**medidas, "painel": painel(alargar(controle))}), original)
            conflito = decidir({**medidas, "painel": sinais})
            self.assertEqual(conflito[:2], ("inconclusiva", None))
            self.assertIn("Conflito", conflito.motivo)
        _, sem_profundidade = analisar(cena("fechada"), RETO)
        leitura = decidir({**sem_profundidade, "painel": sinais})
        self.assertEqual(leitura[:2], ("inconclusiva", None))

    def test_base_e_pontas_de_faixas_desalinhadas_nao_bloqueiam_abertura(self):
        from PIL import ImageDraw
        from cenas_docas import cena

        vao = [[0, 0], [1, 0], [1, 1], [0, 1]]
        for tipo in ("duvida", "livre", "veiculo"):
            with self.subTest(tipo=tipo):
                imagem = cena(tipo, (496, 352), vao, brilho=17)
                desenho = ImageDraw.Draw(imagem)
                desenho.rectangle((0, 334, 495, 351), fill=(81,) * 3)
                leitura, medidas = analisar(imagem, vao)
                self.assertTrue(medidas["painel"]["base_continua"])
                self.assertEqual(leitura[:2], CONTROLES[tipo])
                # A tolerância faz as pontas coincidirem, mas os centros
                # permanecem separados por cinco células.
                for y in (13, 32, 55, 73):
                    for x, inicio in ((0, y), (397, y + 5)):
                        desenho.rectangle((x, round(inicio * 3.52), x + 99, round((inicio + 2) * 3.52)),
                                          fill=(51,) * 3)
                leitura, medidas = analisar(imagem, vao)
                self.assertEqual(leitura.porta, "aberta")
                self.assertFalse(medidas["painel"]["juntas_laterais_y"])

    def test_objeto_isolado_sobre_fundo_liso_nao_comprova_patio_livre(self):
        from PIL import ImageDraw
        from cenas_docas import RETO, cena

        faixa = Faixa(1000, 0, list(range(0, 700, 100)), 700)
        for forma in ("oval", "caixa", "silhueta com braços afastados", "silhueta deslocada"):
            with self.subTest(forma=forma):
                imagem = cena("duvida")
                desenho = ImageDraw.Draw(imagem)
                cor = (64,) * 3
                if forma == "oval":
                    desenho.ellipse((84, 65, 312, 137), fill=cor)
                elif forma == "caixa":
                    desenho.rectangle((84, 65, 312, 137), fill=cor)
                else:
                    x, largura = (20, 30) if forma == "silhueta deslocada" else (0, 20)
                    desenho.ellipse((171 + x, 40, 219 + x, 83), fill=cor)
                    desenho.rectangle((156 + x, 81, 235 + x, 154), fill=cor)
                    desenho.line([(91 + x, 145), (122 + x, 96), (164 + x, 87)], fill=cor, width=largura)
                    desenho.line([(302 + x, 145), (270 + x, 96), (228 + x, 87)], fill=cor, width=largura)
                leitura, _ = analisar(imagem, RETO)
                resumo = resumir(faixa, [leitura] * 7)
                self.assertEqual(leitura[:2], ("aberta", None))
                self.assertEqual(resumo["estado_pts"]["inconclusivo"], 700)
                self.assertEqual(resumo["intervalos"][0]["confirmacao_porta_pts"], 500)

    def test_estados_e_contraexemplos(self):
        from cenas_docas import INCLINADO, RETO, cena

        for tipo, esperado in CONTROLES.items():
            for vao, tamanho, brilho in ((RETO, (400, 300), 0), (INCLINADO, (840, 490), 23)):
                with self.subTest(tipo=tipo, tamanho=tamanho):
                    leitura, _ = analisar(cena(tipo, tamanho, vao, brilho), vao)
                    self.assertEqual((leitura.porta, leitura.veiculo), esperado, leitura.motivo)

    def test_fora_do_vao_e_detalhe_insuficiente(self):
        from cenas_docas import INCLINADO, RETO, cena

        for tipo in ("fechada", "veiculo", "livre"):
            original = analisar(cena(tipo, vao=INCLINADO), INCLINADO)
            self.assertEqual(analisar(cena(tipo, vao=INCLINADO, fundo=235), INCLINADO), original)
            leitura, _ = analisar(cena(tipo, (48, 48)), RETO)
            self.assertEqual(leitura.porta, "inconclusiva")

    def test_brilho_sem_saturar_e_conflito_de_veiculo(self):
        from cenas_docas import RETO, cena

        for tipo in ("fechada", "veiculo", "livre", "duvida"):
            for brilho in (-25, 0, 25):
                with self.subTest(tipo=tipo, brilho=brilho):
                    leitura, _ = analisar(cena(tipo, brilho=brilho), RETO)
                    self.assertEqual(leitura[:2], CONTROLES[tipo])

        # Isole o efeito de dois sinais de veículo incompatíveis na decisão.
        _, medidas = analisar(cena("veiculo"), RETO)
        for lado in ("esquerda", "direita"):
            medidas[lado]["apoio_base"] = 1
        leitura = decidir(medidas)
        self.assertEqual(leitura[:2], ("aberta", None))
        self.assertIn("Conflito", leitura.motivo)

    def test_area_util_arredondada_nao_estoura_a_grade(self):
        from visao_doca.sinais_doca import Grade

        t = Transformacao.criar((64, 64), [0, 0, 0.99, 0.99], None)
        grade = Grade([[0, 0], [0.99, 0], [0.99, 0.99], [0, 0.99]], t)
        self.assertEqual(decidir(grade.medir(bytes(640 * 640 * 3))).porta, "inconclusiva")

    def test_ruido_sem_estrutura_nao_da_profundidade_ou_painel(self):
        import numpy as np
        from cenas_docas import RETO
        from visao_doca.sinais_doca import Grade

        grade = Grade(RETO, Transformacao.criar((640, 480), [0, 0, 1, 1], None))
        gerador = np.random.default_rng(821)
        for forma in ((480, 640), (1, 640), (480, 1)):
            with self.subTest(forma=forma):
                ruido = gerador.integers(88, 208, forma, dtype=np.uint8)
                rgb = np.broadcast_to(ruido[:, :, None], (480, 640, 3))
                for inicio in (0, 250):
                    quadro = rgb.copy()
                    quadro[:inicio] = 130
                    medidas = grade.medir(quadro.tobytes())
                    self.assertEqual(decidir(medidas).porta, "inconclusiva")
