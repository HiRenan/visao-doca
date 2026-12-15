"""O índice na lista de cada PTS identifica a pessoa apenas no gabarito."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cenas_presencas import DOCA, pessoa, sintetizar
from visao_doca.presencas import executar


def caixas(*xs):
    return [pessoa(x, altura=100, largura=32) if x is not None else None for x in xs]


def diagnostico(serie, duracao, hz):
    with TemporaryDirectory(prefix="duplas ") as pasta:
        entrada = Path(pasta) / "observacoes.jsonl"
        saida = Path(pasta) / "presencas.jsonl"
        observacoes = [(t, [p for p in quadro if p is not None]) for t, quadro in serie]
        sintetizar(entrada, observacoes, duracao, hz=hz)
        executar(str(entrada), str(saida))
        # A inversão das caixas muda o hash de origem.
        return list(map(json.loads, saida.read_bytes().splitlines()))[:-1]


def contar(serie, amostras):
    """Cada vínculo compara a pessoa atual com a última vista no mesmo ID."""
    ultimo_id, ultima_pessoa = {}, {}
    validos = quebras = falsos = trocas = 0
    for (_, quadro), amostra in zip(serie, amostras, strict=True):
        referencia = {tuple(p["posicao"]): i for i, p in enumerate(quadro) if p is not None}
        for p in amostra["pessoas"]:
            rastro = p["rastro_id"]
            if rastro is None:
                continue
            rotulo = referencia[tuple(p["posicao"])]
            if rastro in ultima_pessoa:
                if ultima_pessoa[rastro] == rotulo:
                    validos += 1
                else:
                    falsos += 1
                    trocas += rotulo in ultimo_id and ultimo_id[rotulo] != rastro
            elif rotulo in ultimo_id:
                quebras += 1
            ultima_pessoa[rastro] = rotulo
            ultimo_id[rotulo] = rastro
    return validos, quebras, falsos, trocas


class TestDuplas(unittest.TestCase):
    def conferir(self, serie, duracao, esperados, hz=10, lacunas=()):
        dados = diagnostico(serie, duracao, hz)
        invertida = [(pts, quadro[::-1]) for pts, quadro in serie]
        self.assertEqual(dados, diagnostico(invertida, duracao, hz))
        self.amostras = [d for d in dados if "pts" in d]
        self.rastros = [d["rastro"] for d in dados if "rastro" in d]
        self.mesa = [d["visita"] for d in dados if d.get("visita", {}).get("zona") == "mesa"]
        for amostra in self.amostras:
            ids = [p["rastro_id"] for p in amostra["pessoas"] if not p["cortada"]]
            self.assertNotIn(None, ids)
            self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([a["pts"] for a in self.amostras if a["cobertura"] == "lacuna"], list(lacunas))

        # Referência por PTS e retângulo, independente das visitas e dos IDs.
        fins = [t for t, _ in serie[1:]] + [duracao]
        for resumo in (d["resumo"] for d in dados if "resumo" in d):
            (x0, y0), _, (x1, y1), _ = DOCA[resumo["zona"]]
            intervalos = []
            soma = 0
            for (pts, quadro), fim in zip(serie, fins):
                if pts in lacunas:
                    continue
                n = sum(x0 <= p["posicao"][0] <= x1 and y0 <= p["posicao"][1] <= y1
                        for p in quadro if p is not None and not p["cortada"])
                if n:
                    if intervalos and intervalos[-1][1] == pts:
                        intervalos[-1][1] = fim
                    else:
                        intervalos.append([pts, fim])
                    soma += n * (fim - pts)
            self.assertEqual([[i["inicio_pts"], i["fim_pts"]] for i in resumo["intervalos"]], intervalos)
            self.assertEqual(resumo["ocupacao_s"], sum(y - x for x, y in intervalos) / 1000)
            self.assertEqual(resumo["soma_individual_s"], soma / 1000)
            visitas = [d["visita"] for d in dados if d.get("visita", {}).get("zona") == resumo["zona"]]
            self.assertAlmostEqual(sum(v["duracao_s"] for v in visitas), soma / 1000)
        self.assertEqual(contar(serie, self.amostras), esperados)

    def test_paradas_e_lado_a_lado_preservam_visitas_so_com_passos_curtos(self):
        for hz in (2, 10):
            for velocidade in (0, 10):
                with self.subTest(hz=hz, velocidade=velocidade):
                    serie = []
                    for t in range(0, 2500, 1000 // hz):
                        dx = velocidade * t / 1000
                        serie.append((t, caixas(700 + dx, 737 + dx)))
                    self.conferir(serie, 2500, (48, 0, 0, 0) if hz == 10 else (0, 8, 0, 0), hz)
                    self.assertEqual(len(self.rastros), 2 if hz == 10 else 10)
                    if hz == 10:
                        self.assertEqual(len(self.mesa), 2)
                        for r, v in zip(self.rastros, self.mesa):
                            self.assertAlmostEqual(r["deslocamento_px"], velocidade * 2.4)
                            self.assertEqual((v["inicio_pts"], v["fim_pts"]), (0, 2500))
                            self.assertEqual((v["limite_inicio"], v["limite_fim"]), ("arquivo", "arquivo"))
                            self.assertEqual({m["nivel"] for m in v["movimento"][:-1]}, {"pouco"})

    def test_controle_com_alturas_diferentes_e_movimento_diagonal(self):
        serie = [(100 * i, [pessoa(616 + 2 * i, 330 + 3 * i, 140, 42),
                            pessoa(669 + 2 * i, 339 + 3 * i, 160, 46)]) for i in range(8)]
        self.conferir(serie, 800, (14, 0, 0, 0))

    def test_limites_de_deslocamento_e_da_alternativa_cruzada(self):
        # Com 100 px de altura, o primeiro caso anda 5 px e a alternativa está a 30 px.
        for passo, distancia, validos in ((5, 35, 4), (6, 36, 0), (5, 34, 0)):
            serie = [(100 * i, caixas(700 + i * passo, 700 + distancia + i * passo)) for i in range(3)]
            self.conferir(serie, 300, (validos, 4 - validos, 0, 0))

    def test_dois_passos_pelos_pts_inclusive_150_ms_sem_depender_de_hz(self):
        # A 8 Hz o limite de cobertura é 187,5 ms. Um passo de 151 ms ainda tem duração.
        for tempos, validos in (((0, 150, 260), 4), ((0, 130, 280), 4),
                                 ((0, 151, 260), 0), ((0, 130, 281), 0)):
            with self.subTest(tempos=tempos):
                serie = [(t, caixas(700, 737)) for t in tempos]
                self.conferir(serie, 375, (validos, 4 - validos, 0, 0), hz=8)

    def test_troca_completa_proxima_sem_terceira_posicao_e_distante(self):
        for hz in (2, 10):
            passo = 1000 // hz
            serie = [(0, caixas(700, 737)), (passo, caixas(737, 700))]
            self.conferir(serie, 2 * passo, (0, 2, 0, 0), hz)
            self.assertEqual([p["vinculo"] for p in self.amostras[1]["pessoas"]], ["ambiguo"] * 2)
        # Limite preexistente dos pares únicos. Os dois IDs ficam nas posições de origem.
        self.conferir([(0, caixas(620, 880)), (500, caixas(880, 620))], 1000, (0, 0, 2, 2), hz=2)

    def test_troca_oculta_com_tres_amostras_iguais_parece_imobilidade(self):
        paradas = [(t, caixas(700, 737)) for t in (0, 100, 200)]
        troca = paradas[:2] + [(200, caixas(737, 700))]
        self.assertEqual(diagnostico(troca, 300, 10), diagnostico(paradas, 300, 10))
        self.conferir(paradas, 300, (4, 0, 0, 0))
        self.conferir(troca, 300, (2, 0, 2, 2))

    def test_inversao_de_largura_ou_altura_veta_a_dupla_sem_atribuir_o_par_oposto(self):
        for altura, largura in ((100, 48), (100, 33), (120, 32)):
            for troca in (100, 200, 300):
                with self.subTest(altura=altura, largura=largura, troca=troca):
                    duracao = max(300, troca + 100)
                    serie = []
                    for t in range(0, duracao, 100):
                        x, y = (700, 737) if t < troca else (737, 700)
                        serie.append((t, [pessoa(x, 350, 100, 32), pessoa(y, 350, altura, largura)]))
                    self.conferir(serie, duracao, (4, 2, 0, 0) if troca == 300 else (0, 4, 0, 0))

    def test_empate_no_meio_nao_esconde_inversao_nas_pontas(self):
        for h, l in ((100, 48), (120, 32)):
            antes = [pessoa(700, 350, 100, 32), pessoa(737, 350, h, l)]
            empate = [pessoa(x, 350, (100 + h) / 2, (32 + l) / 2) for x in (700, 737)]
            depois = [pessoa(737, 350, 100, 32), pessoa(700, 350, h, l)]
            self.conferir([(0, antes), (100, empate), (200, depois)], 300, (0, 4, 0, 0))
            self.conferir([(0, antes), (100, antes), (200, empate), (300, depois)], 400, (4, 2, 0, 0))
            for n in (2, 7):
                serie = [(0, antes)] + [(100 * i, empate) for i in range(1, n + 1)]
                fim = 100 * (n + 1)
                self.conferir(serie + [(fim, depois)], fim + 100, (2 * n, 2, 0, 0))
                self.conferir(serie + [(fim, antes)], fim + 100, (2 * n + 2, 0, 0, 0))

    def test_inversao_visivel_so_depois_da_troca_oculta_nao_corrige_o_passado(self):
        antes = [pessoa(700, 350, 100, 32), pessoa(737, 350, 100, 48)]
        empate = [pessoa(x, 350, 100, 40) for x in (700, 737)]
        depois = [pessoa(737, 350, 100, 32), pessoa(700, 350, 100, 48)]
        serie = [(0, antes), (100, empate), (200, empate[::-1]), (300, depois)]
        self.conferir(serie, 400, (2, 2, 2, 2))

    def test_ordenacao_horizontal_muda_sem_inverter_as_dimensoes_da_dupla_vertical(self):
        serie = [(100 * i, [pessoa(700 + dx, 330, 100, 32), pessoa(700 - dx, 370, 100, 33)])
                 for i, dx in enumerate((-1, 1, -1, 1, -1))]
        self.conferir(serie, 500, (8, 0, 0, 0))

    def test_reinicio_da_dupla_descarta_a_ordem_apos_lacuna_retomada_e_corte(self):
        antes = [pessoa(945, 350, 100, 32), pessoa(982, 350, 100, 33)]
        depois = [pessoa(945, 350, 100, 33), pessoa(982, 350, 100, 32)]
        inicio = [(t, antes) for t in (0, 100, 200)]
        fim = [(t, depois) for t in (400, 500, 600)]
        self.conferir(inicio + fim, 700, (8, 2, 0, 0), lacunas=(200,))
        self.conferir(inicio + [(300, [])] + fim, 700, (10, 0, 0, 0))
        self.assertEqual([p["vinculo"] for p in self.amostras[4]["pessoas"]], ["retomado"] * 2)
        self.conferir(inicio + [(300, caixas(945, 984))] + fim, 700, (8, 3, 0, 0))

    def test_oscilacao_sem_troca_custa_quebras_so_na_disputa_e_acima_do_arredondamento(self):
        for x, delta, validos in ((737, 1, 0), (737, 1e-12, 8), (880, 1, 8)):
            serie = [(100 * i, [pessoa(700, 350, 100, 32 + delta * (i % 2)),
                                pessoa(x, 350, 100, 32 + delta * (1 - i % 2))]) for i in range(5)]
            self.conferir(serie, 500, (validos, 8 - validos, 0, 0))

    def test_aproximacao_cruzamento_e_uma_caixa_disputada(self):
        for hz in (2, 10):
            passo = 1000 // hz
            for posicoes in ([(700, 737), (710, 727), (727, 710), (737, 700)],
                             [(700, 737), (700,), (700, 737)]):
                with self.subTest(hz=hz, posicoes=posicoes):
                    serie = [(i * passo, caixas(*xs)) for i, xs in enumerate(posicoes)]
                    self.conferir(serie, len(serie) * passo, (0, sum(map(len, posicoes)) - 2, 0, 0), hz)

    def test_um_par_forte_nao_basta_nem_sobra_ligacao_por_eliminacao(self):
        for xs in ((700, 748), (700, 752), (705, 732), (700, 737, 772)):
            with self.subTest(xs=xs):
                serie = [(0, caixas(700, 737)), (100, caixas(700, 737)), (200, caixas(*xs))]
                self.conferir(serie, 300, (0, 4, 0, 0))
        serie = [(0, caixas(700, 737, 772)), (100, caixas(700, 737)), (200, caixas(700, 737))]
        self.conferir(serie, 300, (0, 4, 0, 0))

    def test_retomada_disputada_impede_apoio_mesmo_com_terceiro_rastro_oculto(self):
        serie = [(0, caixas(None, None, 757)), (100, []), (200, caixas(700, 734)),
                 (300, caixas(700, 735)), (400, caixas(700, 738))]
        self.conferir(serie, 500, (0, 4, 0, 0))

    def test_outra_dupla_na_mesma_amostra_nao_serve_de_apoio(self):
        serie = [(0, caixas(700, 737)), (100, caixas(700, 737, 830, 867)),
                 (200, caixas(None, None, 830, 867))]
        self.conferir(serie, 300, (0, 4, 0, 0))

    def test_concorrente_extra_interrompe_apenas_a_dupla_que_disputa(self):
        quatro = caixas(700, 737, 840, 877)
        for x in (665, 912):
            serie = [(0, quatro), (100, quatro), (200, quatro + caixas(x))]
            self.conferir(serie, 300, (4, 4, 0, 0))
            motivos = [p["vinculo"] for p in self.amostras[1]["pessoas"]]
            self.assertEqual(motivos, ["ambiguo"] * 2 + ["continuo"] * 2 if x == 665
                             else ["continuo"] * 2 + ["ambiguo"] * 2)

    def test_troca_de_parceiro_exige_apoio_da_nova_dupla(self):
        primeira = [pessoa(700, 350, 100, 32), pessoa(737, 350, 100, 33)]
        segunda = [pessoa(658, 350, 100, 32), None, pessoa(621, 350, 100, 31)]
        inicio = [(t, primeira) for t in (0, 100, 200)] + [(300, caixas(658, 779))]
        self.conferir(inicio + [(400, segunda), (500, segunda)], 600, (6, 3, 0, 0))
        self.conferir(inicio + [(t, segunda) for t in (400, 500, 600)], 700, (10, 1, 0, 0))

    def test_apoio_nao_atravessa_lacuna_falha_ou_corte(self):
        serie = [(t, caixas(700, 737)) for t in (0, 50, 150, 200)]
        self.conferir(serie, 250, (0, 6, 0, 0), hz=20, lacunas=(50,))
        serie = [(t, caixas(700, 737) if t != 200 else []) for t in range(0, 500, 100)]
        self.conferir(serie, 500, (2, 4, 0, 0))
        self.assertEqual([p["vinculo"] for p in self.amostras[3]["pessoas"]], ["retomado"] * 2)
        self.assertTrue(all(r["deslocamento_px"] is None for r in self.rastros))
        self.assertEqual(len(self.mesa), 8)
        serie = [(t, caixas(945, 984 if t == 200 else 982)) for t in range(0, 500, 100)]
        self.conferir(serie, 500, (0, 7, 0, 0))
        cortada = self.amostras[2]["pessoas"][1]
        self.assertEqual((cortada["rastro_id"], cortada["vinculo"]), (None, "posicao_incerta"))

    def test_saida_e_retorno_nao_unem_as_visitas(self):
        serie = [(i * 100, caixas(x, x + 37)) for i, x in enumerate((602, 598, 594, 598, 602))]
        self.conferir(serie, 500, (8, 0, 0, 0))
        visitas = [v for v in self.mesa if v["rastro_id"] == "r1"]
        self.assertEqual([(v["inicio_pts"], v["fim_pts"]) for v in visitas], [(0, 100), (400, 500)])
        self.assertEqual((visitas[0]["limite_fim"], visitas[1]["limite_inicio"]), ("observado", "observado"))
