from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from math import inf, nextafter
from pathlib import Path
import tempfile
import unittest

from cenas_presencas import DOCA, pessoa, sintetizar
from visao_doca.presencas import main


class TestPresencas(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="visao presencas ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "observacoes.jsonl"
        self.saida = self.raiz / "diagnostico.jsonl"

    def medir(self, serie, duracao, **opcoes):
        sintetizar(self.entrada, serie, duracao, **opcoes)
        with redirect_stderr(StringIO()) as erros, redirect_stdout(StringIO()):
            codigo = main([str(self.entrada), "--saida", str(self.saida)])
        self.assertEqual(codigo, 0, erros.getvalue())
        dados = list(map(json.loads, self.saida.read_bytes().splitlines()))
        self.saida.unlink()
        self.meta = dados[0]["metadados"]
        self.assertEqual(self.meta["formato"], "presencas-experimental-1")
        self.assertEqual(dados[-1]["origem"], json.loads(self.entrada.read_bytes().splitlines()[-1]))
        self.amostras = [d for d in dados if "pts" in d]
        self.rastros = [d["rastro"] for d in dados if "rastro" in d]
        self.visitas = [d["visita"] for d in dados if "visita" in d]
        resumos = [d["resumo"] for d in dados if "resumo" in d]
        self.resumos = {(r["doca_id"], r["zona"]): r for r in resumos}
        for v in self.visitas:
            movimento = v["movimento"]
            self.assertEqual(movimento[0]["inicio_s"], v["inicio_s"])
            self.assertEqual(movimento[-1]["fim_s"], v["fim_s"])
            for atual, proximo in zip(movimento, movimento[1:]):
                self.assertEqual(atual["fim_s"], proximo["inicio_s"])
            for trecho in movimento:
                self.assertLess(trecho["inicio_s"], trecho["fim_s"])
                self.assertTrue(trecho["sinais"])

    def zona(self, zona, doca="A"):
        return [v for v in self.visitas if v["doca_id"] == doca and v["zona"] == zona]

    def test_mesma_visita_a_dez_e_trinta_quadros_por_segundo_e_a_dois_hz(self):
        # O piso de trabalho inicia em x=200 px. Entrada em 1 s, saída em 3 s.
        for hz in (10, 30, 2):
            with self.subTest(hz=hz):
                serie = [(t, [pessoa(220 if 30000 <= t < 90000 else 180)])
                         for t in range(0, 120000, 30000 // hz)]
                self.medir(serie, 120000, escala=30000, hz=hz)
                visita, = self.zona("trabalho")
                self.assertEqual((visita["inicio_s"], visita["fim_s"]), (1, 3))
                self.assertEqual(visita["duracao_s"], 2)
                self.assertEqual((visita["limite_inicio"], visita["limite_fim"]),
                                 ("observado", "observado"))
                self.assertEqual(visita["movimento"][0]["nivel"], "pouco")
                rastro, = self.rastros
                self.assertAlmostEqual(rastro["deslocamento_px"], 80)

    def test_transicoes_entre_amostras_atrasam_menos_de_um_passo(self):
        for hz in (10, 30, 2):
            with self.subTest(hz=hz):
                serie = [(t, [pessoa(220 if 31500 <= t < 96600 else 180)])
                         for t in range(0, 120000, 30000 // hz)]
                self.medir(serie, 120000, escala=30000, hz=hz)
                visita, = self.zona("trabalho")
                for limite, esperado in (("inicio_pts", 31500), ("fim_pts", 96600)):
                    self.assertGreaterEqual(visita[limite], esperado)
                    self.assertLess(visita[limite] - esperado, 30000 / hz)
                self.assertAlmostEqual(visita["duracao_s"], 2.17, delta=1 / hz)

    def test_a_dois_hz_compara_a_fronteira_sem_inventar_o_ultimo_passo(self):
        for passo, nivel in ((0, "pouco"), (10, "pouco"), (20, "inconclusivo"),
                             (30, "deslocamento"), (40, "deslocamento")):
            with self.subTest(passo=passo):
                serie = [(500 * i, [pessoa(300 + passo * i)]) for i in range(5)]
                self.medir(serie, 2500, hz=2)
                visita, = self.zona("trabalho")
                self.assertEqual((visita["limite_inicio"], visita["limite_fim"]), ("arquivo", "arquivo"))
                self.assertEqual(visita["duracao_s"], 2.5)
                self.assertEqual([m["nivel"] for m in visita["movimento"]], [nivel] * 4 + ["inconclusivo"])
                self.assertEqual(visita["movimento"][-1]["inicio_s"], 2)
                self.assertAlmostEqual(self.rastros[0]["deslocamento_px"], 4 * passo)

    def test_raios_de_associacao_inclusivos_e_mais_restritos_apos_falha(self):
        for falha, raio in ((False, 100), (True, 40)):
            for excesso in (0, 1):
                with self.subTest(falha=falha, excesso=excesso):
                    serie = [(0, [pessoa(250)])]
                    if falha:
                        serie.append((100, []))
                    serie.append((len(serie) * 100, [pessoa(250 + raio + excesso)]))
                    self.medir(serie, len(serie) * 100)
                    self.assertEqual(len(self.rastros), 1 + excesso)

    def test_sentada_com_variacao_de_caixa_preserva_a_visita(self):
        # A postura é parte da referência sintética, nunca um sinal fornecido.
        serie = [(100 * i, [pessoa(720 + i % 3, altura=95 + i % 8)]) for i in range(40)]
        self.medir(serie, 4000)
        visita, = self.zona("mesa")
        self.assertEqual(visita["duracao_s"], 4)
        self.assertEqual({m["nivel"] for m in visita["movimento"][:-1]}, {"pouco"})
        self.assertGreater(self.rastros[0]["deslocamento_px"], 0)

    def test_percurso_soma_passos_no_quadro_original_inclusive_ao_voltar(self):
        # Dois triângulos de 30 × 40 px no quadro de 1 000 × 500.
        serie = [(0, [pessoa(300, 300)]), (100, [pessoa(330, 340)]), (200, [pessoa(300, 300)])]
        self.medir(serie, 300, recorte=[0.1, 0.1, 0.7, 0.8])
        rastro, = self.rastros
        self.assertEqual(rastro["passos"], 2)
        self.assertAlmostEqual(rastro["deslocamento_px"], 100)

    def test_retorno_observado_e_zonas_sobrepostas_em_duas_docas(self):
        serie = [(100 * i, [pessoa(x)]) for i, x in enumerate((550, 610, 650, 590, 540, 610, 620, 570))]
        outra = {k: v for k, v in DOCA.items() if k != "mesa"}
        self.medir(serie, 800, docas={"A": DOCA, "B": outra})
        self.assertEqual(len(self.rastros), 1)
        self.assertIsNone(self.meta["parametros"]["pausa_entre_visitas_s"])
        mesa = self.zona("mesa")
        self.assertEqual([(v["inicio_pts"], v["fim_pts"]) for v in mesa], [(100, 300), (500, 700)])
        self.assertEqual(len({v["id"] for v in self.visitas}), len(self.visitas))
        self.assertEqual({v["rastro_id"] for v in self.visitas}, {"r1"})
        resumo = self.resumos["A", "mesa"]
        self.assertEqual(resumo["por_rastro_s"], {"r1": 0.4})
        self.assertEqual(resumo["ocupacao_s"], 0.4)
        self.assertEqual((resumo["entradas_observadas"], resumo["saidas_observadas"]), (2, 2))
        self.assertNotIn(("B", "mesa"), self.resumos)
        for doca in ("A", "B"):
            for zona in ("proximidade", "trabalho"):
                self.assertEqual(self.resumos[doca, zona]["ocupacao_s"], 0.8)

    def test_mesa_une_intervalos_simultaneos_independentemente_da_ordem(self):
        serie = []
        for t in range(0, 5000, 500):
            pessoas = ([pessoa(620)] if t < 3000 else []) + ([pessoa(880)] if t >= 2000 else [])
            serie.append((t, pessoas))
        self.medir(serie, 5000, hz=2)
        resumo = self.resumos["A", "mesa"]
        self.assertEqual(resumo["por_rastro_s"], {"r1": 3, "r2": 3})
        self.assertEqual(resumo["soma_individual_s"], 6)
        self.assertEqual(resumo["ocupacao_s"], 5)
        intervalo, = resumo["intervalos"]
        self.assertEqual((intervalo["inicio_s"], intervalo["fim_s"]), (0, 5))
        self.assertEqual([r["deslocamento_px"] for r in self.rastros], [0, 0])
        antes = self.amostras, self.visitas, self.resumos
        self.medir([(t, caixas[::-1]) for t, caixas in serie], 5000, hz=2)
        self.assertEqual(antes, (self.amostras, self.visitas, self.resumos))

    def test_falha_de_meio_segundo_preserva_so_o_id_e_acima_dele_nem_o_id(self):
        for retorno, quantidade in ((700, 1), (701, 2)):
            with self.subTest(retorno=retorno):
                serie = [(0, [pessoa(700)]), (100, [pessoa(710)])]
                serie.extend((t, []) for t in range(200, 700, 100))
                serie.extend([(retorno, [pessoa(730)]), (800, [pessoa(740)])])
                self.medir(serie, 900)
                self.assertEqual(len(self.rastros), quantidade)
                self.assertEqual(sum(r["passos"] for r in self.rastros), 2)
                self.assertAlmostEqual(sum(r["deslocamento_px"] for r in self.rastros), 20)
                antes, depois = self.zona("mesa")
                self.assertEqual((antes["fim_pts"], depois["inicio_pts"]), (200, retorno))
                self.assertEqual((antes["limite_fim"], depois["limite_inicio"]), ("lacuna", "lacuna"))
                self.assertEqual(self.amostras[-2]["pessoas"][0]["vinculo"],
                                 "retomado" if quantidade == 1 else "novo")
                resumo = self.resumos["A", "mesa"]
                self.assertEqual(len(resumo["intervalos"]), 2)
                self.assertEqual(resumo["ocupacao_s"], (1100 - retorno) / 1000)
                self.assertEqual((resumo["entradas_observadas"], resumo["saidas_observadas"]), (0, 0))

    def test_cruzamento_ambiguo_fragmenta_sem_perder_a_uniao(self):
        # Na aproximação a IoU vale 1/3, abaixo da supressão padrão de 0,45.
        posicoes = [(620, 900), (690, 830), (745, 775), (830, 690)]
        self.medir([(100 * i, [pessoa(x) for x in xs]) for i, xs in enumerate(posicoes)], 400)
        self.assertEqual(len(self.rastros), 6)
        for amostra in self.amostras[2:]:
            self.assertEqual([p["vinculo"] for p in amostra["pessoas"]], ["ambiguo", "ambiguo"])
        resumo = self.resumos["A", "mesa"]
        self.assertEqual(resumo["soma_individual_s"], 0.8)
        self.assertEqual(resumo["ocupacao_s"], 0.4)
        self.assertEqual(len(resumo["intervalos"]), 1)
        self.assertEqual(resumo["entradas_observadas"], 0)
        self.assertEqual(resumo["saidas_observadas"], 0)

    def test_disputa_por_uma_caixa_nao_reativa_os_ids_anteriores(self):
        serie = [(0, [pessoa(620), pessoa(790)]), (100, [pessoa(705)]), (200, []),
                 (300, [pessoa(620), pessoa(790)])]
        self.medir(serie, 400)
        self.assertEqual(self.amostras[1]["pessoas"][0]["vinculo"], "ambiguo")
        self.assertEqual([p["rastro_id"] for p in self.amostras[-1]["pessoas"]], ["r4", "r5"])
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 0.3)

    def test_contraexemplo_troca_completa_entre_amostras_e_indistinguivel(self):
        # A e B trocam de posição no intervalo. As caixas dão a mesma evidência
        # de duas pessoas paradas. Os dois IDs ficam nas posições de origem.
        serie = [(0, [pessoa(620), pessoa(880)]), (500, [pessoa(880), pessoa(620)])]
        self.medir(serie, 1000, hz=2)
        self.assertEqual([r["deslocamento_px"] for r in self.rastros], [0, 0])
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 1)

    def test_pts_irregulares_salto_e_cauda_longa_nao_emprestam_tempo(self):
        serie = [(t, [pessoa(710)]) for t in (0, 100, 220, 780, 800)]
        self.medir(serie, 1050)
        antes, depois = self.zona("mesa")
        self.assertEqual((antes["inicio_pts"], antes["fim_pts"]), (0, 220))
        self.assertEqual((depois["inicio_pts"], depois["fim_pts"]), (780, 800))
        self.assertEqual((antes["limite_fim"], depois["limite_inicio"], depois["limite_fim"]),
                         ("lacuna", "lacuna", "lacuna"))
        self.assertNotEqual(antes["rastro_id"], depois["rastro_id"])
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 0.24)
        self.assertEqual([q["pts"] for q in self.amostras if q["cobertura"] == "lacuna"], [220, 800])

    def test_limite_de_cobertura_inclusivo_e_lacuna_antes_da_primeira_posicao(self):
        serie = [(t, [pessoa(710)]) for t in (500, 650, 801)]
        self.medir(serie, 951, inicio=0.1)
        self.assertEqual(self.amostras[0]["sem_amostra_inicial"], {"inicio_s": 0.1, "fim_s": 0.5})
        self.assertEqual(self.meta["parametros"]["intervalo_maximo_s"], 0.15)
        self.assertEqual([q["cobertura"] for q in self.amostras], ["amostra", "lacuna", "amostra"])
        antes, depois = self.zona("mesa")
        self.assertEqual((antes["limite_inicio"], antes["limite_fim"]), ("lacuna", "lacuna"))
        self.assertEqual((depois["limite_inicio"], depois["limite_fim"]), ("lacuna", "arquivo"))
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 0.3)
        self.medir([(0, [pessoa(710)])], 1001, hz=1)
        self.assertEqual(self.visitas, [])
        self.assertEqual(self.amostras[0]["cobertura"], "lacuna")

    def test_recorte_nao_extrapola_antes_do_primeiro_pts_nem_arredonda_o_fim(self):
        serie = [(t, [pessoa(750)]) for t in (100, 200, 300)]
        self.medir(serie, 500, inicio=0.05, fim=0.3555)
        self.assertEqual(self.amostras[0]["sem_amostra_inicial"], {"inicio_s": 0.05, "fim_s": 0.1})
        visita, = self.zona("mesa")
        self.assertEqual((visita["inicio_s"], visita["fim_s"]), (0.1, 0.3555))
        self.assertEqual((visita["inicio_pts"], visita["fim_pts"]), (100, None))
        self.assertEqual((visita["limite_inicio"], visita["limite_fim"]), ("recorte", "recorte"))
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 0.2555)

    def test_corte_indistinguivel_do_pts_preserva_so_a_amostra(self):
        serie = [(4004, [pessoa(710)])]
        self.medir(serie, 6006, escala=30000, hz=30, inicio=0.13, fim=4004 / 30000)
        self.assertEqual([q["pts"] for q in self.amostras], [4004])
        self.assertEqual(self.visitas, [])
        for resumo in self.resumos.values():
            self.assertEqual((resumo["visitas"], resumo["intervalos"]), (0, []))
            self.assertEqual((resumo["ocupacao_s"], resumo["soma_individual_s"]), (0, 0))
            self.assertEqual(resumo["por_rastro_s"], {})

    def test_corte_curto_representavel_e_inicio_sem_lacuna_na_precisao_publicada(self):
        for fim in (0.133467, nextafter(4004 / 30000, inf)):
            with self.subTest(fim=fim):
                self.medir([(4004, [pessoa(710)])], 6006, escala=30000, hz=30, inicio=0.13, fim=fim)
                visita, = self.zona("mesa")
                self.assertEqual((visita["inicio_s"], visita["fim_s"]), (4004 / 30000, fim))
                self.assertGreater(visita["duracao_s"], 0)
                self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], visita["duracao_s"])
                if fim == 0.133467:
                    self.assertEqual(visita["duracao_s"], 1 / 3000000)
        self.medir([(5005, [pessoa(710)])], 6006, escala=30000, hz=30, inicio=5005 / 30000)
        self.assertNotIn("sem_amostra_inicial", self.amostras[0])
        self.assertEqual(self.zona("mesa")[0]["fim_pts"], 6006)

    def test_corte_no_ultimo_ponto_conserva_tempo_anterior_e_saida_observada(self):
        for x, limite in ((650, "recorte"), (580, "observado")):
            with self.subTest(x=x):
                serie = [(3003, [pessoa(610)]), (4004, [pessoa(x)])]
                self.medir(serie, 6006, escala=30000, hz=30, inicio=0.1, fim=4004 / 30000)
                visita, = self.zona("mesa")
                self.assertEqual(visita["limite_fim"], limite)
                self.assertEqual(visita["fim_s"], 4004 / 30000)
                self.assertEqual(visita["duracao_s"], 1001 / 30000)
                if x == 650:
                    self.assertEqual([m["nivel"] for m in visita["movimento"]], ["deslocamento"])
                self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 1001 / 30000)
                self.assertAlmostEqual(self.rastros[0]["deslocamento_px"], abs(x - 610))

    def test_caixa_no_limite_do_recorte_interrompe_a_visita(self):
        corte = dict(pessoa(820), cortada=True)
        serie = [(0, [pessoa(810)]), (100, [corte]), (200, [pessoa(800)])]
        self.medir(serie, 300, recorte=[0, 0, 0.85, 1])
        sinal, = self.amostras[1]["pessoas"]
        self.assertIn("mesa", sinal["zonas"]["A"])
        self.assertIsNone(sinal["rastro_id"])
        self.assertEqual(sinal["vinculo"], "posicao_incerta")
        self.assertFalse(self.resumos["A", "mesa"]["zona_inteira_no_recorte"])
        self.assertEqual(self.resumos["A", "mesa"]["ocupacao_s"], 0.2)
        self.assertEqual(len(self.zona("mesa")), 2)
        self.assertIsNone(self.rastros[0]["deslocamento_px"])

    def test_sem_deteccoes_e_mesa_fora_do_recorte(self):
        self.medir([(0, []), (100, [])], 200, recorte=[0, 0, 0.5, 1])
        self.assertEqual(self.visitas, [])
        self.assertEqual(self.rastros, [])
        self.assertEqual([a["pessoas"] for a in self.amostras], [[], []])
        mesa = self.resumos["A", "mesa"]
        self.assertFalse(mesa["zona_inteira_no_recorte"])
        self.assertEqual((mesa["intervalos"], mesa["por_rastro_s"], mesa["ocupacao_s"]), ([], {}, 0))
        self.assertIn("pode estar ocupada", " ".join(self.meta["sinais"]))
