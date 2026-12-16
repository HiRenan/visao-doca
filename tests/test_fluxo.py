from fractions import Fraction
from importlib.util import find_spec
import unittest

from visao_doca import avisos, operacao
from visao_doca.geometria import Transformacao
from visao_doca.intervalos import Leitura, resumir
from visao_doca.video import Faixa


def ensaio(imagens, doca, *, faixa=None, estados=None):
    from visao_doca import fluxo

    if faixa is None:
        faixa = Faixa(1000, 1200, list(range(0, len(imagens) * 100, 100)), len(imagens) * 100,
                      imagens[0].size)
    if estados is None:
        aberta = Leitura("aberta", False, "Abertura e piso livres.")
        estados = resumir(faixa, [aberta] * len(imagens))["intervalos"]
    t = Transformacao.criar(faixa.quadro, [0, 0, 1, 1], None)
    quadros = ((pts, im.resize(t.tamanho).tobytes()) for pts, im in zip(faixa.pts, imagens))
    fluxos = fluxo.estimar(faixa, t, doca, quadros, estados)
    return operacao.linha_do_tempo(faixa, estados, fluxos)


def intervalos(linha, valor):
    return [(t["inicio_pts"], t["fim_pts"]) for t in linha if t["fluxo"] == valor]


@unittest.skipUnless(find_spec("numpy") and find_spec("PIL"), "Requer NumPy e Pillow")
class TestFluxo(unittest.TestCase):
    def setUp(self):
        from cenas_fluxo import FRENTE, fundo

        self.doca = FRENTE
        self.base = fundo()

    def test_duas_passagens_com_pausa_curta_em_ambos_os_sentidos(self):
        from cenas_fluxo import travessia

        espera = [self.base] * 3
        imagens = espera + travessia(self.base) + espera + travessia(self.base, True) + espera
        linha = ensaio(imagens, self.doca)
        self.assertEqual(intervalos(linha, "transferencia"), [(300, 1400), (1700, 2800)])
        self.assertEqual(intervalos(linha, "sem_transferencia"),
                         [(0, 300), (1400, 1700), (2800, 3100)])
        self.assertIn("sentido", linha[1]["sinais"][-1])
        self.assertNotEqual(linha[1]["sinais"][-1], linha[3]["sinais"][-1])
        medidas = avisos.medir("A", 3.1, linha, escala_pts=1000)
        self.assertEqual(avisos.decidir(medidas, espera_doca_s=0.31), [])

    def test_projecao_inclinada_e_direcao_incompativel(self):
        from cenas_fluxo import INCLINADA, bloco, fundo

        base = fundo(INCLINADA, tamanho=(800, 480))
        # A base passa por (400, 326). A caixa avança para a direita.
        passagem = [bloco(base, 400 + 5 * i, 326 + 8 * i, 90, 28, 214) for i in range(-5, 6)]
        imagens = [base] * 4 + passagem + [base] * 4
        linha = ensaio(imagens, INCLINADA)
        self.assertEqual(intervalos(linha, "transferencia"), [(400, 1500)])
        outra = dict(INCLINADA, direcao_carga=[[0.64, 0.48], [0.37, 0.89]])
        linha = ensaio(imagens, outra)
        self.assertEqual(intervalos(linha, "ambiguo"), [(400, 1500)])

    def test_linha_isolada_nas_mesmas_colunas_nao_divide_o_volume(self):
        from cenas_fluxo import bloco, travessia

        carga = travessia(self.base, inversa=True)
        # Uma faixa horizontal de uma célula coincide com a largura da carga,
        # mas fica separada dela por várias linhas sem mudança.
        carga[8] = bloco(carga[8], 320, 253, 66, 0, 74)
        linha = ensaio([self.base] * 3 + carga + [self.base] * 3, self.doca)
        self.assertEqual(intervalos(linha, "transferencia"), [(300, 1400)])

    def test_circulacao_paralela_movimento_externo_e_gesto_pequeno(self):
        from cenas_fluxo import bloco, paralelo

        externo = [bloco(self.base, x, 318) for x in range(200, 450, 20)]
        gesto = [bloco(self.base, 290, y, 10, 6) for y in range(222, 247, 4)]
        for serie in (paralelo(self.base), externo, gesto):
            with self.subTest(quadros=len(serie)):
                linha = ensaio([self.base] * 3 + serie + [self.base] * 3, self.doca)
                self.assertEqual({t["fluxo"] for t in linha}, {"sem_transferencia"})

    def medir_com_visita(self, trecho):
        from test_avisos import movimento, visita

        # A mesma visita de 31 s a 5 Hz, independente dos movimentos no vão.
        faixa = Faixa(1000, 0, list(range(0, 31000, 200)), 31000, self.base.size)
        margem = [self.base] * ((len(faixa.pts) - len(trecho)) // 2)
        linha = ensaio(margem + trecho + margem, self.doca, faixa=faixa)
        pessoa = visita(0, 31, limite_inicio="arquivo", limite_fim="arquivo",
                        movimento=[movimento(0, 30.8), movimento(30.8, 31, "inconclusivo")])
        medidas = avisos.medir("A", 31, linha, [pessoa], escala_pts=faixa.escala)
        self.assertEqual(medidas.resumo["ocupacao_s"], 31)
        return linha, medidas

    def conferir_espera_continua(self, trecho):
        linha, medidas = self.medir_com_visita(trecho)
        self.assertEqual({t["fluxo"] for t in linha}, {"sem_transferencia"})
        self.assertEqual(medidas.resumo["espera_s"], 31)
        self.assertCountEqual([
            (a["tipo"], a["inicio_s"], a["confirmacao_s"], a["fim_s"])
            for a in avisos.decidir(medidas)
        ], [("permanencia", 0, 20, Fraction("30.8")), ("espera_doca", 0, 30, 31)])

    def test_paralelos_com_entrada_e_saida_defasadas_preservam_a_espera(self):
        from cenas_fluxo import bloco

        entrada, pausa = [], []
        for i, j in enumerate([0, 1, 2, 3, 4, 4, 4, 5, 6, 7, 8]):
            x = 240 + 8 * i
            um = bloco(self.base, x, 282, 20, 28, 103)
            entrada.append(bloco(um, x + 140, 282, 20, 28, 103) if i else um)
            # O da esquerda entra depois. Só o da direita faz uma pausa.
            outro = bloco(self.base, 380 + 8 * j, 282, 20, 28, 103)
            pausa.append(bloco(outro, x, 282, 20, 28, 103) if i >= 3 else outro)
        for nome, trecho in (("entrada", entrada), ("saída", entrada[::-1]), ("pausa", pausa)):
            with self.subTest(cena=nome):
                self.conferir_espera_continua(trecho)

    def conferir_duvida(self, trecho, inicio=14400, fim=16600):
        linha, medidas = self.medir_com_visita(trecho)
        self.assertEqual(intervalos(linha, "ambiguo"), [(inicio, fim)])
        self.assertEqual(medidas.resumo["operacao_s"], 0)
        self.assertEqual(medidas.resumo["espera_s"], 31 - Fraction(fim - inicio, 1000))
        pessoa, = medidas.permanencias.values()
        for contagem, limite in ((medidas.esperas, 31000), (pessoa, 30800)):
            self.assertEqual([(t.inicio_s * 1000, t.fim_s * 1000) for t in contagem],
                             [(0, inicio), (fim, limite)])
        self.assertEqual(avisos.decidir(medidas), [])

    def test_continuidade_separa_circulacao_da_caixa_na_soleira(self):
        from cenas_fluxo import bloco

        caixa = [bloco(self.base, 380, y, 40, 18) for y in (248, 250, 252, 254, 256)]
        isolada = [self.base] * 7 + caixa + [self.base]

        def circular(imagens, atraso):
            trecho = imagens.copy()
            for i in range(6):
                j = i + atraso
                trecho[j] = bloco(trecho[j], 200 + 8 * i, 247, 26, 4, 103)
            return trecho

        self.conferir_duvida(isolada, 15600, 16600)
        self.conferir_espera_continua(circular([self.base] * len(isolada), 1))
        # Mesma caixa nos mesmos PTS. Varie só o início da circulação.
        for atraso, inicio in ((0, 15600), (1, 15600), (2, 14600)):
            trecho = circular(isolada, atraso)
            with self.subTest(atraso=atraso):
                self.conferir_duvida(trecho, inicio, 16600)
                self.conferir_duvida(trecho[::-1], 14400, 31000 - inicio)

    def test_continuidade_nao_libera_troca_de_lado_entre_imagens(self):
        from cenas_fluxo import bloco

        # A região da direita muda de lado sem contato amostrado. A menor
        # também cabe no limite de um movimento pontual.
        for largura, entrada in ((24, None), (24, 0), (24, 1), (16, None)):
            trecho = []
            for i in range(11):
                x = 240 + 8 * i
                imagem = self.base
                if entrada is not None and i >= entrada:
                    imagem = bloco(imagem, x, 282, 20, 28)
                trecho.append(bloco(imagem, x + 140, 247 if i < 5 else 256, largura, 4))
            with self.subTest(largura=largura, entrada=entrada):
                self.conferir_duvida(trecho)
                self.conferir_duvida(trecho[::-1])

    def test_continuidade_com_contato_e_pontas_proximas_em_lados_opostos(self):
        from cenas_fluxo import bloco

        for largura in (16, 26):
            with self.subTest(largura=largura):
                trecho = [bloco(self.base, 380 + 12 * i, y, largura, 4)
                          for i, y in enumerate((247, 250, 252, 254, 256))]
                self.conferir_duvida(trecho, 15000, 16000)

    def test_continuidade_da_faixa_que_muda_de_lado_nas_mesmas_colunas(self):
        from cenas_fluxo import bloco

        # Nas duas cenas só varia a altura da trajetória próxima à soleira.
        for y, dx, largura, outra in ((222, 0, 24, 24), (282, 0, 24, 24),
                                      (222, 0, 16, 48), (222, 60, 24, 24)):
            livre, troca = [], []
            for i in range(11):
                x = 270 + 8 * i
                imagem = bloco(self.base, x + dx, y, outra, 8)
                livre.append(bloco(imagem, x, 247, largura, 4))
                troca.append(bloco(imagem, x, 247 if i < 5 else 256, largura, 4))
            with self.subTest(y=y, dx=dx, largura=largura):
                self.conferir_espera_continua(livre)
                self.conferir_duvida(troca)
                self.conferir_duvida(troca[::-1])

    def test_continuidade_com_faixas_dos_dois_lados_antes_e_depois_da_troca(self):
        from cenas_fluxo import bloco

        troca, ruido = [], []
        for i in range(11):
            x = 270 + 8 * i
            imagem = bloco(bloco(self.base, x, 222, 24, 8), x, 282, 24, 8)
            # Entre as duas faixas, só a terceira com apoio em 2 × 2 conta.
            troca.append(bloco(imagem, x, 247 if i < 5 else 256, 24, 4))
            ruido.append(bloco(imagem, x, 248 if i < 5 else 255, 24, 0))
        self.conferir_duvida(troca)
        self.conferir_espera_continua(ruido)

    def test_continuidade_de_uma_regiao_nao_une_as_outras(self):
        from cenas_fluxo import bloco

        # Um paralelo contínuo à esquerda e dois percursos curtos à direita.
        trecho = []
        for i in range(11):
            esquerda = bloco(self.base, 200 + 8 * i, 282, 20, 28)
            x = (350 if i < 5 else 440) + 4 * i
            trecho.append(bloco(esquerda, x, 247, 26, 4))
        self.conferir_duvida(trecho)
        self.conferir_duvida(trecho[::-1])

    def test_continuidade_exige_evidencia_propria_de_cada_paralelo(self):
        from cenas_fluxo import bloco

        paralelo = [bloco(self.base, 200 + 8 * i, 252, 26, 18) for i in range(11)]

        def com_percurso_curto(imagens):
            return [bloco(im, 380 + 8 * (i % 3), 247, 26, 4) for i, im in enumerate(imagens)]

        self.conferir_espera_continua(paralelo)
        self.conferir_duvida(com_percurso_curto([self.base] * len(paralelo)))
        self.conferir_duvida(com_percurso_curto(paralelo))

    def test_defasagem_nao_libera_travessia_ou_contato_com_a_base(self):
        from cenas_fluxo import bloco

        carga, contato = [], []
        for i, y in enumerate(range(222, 283, 6)):
            x = 240 + 8 * i
            fundo = bloco(self.base, x, 282, 20, 28) if i else self.base
            carga.append(bloco(fundo, 380, y, 40, 18))
            contato.append(bloco(fundo, x + 140, 252, 24, 4))
        for nome, trecho in (("ida", carga), ("volta", carga[::-1]), ("contato", contato)):
            with self.subTest(cena=nome):
                self.conferir_duvida(trecho)

    def test_defasagem_exige_percursos_distinguiveis_e_sem_emenda(self):
        from cenas_fluxo import bloco

        curto, interrompido, proximos, fragmentado = [], [], [], []
        for i in range(11):
            x = 240 + 8 * i
            um = bloco(self.base, x, 282, 20, 28)
            dois = bloco(um, x + 140, 282, 20, 28)
            curto.append(dois if i >= 8 else um)
            interrompido.append(um if 4 <= i <= 6 else dois)
            # Na entrada, as duas regiões podem dar continuidade à primeira.
            proximos.append(bloco(um, 224 - 10 * i, 282, 20, 28) if i else um)
            fragmentado.append(bloco(dois, x, 222, 26, 44) if i else um)
        for nome, trecho in (("curto", curto), ("ausência", interrompido), ("divisão", proximos),
                             ("fusão", proximos[::-1]), ("fragmentação", fragmentado)):
            with self.subTest(cena=nome):
                self.conferir_duvida(trecho)

    def test_travessia_simultanea_a_dois_movimentos_laterais(self):
        from cenas_fluxo import bloco

        carga, laterais, juntos, deslocada = [], [], [], []
        for i, y in enumerate(range(222, 283, 6)):
            x = 240 + 8 * i
            topo = bloco(self.base, x, 222, 26, 44, 103)
            lateral = bloco(topo, x, 282, 20, 28, 103)
            laterais.append(lateral)
            carga.append(bloco(self.base, 380, y, 40, 18))
            juntos.append(bloco(lateral, 380, y, 40, 18))
            deslocada.append(bloco(lateral, 382, y, 40, 18))
        self.conferir_espera_continua(laterais)
        for nome, trecho in (("carga", carga), ("juntos", juntos), ("volta", deslocada[::-1])):
            with self.subTest(cena=nome):
                linha, medidas = self.medir_com_visita(trecho)
                self.assertEqual(intervalos(linha, "transferencia"), [(14400, 16600)])
                self.assertEqual(medidas.resumo["espera_s"], Fraction("28.8"))
                self.assertEqual(avisos.decidir(medidas), [])

    def test_perda_da_separacao_entre_regioes_interrompe_desde_a_duvida(self):
        from cenas_fluxo import bloco, travessia

        carga = travessia(self.base)
        # A circulação lateral entra nas colunas da carga no fim do percurso.
        juntos = [bloco(im, 200 + i * 10, 222, 26, 44) for i, im in enumerate(carga)]
        linha, medidas = self.medir_com_visita(juntos)
        self.assertEqual(intervalos(linha, "ambiguo"), [(14400, 16600)])
        self.assertEqual(avisos.decidir(medidas), [])

    def test_paralelo_fragmentado_so_preserva_espera_com_a_base_livre(self):
        from cenas_fluxo import bloco

        livres, sobre_a_base = [], []
        for i, y in enumerate(range(222, 283, 6)):
            x = 200 + i * 8
            topo = bloco(self.base, x, 222, 26, 44)
            livres.append(bloco(topo, x + 140, 282, 20, 28))
            # Nas mesmas colunas, o centro conjunto fica à mesma altura.
            baixo = bloco(topo, x, 282, 20, 28)
            sobre_a_base.append(bloco(baixo, x, y, 12, 10))
        self.conferir_espera_continua(livres)
        linha, medidas = self.medir_com_visita(sobre_a_base)
        self.assertEqual(intervalos(linha, "ambiguo"), [(14400, 16600)])
        self.assertEqual(avisos.decidir(medidas), [])

    def test_pausa_fora_da_soleira_preserva_os_dois_avisos(self):
        from cenas_fluxo import bloco, paralelo

        passagem = paralelo(self.base)[4:11]
        gesto = [bloco(self.base, 290, y, 10, 6) for y in range(222, 247, 4)]
        perto = [bloco(self.base, 290, y, 10, 6) for y in range(223, 248, 4)]
        self.conferir_espera_continua(passagem)
        for nome, trecho in (("pausa", passagem), ("gesto", gesto), ("perto", perto)):
            with self.subTest(cena=nome):
                self.conferir_espera_continua(trecho[:3] + [trecho[3]] * 3 + trecho[4:])

    def test_veiculo_parado_com_base_visivel_nao_e_transferencia(self):
        from cenas_fluxo import fundo

        base = fundo(tipo="veiculo")
        faixa = Faixa(1000, 100, list(range(0, 1000, 100)), 1000, base.size)
        estados = resumir(faixa, [Leitura("aberta", True, "Baú.")] * 10)["intervalos"]
        linha = ensaio([base] * 10, self.doca, faixa=faixa, estados=estados)
        self.assertEqual(intervalos(linha, "sem_transferencia"), [(0, 1000)])
        medidas = avisos.medir("A", 1, linha, escala_pts=1000)
        self.assertEqual(medidas.resumo["pausa_com_veiculo_s"], 1)
        self.assertEqual(avisos.decidir(medidas, espera_doca_s=1), [])

    def test_obstrucao_na_base_sem_perder_a_abertura(self):
        from cenas_fluxo import bloco

        for tom in (0, 84, 220):
            with self.subTest(tom=tom):
                obstrucao = bloco(self.base, 320, 252, 270, 90, tom)
                imagens = [self.base] * 10 + [obstrucao] * 6 + [self.base] * 10
                linha = ensaio(imagens, self.doca)
                self.assertTrue(all(t["porta"] == "aberta" for t in linha))
                self.assertEqual(intervalos(linha, "nao_observavel"), [(1000, 1600)])
                medidas = avisos.medir("A", 2.6, linha, escala_pts=1000)
                self.assertEqual(medidas.resumo["espera_s"], 2)
                self.assertEqual(avisos.decidir(medidas, espera_doca_s=1.5), [])

    def test_meia_travessia_e_recuo_interrompem_desde_a_duvida(self):
        from cenas_fluxo import travessia

        trecho = travessia(self.base)[:6]
        for movimento in (trecho, trecho + trecho[::-1]):
            with self.subTest(quadros=len(movimento)):
                imagens = [self.base] * 4 + movimento + [self.base] * 4
                linha = ensaio(imagens, self.doca)
                self.assertEqual(intervalos(linha, "ambiguo"), [(400, 400 + len(movimento) * 100)])

    def test_pausa_na_base_nao_vira_tempo_de_operacao(self):
        from cenas_fluxo import travessia

        carga = travessia(self.base)
        parada = [carga[5]] * 12
        imagens = [self.base] * 3 + carga[:5] + parada + carga[6:] + [self.base] * 3
        linha = ensaio(imagens, self.doca)
        self.assertEqual(intervalos(linha, "transferencia"), [])
        self.assertEqual(intervalos(linha, "nao_observavel"), [(800, 2000)])
        self.assertEqual(intervalos(linha, "ambiguo"), [(300, 800), (2000, 2500)])

    def test_parada_na_soleira_interrompe_mesmo_com_o_resto_da_base_visivel(self):
        from cenas_fluxo import bloco

        p = [bloco(self.base, x, 252, 26, 18) for x in range(240, 401, 25)]
        linha, medidas = self.medir_com_visita(p[:3] + [p[3]] * 3 + p[4:])
        self.assertEqual(intervalos(linha, "ambiguo"), [(15200, 15800)])
        self.assertEqual(avisos.decidir(medidas), [])

    def test_movimento_paralelo_que_encobre_o_vao_corta_a_espera(self):
        from cenas_fluxo import bloco

        obstrucao = [bloco(self.base, x, 252, 130, 48) for x in range(198, 450, 14)]
        imagens = [self.base] * 5 + obstrucao + [self.base] * 5
        linha = ensaio(imagens, self.doca)
        self.assertEqual(intervalos(linha, "nao_observavel"), [(500, 2300)])
        self.assertEqual(intervalos(linha, "sem_transferencia"), [(0, 500), (2300, 2800)])

    def test_uma_face_da_caixa_se_confunde_com_o_piso(self):
        from cenas_fluxo import bloco

        # Sem contraste do lado de dentro, a metade que aparece não comprova a passagem.
        carga = [bloco(self.base, 320, y, cor=191) for y in range(222, 283, 6)]
        linha = ensaio([self.base] * 4 + carga + [self.base] * 4, self.doca)
        self.assertEqual(intervalos(linha, "transferencia"), [])
        self.assertTrue(intervalos(linha, "ambiguo"))

    def test_mudanca_pequena_nos_dois_lados_nao_e_gesto_isolado(self):
        from cenas_fluxo import bloco

        pequena = [bloco(self.base, 290, y, 10, 6) for y in range(222, 283, 6)]
        linha = ensaio([self.base] * 4 + pequena + [self.base] * 4, self.doca)
        self.assertEqual(intervalos(linha, "ambiguo"), [(400, 1500)])

    def test_sequencia_de_quadros_incompleta_ou_fora_de_ordem(self):
        from visao_doca import fluxo

        faixa = Faixa(1000, 110, list(range(0, 800, 100)), 800, self.base.size)
        t = Transformacao.criar(faixa.quadro, [0, 0, 1, 1], None)
        estados = resumir(faixa, [Leitura("aberta", False, "Piso.")] * 8)["intervalos"]
        rgb = self.base.tobytes()
        for pontos in (faixa.pts[:-1], faixa.pts[::-1], faixa.pts + [800]):
            with self.assertRaises(ValueError):
                fluxo.estimar(faixa, t, self.doca, ((p, rgb) for p in pontos), estados)

    def test_nao_chama_de_passagem_saltos_laterais_ou_duas_manchas_distintas(self):
        from cenas_fluxo import bloco

        salto = [bloco(self.base, x, 222 + i * 6)
                 for i, x in enumerate([320, 340, 360, 380, 400, 420, 400, 380, 360, 340, 320])]
        dupla = [bloco(bloco(self.base, 295, y, 30), 345, y, 30) for y in range(222, 283, 6)]
        for carga in (salto, dupla):
            with self.subTest(serie="salto" if carga is salto else "dupla"):
                linha = ensaio([self.base] * 4 + carga + [self.base] * 4, self.doca)
                self.assertEqual(intervalos(linha, "ambiguo"), [(400, 1500)])

    def test_lacuna_impede_concluir_travessia_mesmo_com_origem_deslocada(self):
        from cenas_fluxo import travessia

        imagens = [self.base] * 6 + travessia(self.base) + [self.base] * 8
        pts = [100 * i + (500 if i >= 12 else 0) for i in range(len(imagens))]
        faixa = Faixa(1000, 987, pts, pts[-1] + 100, self.base.size)
        linha = ensaio(imagens, self.doca, faixa=faixa)
        self.assertEqual(intervalos(linha, "transferencia"), [])
        self.assertTrue(any(t["inicio_pts"] <= 1100 and t["fim_pts"] >= 1700
                            and t["fluxo"] == "nao_observavel" for t in linha))

    def test_sem_contexto_ou_sem_o_outro_lado_da_base(self):
        from PIL import Image

        lisa = Image.new("RGB", self.base.size, (130,) * 3)
        limite = dict(self.doca, vao=[[0.1, 0.1], [0.9, 0.1], [0.9, 1], [0.1, 1]])
        tangente = dict(self.doca, direcao_carga=[[0.1, 0.6], [0.9, 0.6]])
        for imagem, doca in ((lisa, self.doca), (self.base, limite), (self.base, tangente)):
            with self.subTest(doca=doca):
                linha = ensaio([imagem] * 8, doca)
                self.assertEqual(intervalos(linha, "nao_observavel"), [(0, 800)])
