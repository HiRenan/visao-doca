"""O índice na lista de cada PTS identifica a pessoa apenas no gabarito."""

import json
from importlib.util import find_spec
from itertools import pairwise, product
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cenas_presencas import DOCA, pessoa, sintetizar
from visao_doca.geometria import zonas
from visao_doca.presencas import executar


def caixas(*xs):
    return [pessoa(x, altura=100, largura=32) if x is not None else None for x in xs]


def distintas(*xs):
    return [pessoa(x, 350, 100, (22, 35)[i % 2]) if x is not None else None for i, x in enumerate(xs)]


def par(xa, xb, la=24, lb=36, ha=100, hb=100):
    return [pessoa(xa, 350, ha, la), pessoa(xb, 350, hb, lb)]


def escalas_distintas(x, y, sentido, larguras=(88, 16)):
    # Espelho em x = 600, na borda da mesa.
    return [pessoa(600 + sentido * (x - 600), y, 310, larguras[0]),
            pessoa(600 + sentido * 8, 350, 48, larguras[1])]


def caixa_subpixel(x, y, altura, largura, espelho):
    p = pessoa(x, y, altura, largura)
    if espelho:
        # Refletir cada borda separadamente pode deslocar o centro.
        centro = 1 - p["posicao"][0]
        raio = (p["caixa"][2] - p["caixa"][0]) / 2
        p["caixa"][0], p["caixa"][2] = centro - raio, centro + raio
        p["posicao"][0] = centro
    return p


def dupla_subpixel(x, espelho):
    fixa = caixa_subpixel(643.065, 350, 0.27, 0.1, espelho)
    return ([caixa_subpixel(642.935, 350, 2, 1, espelho), fixa],
            [caixa_subpixel(x, 350.05, 2, 1, espelho), fixa],
            [caixa_subpixel(x, 350.05, 2, 1.1, espelho), fixa])


def decodificar_recorte(tensor, lado):
    from visao_doca.geometria import Transformacao
    from visao_doca.yolox import decodificar

    quadro = (3840, 2160)
    recorte = [2323 / 3840, 1350 / 2160, (2323 + lado) / 3840, (1350 + lado) / 2160]
    tr = Transformacao.criar(quadro, [0, 0, 1, 1], recorte)
    caixas = sorted(decodificar(tensor, tr, 0.3, 0.45), key=lambda p: p["posicao"][0])
    return caixas, dict(quadro=quadro, recorte=recorte)


def vinculos(motivo, *ids):
    return [(f"r{i}", motivo) for i in ids]


def incluir_intervalo(trechos, inicio, fim):
    if trechos and trechos[-1][1] == inicio:
        trechos[-1][1] = fim
    else:
        trechos.append([inicio, fim])


def historia(antes, meio, depois, evento, tempos=(0, 100, 200, 300), *, inicio=None):
    # Os rótulos podem mudar na terceira leitura sem mudar as caixas observadas.
    if evento == "troca":
        meio, depois = meio[::-1], depois[::-1]
    elif evento == "substituicao":
        meio = [meio[0], None, meio[1]]
        depois = [depois[0], None, depois[1]]
    return list(zip(tempos, (antes if inicio is None else inicio, antes, meio, depois), strict=True))


def diagnostico(serie, duracao, hz, **opcoes):
    with TemporaryDirectory(prefix="duplas ") as pasta:
        entrada = Path(pasta) / "observacoes.jsonl"
        saida = Path(pasta) / "presencas.jsonl"
        observacoes = [(t, [p for p in quadro if p is not None]) for t, quadro in serie]
        sintetizar(entrada, observacoes, duracao, hz=hz, **opcoes)
        executar(str(entrada), str(saida))
        # A inversão das caixas muda o hash de origem.
        return list(map(json.loads, saida.read_bytes().splitlines()))[:-1]


def contar(serie, amostras):
    """Cada vínculo compara a pessoa atual com a última vista no mesmo ID."""
    ultimo_id, ultima_pessoa = {}, {}
    validos = quebras = falsos = trocas = 0
    for (pts, quadro), amostra in zip(serie, amostras, strict=True):
        # O consumidor publica as ocorrências em ordem de caixa. Os pés podem coincidir.
        referencia = sorted((p["caixa"], i, p) for i, p in enumerate(quadro) if p is not None)
        if len({tuple(c) for c, _, _ in referencia}) != len(referencia):
            raise ValueError("Caixas idênticas sem gabarito unívoco.")
        if pts != amostra["pts"]:
            raise ValueError("PTS divergente do gabarito.")
        for (_, rotulo, origem), p in zip(referencia, amostra["pessoas"], strict=True):
            rastro = p["rastro_id"]
            if (any(p[k] != origem[k] for k in ("posicao", "altura", "cortada", "escore"))
                    or p["zonas"] != zonas({"A": DOCA}, origem["posicao"])
                    or (rastro is None) != origem["cortada"]):
                raise ValueError("Ocorrência divergente do gabarito.")
            if rastro is None:
                continue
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
    def conferir(self, serie, duracao, esperados, hz=10, lacunas=(), **opcoes):
        dados = diagnostico(serie, duracao, hz, **opcoes)
        invertida = [(pts, quadro[::-1]) for pts, quadro in serie]
        self.assertEqual(dados, diagnostico(invertida, duracao, hz, **opcoes))
        self.amostras = [d for d in dados if "pts" in d]
        self.rastros = [d["rastro"] for d in dados if "rastro" in d]
        self.mesa = [d["visita"] for d in dados if d.get("visita", {}).get("zona") == "mesa"]
        self.por_rastro = next(d["resumo"]["por_rastro_s"] for d in dados
                               if d.get("resumo", {}).get("zona") == "mesa")
        for amostra in self.amostras:
            ids = [p["rastro_id"] for p in amostra["pessoas"] if not p["cortada"]]
            self.assertNotIn(None, ids)
            self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([a["pts"] for a in self.amostras if a["cobertura"] == "lacuna"], list(lacunas))

        # União e soma independem dos IDs. Confira também as visitas de cada ID publicado.
        fins = [t for t, _ in serie[1:]] + [duracao]
        for resumo in (d["resumo"] for d in dados if "resumo" in d):
            (x0, y0), _, (x1, y1), _ = DOCA[resumo["zona"]]
            intervalos = []
            por_id = {}
            soma = 0
            for (pts, quadro), fim, amostra in zip(serie, fins, self.amostras, strict=True):
                if pts in lacunas:
                    continue
                for p in amostra["pessoas"]:
                    if p["rastro_id"] and resumo["zona"] in p["zonas"].get(resumo["doca_id"], []):
                        incluir_intervalo(por_id.setdefault(p["rastro_id"], []), pts, fim)
                n = sum(x0 <= p["posicao"][0] <= x1 and y0 <= p["posicao"][1] <= y1
                        for p in quadro if p is not None and not p["cortada"])
                if n:
                    incluir_intervalo(intervalos, pts, fim)
                    soma += n * (fim - pts)
            self.assertEqual([[i["inicio_pts"], i["fim_pts"]] for i in resumo["intervalos"]], intervalos)
            self.assertEqual(resumo["ocupacao_s"], sum(y - x for x, y in intervalos) / 1000)
            self.assertEqual(resumo["soma_individual_s"], soma / 1000)
            visitas = [d["visita"] for d in dados if d.get("visita", {}).get("zona") == resumo["zona"]]
            self.assertAlmostEqual(sum(v["duracao_s"] for v in visitas), soma / 1000)
            self.assertCountEqual([(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in visitas],
                                  [(r, x, y) for r, trechos in por_id.items() for x, y in trechos])
            self.assertEqual(resumo["por_rastro_s"], {r: sum(y - x for x, y in trechos) / 1000
                                                      for r, trechos in por_id.items()})
        self.assertEqual(contar(serie, self.amostras), esperados)

    def conferir_vinculos(self, *esperados):
        self.assertEqual([[(p["rastro_id"], p["vinculo"]) for p in a["pessoas"]]
                          for a in self.amostras if a["pessoas"]], list(esperados))

    def test_contador_distingue_caixas_com_os_mesmos_pes_e_valida_a_ordem(self):
        quadro = [pessoa(616, 350, 112, 20), pessoa(616, 350, 121, 50)]
        self.conferir([(0, quadro)], 100, (0, 0, 0, 0))
        self.assertEqual([p["altura"] for p in self.amostras[0]["pessoas"]], [p["altura"] for p in quadro[::-1]])
        serie = [(t, quadro) for t in (0, 100, 200)]
        self.conferir(serie, 300, (0, 4, 0, 0))
        a = self.amostras[0]
        for invalida in (dict(a, pts=1), dict(a, pessoas=a["pessoas"][::-1]), dict(a, pessoas=a["pessoas"][:1])):
            with self.assertRaises(ValueError):
                contar(serie[:1], [invalida])

    def test_contador_recusa_identidade_de_caixas_identicas(self):
        serie = [(t, caixas(616, 616)) for t in (0, 100, 200)]
        dados = diagnostico(serie, 300, 10, iou=1)
        self.assertEqual(sum("rastro" in d for d in dados), 6)
        with self.assertRaisesRegex(ValueError, "gabarito unívoco"):
            contar(serie, [a for a in dados if "pts" in a])

    def test_paradas_e_lado_a_lado_preservam_visitas_so_com_passos_curtos(self):
        for hz in (2, 10):
            for velocidade in (0, 10):
                with self.subTest(hz=hz, velocidade=velocidade):
                    passos = [(t, velocidade * t / 1000) for t in range(0, 2500, 1000 // hz)]
                    serie = [(t, caixas(700 + dx, 737 + dx)) for t, dx in passos]
                    self.conferir(serie, 2500, (0, 2 * len(serie) - 2, 0, 0), hz)
                    self.assertEqual(len(self.rastros), 2 * len(serie))

                    serie = [(t, par(700 + dx, 737 + dx)) for t, dx in passos]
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

    def test_controles_distintos_em_repouso_em_movimento_e_com_ruido(self):
        for passo in (0, 1):
            serie = [(i * 100, par(575 + passo * i, 614 + passo * i)) for i in range(25)]
            self.conferir(serie, 2500, (48, 0, 0, 0))
            self.assertEqual(self.por_rastro, {"r2": 2.5})
        serie = [(i * 100, par(585 + 2 * i, 632 + 2 * i, 26, 41, 124, 136)) for i in range(11)]
        self.conferir(serie, 1100, (20, 0, 0, 0))
        self.assertEqual(self.por_rastro, {"r1": 0.3, "r2": 1.1})
        serie = []
        for i in range(12):
            ruido = (-1) ** i
            serie.append((i * 100, [pessoa(670 - i, 310 + 2 * i, 108 + ruido, 25 - ruido / 2),
                                    pessoa(711 - i, 320 + 2 * i, 122 - ruido, 34 + ruido / 2)]))
        self.conferir(serie, 1200, (22, 0, 0, 0))

    def test_margem_entre_dimensoes_e_variacao_de_cada_caixa(self):
        # A margem de 5% de cada largura soma 4 px quando as larguras são 38 e 42.
        for largura, n in ((41.99, 0), (42, 0), (42.01, 4)):
            serie = [(t, par(700, 739, 38, largura)) for t in (0, 100, 200)]
            self.conferir(serie, 300, (n, 4 - n, 0, 0))
        for largura, altura, n in ((20.99, 104.99, 4), (21, 105, 4), (21.01, 105, 0), (21, 105.01, 0)):
            fixas = par(700, 739, 20, 36)
            variacao = par(700, 739, largura, 36, altura)
            # Voltar ao empate de altura no fim custa as últimas duas ligações.
            self.conferir([(0, fixas), (100, variacao), (200, fixas)], 300, (n // 2, 4 - n // 2, 0, 0))
            self.conferir([(0, fixas), (100, variacao), (200, variacao)], 300, (n, 4 - n, 0, 0))

    def test_pares_unicos_e_empate_nao_unem_visitas_de_pessoas_diferentes(self):
        for inicio, empate, troca in (
            (par(573, 627), par(576, 624, 30, 30), par(624, 576)),
            (par(573, 627, 32, 32, 100, 114), caixas(576, 624), par(624, 576, 32, 32, 100, 114)),
        ):
            for meio in (troca, empate[::-1]):
                self.conferir([(0, inicio), (100, empate), (200, meio), (300, troca)], 400, (2, 4, 0, 0))
                self.assertEqual(self.por_rastro, {"r2": 0.2, "r4": 0.1, "r6": 0.1})
                self.assertEqual([(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in self.mesa],
                                 [("r2", 0, 200), ("r4", 200, 300), ("r6", 300, 400)])
        inicio = [(t, par(576, 624)) for t in (0, 100, 200)]
        unicos = [(300, par(573, 627, 30, 30)), (400, par(576, 624, 30, 30))]
        for fim in (par(624, 576), par(576, 624)):
            self.conferir(inicio + unicos + [(500, fim), (600, fim)], 700, (8, 4, 0, 0))
            self.assertEqual(self.por_rastro, {"r2": 0.5, "r4": 0.1, "r6": 0.1})

    def test_ordem_distinta_atravessa_pares_unicos_sem_fornecer_apoio_temporal(self):
        # Uma dimensão segue bem separada. A outra empata e pode inverter.
        for normal, empate, inversa in (
            ((32, 33, 100, 115), (32, 32, 100, 115), (33, 32, 100, 115)),
            ((24, 36, 100, 102), (24, 36, 100, 100), (24, 36, 102, 100)),
        ):
            antes = par(576, 624, *normal)
            igual = par(576, 624, *empate)
            depois = par(576, 624, *inversa)
            inicio = [(0, par(573, 627, *normal)), (100, igual)]
            self.conferir(inicio + [(200, antes)], 300, (2, 2, 0, 0))
            self.conferir(inicio + [(200, antes), (300, antes)], 400, (6, 0, 0, 0))
            for meio in (depois, igual):
                self.conferir(inicio + [(200, meio), (300, depois)], 400, (2, 4, 0, 0))
            confirmada = [(t, antes) for t in (0, 100, 200)] + [(300, par(573, 627, *empate)), (400, igual)]
            self.conferir(confirmada + [(500, depois), (600, depois)], 700, (8, 4, 0, 0))
            self.conferir(confirmada + [(500, antes), (600, antes)], 700, (12, 0, 0, 0))
            self.conferir([(0, antes), (100, antes), (200, igual), (300, depois)], 400, (2, 4, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[2]["pessoas"]], ["ambiguo"] * 2)
            # Também há contradição visível se o próximo passo só tiver pares únicos.
            serie = [(0, antes), (100, antes), (200, igual), (300, par(573, 627, *inversa))]
            self.conferir(serie, 400, (4, 2, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[2]["pessoas"]], ["ambiguo"] * 2)

    def test_ordem_em_empates_sucessivos_independe_da_orientacao_horizontal(self):
        for ultimo in (101, 99):
            serie = []
            for i, dx in enumerate((-2, 2, -2, 2, -2)):
                altura = (101, 100, 100, 100, ultimo)[i]
                serie.append((i * 100, [pessoa(700 + dx, 310, 100, 32), pessoa(700 - dx, 356, altura, 37)]))
            self.conferir(serie, 500, (6, 2, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[1]["pessoas"]], ["ambiguo"] * 2)

    def conferir_interrupcao(self, quadros, tempos=(0, 100, 200, 300), hz=10):
        inicio, antes, meio, depois = quadros
        _, _, corte, ultimo = tempos
        fim = 4000 // hz
        comum = None
        for evento in ("repouso", "troca", "substituicao"):
            with self.subTest(evento=evento):
                serie = historia(antes, meio, depois, evento, tempos, inicio=inicio)
                entrada = [(t, sorted((p for p in q if p is not None), key=lambda p: p["caixa"])) for t, q in serie]
                self.conferir(serie, fim, (2, 3 if evento == "substituicao" else 4, 0, 0), hz)
                observado = entrada, self.amostras, self.rastros, self.mesa
                if comum is None:
                    comum = observado
                self.assertEqual(observado, comum)
                self.assertEqual([[(p["rastro_id"], p["vinculo"]) for p in a["pessoas"]] for a in self.amostras],
                                 [[("r1", "novo"), ("r2", "novo")], [("r1", "continuo"), ("r2", "continuo")],
                                  [("r3", "ambiguo"), ("r4", "ambiguo")], [("r5", "ambiguo"), ("r6", "ambiguo")]])
                self.assertEqual([(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in self.mesa],
                                 [("r2", 0, corte), ("r4", corte, ultimo), ("r6", ultimo, fim)])
                self.assertEqual(self.por_rastro, {"r2": corte / 1000, "r4": (ultimo - corte) / 1000,
                                                  "r6": (fim - ultimo) / 1000})

    def test_empate_interrompe_mesmo_quando_a_ordem_volta_com_apoio_forte(self):
        for eixo, sentido, passo in product(("altura", "largura"), (1, -1), (0, 3)):
            with self.subTest(eixo=eixo, sentido=sentido, passo=passo):
                quadros = []
                for i in range(4):
                    a = (575 if sentido == 1 else 625) + sentido * passo * i
                    b = a + sentido * 40
                    if eixo == "altura":
                        quadros.append(par(a, b, 32, 36, 100, 100 if i == 2 else 102))
                    else:
                        quadros.append(par(a, b, 32, 32 if i == 2 else 33, 100, 114))
                self.conferir_interrupcao(quadros)

    def test_empate_depois_de_pares_unicos_interrompe_a_disputa_dos_mesmos_ids(self):
        for normal, igual in (((32, 36, 100, 102), (32, 36, 100, 100)),
                              ((32, 33, 100, 114), (32, 32, 100, 114))):
            inicio = par(573, 627, *normal)
            empate = par(576, 624, *igual)
            self.conferir_interrupcao([inicio, empate, empate, par(576, 624, *normal)])

    def test_ordem_antes_do_empate_nao_atravessa_outra_dupla_confirmada(self):
        ab, unicos, ac = (653, 701, 596), (650, 704, 596), (647, 704, 599)
        for meio, n in ((ac, 30), (unicos, 26)):
            xs = [ab] * 3 + [unicos] + [meio] * 3 + [unicos] + [ab] * 3
            serie = [(i * 100, [pessoa(a, 350, 101 if i < 3 or i == 10 else 100, 26),
                                pessoa(b, 350, 100, 38), pessoa(c, 350, 100, 40)])
                     for i, (a, b, c) in enumerate(xs)]
            self.conferir(serie, 1100, (n, 30 - n, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[9]["pessoas"]],
                             ["continuo"] * 3 if meio == ac else ["continuo", "ambiguo", "ambiguo"])

    def test_inversao_na_borda_do_raio_separa_visitas_nas_tres_historias(self):
        for d in (49, 49.0001, 49.5, 50, 50.0001):
            antes, empate, depois = [par(575, 575 + d, 32, 36, 100, h) for h in (102, 100, 98)]
            for evento in ("troca", "substituicao", "repouso"):
                with self.subTest(d=d, evento=evento):
                    serie = historia(antes, empate, depois, evento)
                    if d > 50:  # Pares únicos desde o início, limite preexistente.
                        esperados = {"troca": (4, 0, 2, 2), "substituicao": (5, 0, 1, 0), "repouso": (6, 0, 0, 0)}
                        self.conferir(serie, 400, esperados[evento])
                        self.assertEqual(self.por_rastro, {"r2": 0.4})
                        continue
                    self.conferir(serie, 400, (2, 3 if evento == "substituicao" else 4, 0, 0))
                    self.assertEqual([[(p["rastro_id"], p["vinculo"]) for p in a["pessoas"]] for a in self.amostras],
                                     [[("r1", "novo"), ("r2", "novo")], [("r1", "continuo"), ("r2", "continuo")],
                                      [("r3", "ambiguo"), ("r4", "ambiguo")], [("r5", "ambiguo"), ("r6", "ambiguo")]])
                    self.assertEqual([(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in self.mesa],
                                     [("r2", 0, 200), ("r4", 200, 300), ("r6", 300, 400)])
                    self.assertEqual(self.por_rastro, {"r2": 0.2, "r4": 0.1, "r6": 0.1})

    def test_veto_com_quatro_tres_ou_duas_opcoes_nos_dois_sentidos(self):
        eixos = (
            ((32, 33, 100, 114), (32, 32, 100, 114), (33, 32, 100, 114)),
            ((32, 36, 100, 102), (32, 36, 100, 100), (32, 36, 100, 98)),
        )
        finais = ((4, 0, 0), (3, 3, 0), (2, 3, 3))
        for medidas, sentido, final, empatar, inverter in product(eixos, (1, -1), finais, (True, False), (True, False)):
            normal, igual, inversa = medidas
            opcoes, dx, dy = final
            with self.subTest(normal=normal, sentido=sentido, opcoes=opcoes, empate=empatar, inversao=inverter):
                a, b = 600 - 24 * sentido, 600 + 24 * sentido
                antes = par(a, b, *normal)
                meio = par(a, b, *igual) if empatar else antes
                depois = par(a - dx * sentido, b + dy * sentido, *(inversa if inverter else normal))
                serie = historia(antes, meio, depois, "troca" if inverter else "repouso")
                continua = not empatar and not inverter
                apoio = opcoes == 4 and continua
                # O último passo também pode formar dois pares únicos.
                n = 2 + 2 * continua + 2 * (apoio or opcoes == 2)
                self.conferir(serie, 400, (n, 6 - n, 0, 0))
                motivo = "continuo" if continua else "ambiguo"
                self.assertEqual([p["vinculo"] for p in self.amostras[2]["pessoas"]], [motivo] * 2)
                curta = [(t - 100, q) for t, q in serie[1:]]
                n = 4 if apoio else (2 if opcoes == 2 else 0)
                self.conferir(curta, 300, (n, 4 - n, 0, 0))

    def test_veto_depois_de_150_ms_mas_sem_atravessar_lacuna(self):
        antes, empate = [par(575, 623, 32, 36, 100, h) for h in (102, 100)]
        for t, altura, empatar in product((400, 401, 435, 438), (98, 102), (True, False)):
            with self.subTest(t=t, altura=altura, empate=empatar):
                lacuna = t == 438
                inversao_visivel = altura == 98 and not lacuna
                apoio = t == 400 and altura == 102 and not empatar
                depois = par(575, 623, 32, 36, 100, altura)
                evento = "troca" if inversao_visivel else "repouso"
                serie = historia(antes, empate if empatar else antes, depois, evento, (0, 125, 250, t))
                n = 6 if apoio else (2 if empatar or inversao_visivel else 4)
                self.conferir(serie, 500, (n, 6 - n, 0, 0), hz=8, lacunas=(250,) if lacuna else ())
                if lacuna:
                    self.assertEqual([p["vinculo"] for p in self.amostras[3]["pessoas"]], ["novo"] * 2)
                    self.assertEqual([(v["inicio_pts"], v["fim_pts"]) for v in self.mesa], [(0, 250), (438, 500)])
                curta = [(pts - 125, q) for pts, q in serie[1:]]
                n = 4 if apoio else 0
                self.conferir(curta, 375, (n, 4 - n, 0, 0), hz=8, lacunas=(125,) if lacuna else ())

    def test_veto_quando_o_movimento_ou_a_separacao_impedem_apoio(self):
        for a, b, x, y in ((575, 615, 575, 621), (585, 619, 588, 616)):
            antes, empate = [par(a, b, 32, 36, 100, h) for h in (102, 100)]
            for h, empatar in product((98, 102), (True, False)):
                with self.subTest(x=x, y=y, altura=h, empate=empatar):
                    depois = par(x, y, 32, 36, 100, h)
                    serie = historia(antes, empate if empatar else antes, depois, "troca" if h == 98 else "repouso")
                    self.conferir(serie, 400, (2, 4, 0, 0) if empatar or h == 98 else (4, 2, 0, 0))
                    self.conferir([(t - 100, q) for t, q in serie[1:]], 300, (0, 4, 0, 0))

    def test_tamanho_na_disputa_seguinte_veta_mesmo_acima_do_limite_de_movimento(self):
        antes = par(575, 615, 32, 36)
        for x in (620, 620.0001, 621, 626):
            for larguras in ((33, 35), (32, 50)):
                with self.subTest(x=x, larguras=larguras):
                    self.conferir_interrupcao([antes] * 3 + [par(575, x, *larguras)])
            # Larguras estáveis. Com mais de 5 px, só o último passo perde o vínculo.
            serie = historia(antes, antes, par(575, x, 32, 36), "repouso")
            self.conferir(serie, 400, (6, 0, 0, 0) if x == 620 else (4, 2, 0, 0))
            self.assertEqual(self.por_rastro, {"r2": 0.4} if x == 620 else {"r2": 0.3, "r4": 0.1})

    def test_veto_de_tamanho_respeita_cobertura_e_independe_do_passo_de_apoio(self):
        antes = par(575, 615, 32, 36)
        for t, larguras in product((400, 401, 438), ((33, 35), (32, 50), (32, 36))):
            with self.subTest(t=t, larguras=larguras):
                tempos = (0, 125, 250, t)
                depois = par(575, 615, *larguras)
                serie = historia(antes, antes, depois, "repouso", tempos)
                if t == 438:
                    self.conferir(serie, 500, (4, 2, 0, 0), hz=8, lacunas=(250,))
                    self.assertEqual(self.por_rastro, {"r2": 0.25, "r4": 0.062})
                elif larguras == (32, 36):
                    self.conferir(serie, 500, (6, 0, 0, 0) if t == 400 else (4, 2, 0, 0), hz=8)
                else:
                    self.conferir_interrupcao([antes] * 3 + [depois], tempos, hz=8)

    def test_veto_de_tamanho_exige_disputa_e_continuacao_inequivoca(self):
        antes = par(575, 615, 32, 36)
        for larguras in ((33, 35), (32, 50)):
            # Dois pares únicos não estão em disputa. A inversão ainda veta.
            unicos = par(564, 626, *larguras)
            self.conferir(historia(antes, antes, unicos, "repouso"), 400, (6, 0, 0, 0))
            self.assertEqual(self.por_rastro, {"r2": 0.4})
            inversa = par(564, 626, *larguras[::-1])
            self.conferir(historia(antes, antes, inversa, "troca"), 400, (4, 2, 0, 0))
            self.assertEqual(self.por_rastro, {"r2": 0.2, "r4": 0.2})
            terceiro = par(575, 621, *larguras) + [pessoa(660, 350, 100, 22)]
            equidistante = [pessoa(575, 350, 100, larguras[0]), pessoa(595, 375, 100, larguras[1])]
            for fim in (terceiro, equidistante):
                self.conferir(historia(antes, antes, fim, "repouso"), 400, (4, 2, 0, 0))
                self.assertEqual(self.por_rastro["r2"], 0.3)

    def test_empate_de_ordem_conhecida_interrompe_antes_da_lacuna_ou_do_avanco(self):
        for hz, b, x, h, tempos in ((8, 623, 623, 98, (0, 125, 250, 438)), (10, 615, 621, 102, (0, 100, 200, 300))):
            antes, empate = [par(575, b, 32, 36, 100, altura) for altura in (102, 100)]
            depois = par(575, x, 32, 36, 100, h)
            for evento in ("repouso", "troca", "substituicao"):
                with self.subTest(hz=hz, evento=evento):
                    serie = historia(antes, empate, depois, evento, tempos)
                    metricas = (2, 3 if evento == "substituicao" else 4, 0, 0)
                    self.conferir(serie, 4000 // hz, metricas, hz, lacunas=(250,) if hz == 8 else ())
                    self.assertEqual([(p["rastro_id"], p["vinculo"]) for p in self.amostras[2]["pessoas"]],
                                     [("r3", "ambiguo"), ("r4", "ambiguo")])
                    visitas = [(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in self.mesa]
                    if hz == 8:
                        self.assertEqual(visitas, [("r2", 0, 250), ("r6", 438, 500)])
                        self.assertEqual(self.por_rastro, {"r2": 0.25, "r6": 0.062})
                    else:
                        self.assertEqual(visitas, [("r2", 0, 200), ("r4", 200, 300), ("r6", 300, 400)])
                        self.assertEqual(self.por_rastro, {"r2": 0.2, "r4": 0.1, "r6": 0.1})

    def test_continuacao_indeterminada_nao_veta_nem_confirma(self):
        antes, empate, inversa = [par(575, 615, 32, 36, 100, h) for h in (102, 100, 98)]
        for meio, n in ((empate, 2), (antes, 4)):
            inicio = [(0, antes), (100, antes), (200, meio)]
            self.conferir(inicio, 300, (n, 4 - n, 0, 0))
            for fim in ([pessoa(575, 350, 100, 32), pessoa(595, 375, 98, 36)],
                        inversa + [pessoa(655, 350, 100, 22)], inversa[:1], []):
                quebras = min(2, len(fim))
                self.conferir(inicio + [(300, fim)], 400, (n, 4 - n + quebras, 0, 0))
                self.conferir([(0, antes), (100, meio), (200, fim)], 300, (0, 2 + quebras, 0, 0))

    def test_terceiro_retomavel_impede_usar_a_inversao_para_vetar(self):
        antes, empate = [par(575, 615, 32, 36, 100, h) for h in (102, 100)]
        depois = par(575, 621, 32, 36, 100, 98)
        # A última caixa está a 19 ou 20 px do terceiro. A retomada alcança 19,6 px.
        for meio, x, n in ((empate, 640, 2), (empate, 641, 2), (antes, 640, 4), (antes, 641, 2)):
            serie = [(0, [None, None, pessoa(x, 350, 100, 24)]), (100, []),
                     (200, antes), (300, antes), (400, meio), (500, depois)]
            self.conferir(serie, 600, (n, 6 - n, 0, 0))

    def test_corte_na_leitura_seguinte_nao_veta_a_dupla(self):
        antes, empate = [par(944, 980, 32, 36, 100, h) for h in (102, 100)]
        depois = par(944, 982, 32, 36, 100, 98)
        for meio, n in ((empate, 2), (antes, 4)):
            self.conferir(historia(antes, meio, depois, "repouso"), 400, (n, 5 - n, 0, 0))
            self.assertEqual(self.amostras[-1]["pessoas"][1]["vinculo"], "posicao_incerta")

    def test_substituicao_e_cruzamento_com_ordem_preservada_interrompem_os_dois_ids(self):
        inicio = par(586, 625, 40, 36)
        fim = [inicio[0], None, pessoa(624, 350, 100, 16)]
        self.conferir([(0, inicio), (100, inicio), (200, fim)], 300, (0, 3, 0, 0))
        self.assertEqual(self.por_rastro, {"r2": 0.1, "r4": 0.1, "r6": 0.1})
        serie = [(0, par(583, 623, 26, 40)), (100, par(586, 620, 30, 38)), (200, par(623, 583, 42, 34))]
        self.conferir(serie, 300, (0, 4, 0, 0))

    def test_limites_de_deslocamento_e_da_alternativa_cruzada(self):
        # Com 100 px de altura, o primeiro caso anda 5 px e a alternativa está a 30 px.
        for passo, distancia, validos in ((5, 35, 4), (6, 36, 0), (5, 34, 0)):
            for gerar, n in ((caixas, 0), (par, validos)):
                serie = [(100 * i, gerar(700 + i * passo, 700 + distancia + i * passo)) for i in range(3)]
                self.conferir(serie, 300, (n, 4 - n, 0, 0))

    def conferir_trechos_da_dupla(self, limites, *ids_na_mesa):
        visitas = []
        for i, (inicio, fim) in enumerate(pairwise(limites)):
            visitas.extend((f"r{2 * i + n}", inicio, fim) for n in ids_na_mesa)
            for a in self.amostras:
                if inicio <= a["pts"] < fim:
                    motivo = "novo" if inicio == 0 else "ambiguo"
                    if a["pts"] > inicio:
                        motivo = "continuo"
                    self.assertEqual([(p["rastro_id"], p["vinculo"]) for p in a["pessoas"]],
                                     [(f"r{2 * i + n}", motivo) for n in (1, 2)])
        self.assertEqual([(v["rastro_id"], v["inicio_pts"], v["fim_pts"]) for v in self.mesa], visitas)
        self.assertEqual(self.por_rastro, {r: (fim - inicio) / 1000 for r, inicio, fim in visitas})

    def conferir_historias_de_distancia(self, antes, depois, passo, continua, ids_na_mesa, **opcoes):
        comum = None
        for evento, fim, ligadas in (("mesmas", depois, (4, 0, 0, 0)),
                                     ("troca", depois[::-1], (2, 0, 2, 2)),
                                     ("substituicao", [depois[0], None, depois[1]], (3, 0, 1, 0))):
            with self.subTest(evento=evento):
                serie = [(i * 100, antes if i < passo else fim) for i in range(3)]
                quebras = 3 if evento == "substituicao" else 4
                self.conferir(serie, 300, ligadas if continua else (0, quebras, 0, 0), **opcoes)
                self.conferir_trechos_da_dupla((0, 300) if continua else (0, 100, 200, 300), *ids_na_mesa)
                if comum is None:
                    comum = self.amostras
                self.assertEqual(self.amostras, comum)

    def test_distancia_estrita_no_passo_atual_e_no_apoio_seguinte(self):
        # Em x = 599, o novo ponto está a 15 px das duas origens.
        for passo, sentido, x in product((1, 2), (1, -1), (598.9999, 599, 599.0001)):
            antes = escalas_distintas(590, 350, sentido)
            depois = escalas_distintas(x, 362, sentido)
            with self.subTest(passo=passo, sentido=sentido, x=x):
                self.conferir_historias_de_distancia(antes, depois, passo, x < 599, (2,) if sentido == 1 else (1,))

    def test_distancia_indeterminada_nao_veta_passo_com_apoio_anterior(self):
        larguras = (((88, 16), (94, 16)), ((32, 33), (33, 32)), ((88, 16), (88, 16)))
        for sentido, x, t, (antes, depois) in product((1, -1), (598.9999, 599, 599.0001), (400, 401), larguras):
            with self.subTest(sentido=sentido, x=x, t=t, larguras=(antes, depois)):
                a = escalas_distintas(590, 350, sentido, antes)
                b = escalas_distintas(x, 362, sentido, depois)
                if x < 599 and antes != depois:
                    limites = (0, 250, t, 500)
                elif x < 599 and t == 400:
                    limites = (0, 500)
                else:
                    limites = (0, t, 500)
                quebras = 2 * (len(limites) - 2)
                self.conferir([(0, a), (125, a), (250, a), (t, b)], 500, (6 - quebras, quebras, 0, 0), hz=8)
                # No espelho, a caixa larga de 88 px começa antes da menor na ordem das caixas.
                self.conferir_trechos_da_dupla(limites, 1 if sentido == -1 and antes[0] == 88 else 2)

    def test_distancia_estrita_com_origens_verticais_e_percurso_inverso(self):
        a = [pessoa(620, 375, 370, 18), pessoa(620, 397, 56, 28)]
        # Em y = 386 há empate. Um desvio de 1e-12 px ainda está na precisão de ate_px.
        for y, n in ((385.9999, 4), (386 - 1e-12, 0), (386, 0), (386.0001, 0)):
            b = [pessoa(634, y, 370, 18), a[1]]
            for inicio, fim in ((a, b), (b, a)):
                with self.subTest(y=y, volta=inicio is b):
                    self.conferir([(0, inicio), (100, inicio), (200, fim)], 300, (n, 4 - n, 0, 0))
                    self.conferir_trechos_da_dupla((0, 300) if n else (0, 100, 200, 300), 1, 2)

    def conferir_ponto_medio(self, antes, depois):
        (x, y), (outro_x, outro_y) = (p["posicao"] for p in antes)
        meio = depois[0]["posicao"][0]
        self.assertEqual(y, outro_y)
        self.assertEqual(meio - x, outro_x - meio)

    def test_subpixel_nos_dois_passos_e_sentidos_preserva_o_percurso_publicado(self):
        for x, espelho, volta, passo in product((642.9999, 643, 643.0001), (False, True), (False, True), (1, 2)):
            with self.subTest(x=x, espelho=espelho, volta=volta, passo=passo):
                a, b, _ = dupla_subpixel(x, espelho)
                if x == 643:
                    self.conferir_ponto_medio(a, b)
                inicio, fim = (b, a) if volta else (a, b)
                self.conferir_historias_de_distancia(inicio, fim, passo, x < 643, () if espelho else (1, 2))
                if x < 643:
                    # O percurso e o movimento continuam medidos pelas posições absolutas em pixels.
                    pontos = [(p["posicao"][0] * 1000, p["posicao"][1] * 500) for p in (a[0], b[0])]
                    self.assertEqual(self.rastros[0]["deslocamento_px"], dist(*pontos))
                    if not espelho:
                        self.assertEqual(self.mesa[0]["movimento"][0]["afastamento_maximo_px"], dist(*pontos))

    def test_subpixel_no_veto_de_tamanho_com_apoio_anterior(self):
        for x, espelho, t in product((642.9999, 643, 643.0001), (False, True), (400, 401)):
            with self.subTest(x=x, espelho=espelho, t=t):
                a, _, c = dupla_subpixel(x, espelho)
                if x == 643:
                    self.conferir_ponto_medio(a, c)
                self.conferir([(0, a), (125, a), (250, a), (t, c)], 500,
                              (2, 4, 0, 0) if x < 643 else (4, 2, 0, 0), hz=8)
                limites = (0, 250, t, 500) if x < 643 else (0, t, 500)
                ids_na_mesa = () if espelho else (1, 2)
                self.conferir_trechos_da_dupla(limites, *ids_na_mesa)

    def test_subpixel_vertical_com_cruzada_horizontal_usa_a_escala_de_cada_eixo(self):
        # No empate, a direta vertical e a cruzada horizontal medem 1000/8192 px.
        d = 1000 / 8192
        for sentido, dy in product((1, -1), (-0.0001, 0, 0.0001)):
            with self.subTest(sentido=sentido, dy=dy):
                a = [pessoa(625, 343.75 - sentido * d, 3, 4 * d), pessoa(625 + d, 343.75, 0.38, d)]
                b = [pessoa(625, 343.75 + sentido * dy, 3, 4 * d), a[1]]
                self.conferir([(0, a), (100, a), (200, b)], 300, (4, 0, 0, 0) if dy < 0 else (0, 4, 0, 0))
                self.conferir_trechos_da_dupla((0, 300) if dy < 0 else (0, 100, 200, 300), 1, 2)

    @unittest.skipUnless(find_spec("numpy"), "Simulação do detector requer NumPy")
    def test_subpixel_no_tensor_com_recorte_em_quadro_nao_quadrado(self):
        import numpy as np
        from test_yolox import incluir, previsao

        def detectar(mover, largura):
            tensor = previsao()
            i = incluir(tensor, 177.328125 + 4 * mover, 320, largura, 160, 32)
            # Compense o raio decodificado para alinhar os pés na origem.
            raio = 16 * np.exp(float(tensor[0, i, 3]))
            tensor[0, i, 1] = (80 + 2.71 * mover - raio) / 32
            incluir(tensor, 185.328125, 392, 16, 16, 16)
            return decodificar_recorte(tensor, 91)

        a, opcoes = detectar(0, 32)
        b, _ = detectar(1, 32)
        c, _ = detectar(1, 64)
        self.conferir_ponto_medio(a, b)
        self.conferir_ponto_medio(a, c)
        self.conferir_historias_de_distancia(a, b, 2, False, (1, 2), **opcoes)
        for t in (400, 401):
            with self.subTest(t=t):
                self.conferir([(0, a), (125, a), (250, a), (t, c)], 500, (4, 2, 0, 0), hz=8, **opcoes)
                self.conferir_trechos_da_dupla((0, t, 500), 1, 2)

    def conferir_veto_no_raio(self, a, b, *, fora=False, espelho=False, **opcoes):
        self.conferir_ponto_medio(a, b)
        ultimo = vinculos("ambiguo", 3, 4)
        if fora:
            # Nenhuma origem alcança o ponto médio. Só a caixa fixa segue em disputa.
            ultimo = [("r3", "ambiguo"), ("r4", "novo")] if espelho else [("r3", "novo"), ("r4", "ambiguo")]
        for t in (400, 401):
            with self.subTest(t=t):
                self.conferir([(0, a), (125, a), (250, a), (t, b)], 500, (4, 2, 0, 0), hz=8, **opcoes)
                self.conferir_vinculos(vinculos("novo", 1, 2), vinculos("continuo", 1, 2),
                                       vinculos("continuo", 1, 2), ultimo)

    def test_empate_no_raio_nao_veta_a_dupla_confirmada(self):
        for altura, espelho in product((0.129999, 0.13, 0.130001), (False, True)):
            with self.subTest(altura=altura, espelho=espelho):
                a = [caixa_subpixel(642.935, 350, 0.27, 0.13, espelho),
                     caixa_subpixel(643.065, 350, 0.27, 0.065, espelho)]
                b = [caixa_subpixel(643, 350, altura, 0.13, espelho), a[1]]
                self.conferir_veto_no_raio(a, b, fora=altura < 0.13, espelho=espelho)

    def conferir_terceiro_no_raio(self, u, v, w, concorre, espelho=False, **opcoes):
        comuns = None
        for evento, fim, ligadas in (("mesmas", [u, v], (4, 0, 0, 0)),
                                     ("troca", [v, u], (2, 0, 2, 2)),
                                     ("substituicao", [u, None, v], (3, 0, 1, 1))):
            with self.subTest(evento=evento):
                # Na substituição, quem estava em w passa a ocupar v.
                serie = [(0, [u, v, w]), (100, fim), (200, fim)]
                self.conferir(serie, 300, (0, 4, 0, 0) if concorre else ligadas, **opcoes)
                if concorre:
                    self.conferir_vinculos(vinculos("novo", 1, 2, 3), vinculos("ambiguo", 4, 5),
                                           vinculos("ambiguo", 6, 7))
                else:
                    dupla = vinculos("continuo", 2, 3) if espelho else vinculos("continuo", 1, 2)
                    self.conferir_vinculos(vinculos("novo", 1, 2, 3), dupla, dupla)
                if comuns is None:
                    comuns = self.amostras
                self.assertEqual(self.amostras, comuns)
        with self.subTest(unico=True):
            self.conferir([(0, [w]), (100, [v]), (200, [v])], 300, (2, 0, 0, 0) if concorre else (1, 1, 0, 0),
                          **opcoes)
            if concorre:
                self.conferir_vinculos(vinculos("novo", 1), vinculos("continuo", 1), vinculos("continuo", 1))
            else:
                self.conferir_vinculos(vinculos("novo", 1), vinculos("novo", 2), vinculos("continuo", 2))

    def test_raio_inclusivo_para_terceiro_e_par_unico(self):
        for altura, espelho in product((0.129999, 0.13, 0.130001), (False, True)):
            u = caixa_subpixel(642.89, 350, 0.27, 0.065, espelho)
            v = caixa_subpixel(643, 350, 0.27, 0.13, espelho)
            w = caixa_subpixel(643.065, 350, altura, 0.04, espelho)
            with self.subTest(altura=altura, espelho=espelho):
                if altura == 0.13:
                    self.assertEqual(abs(w["posicao"][0] - v["posicao"][0]) * 1000, w["altura"] * 250)
                self.conferir_terceiro_no_raio(u, v, w, concorre=altura >= 0.13, espelho=espelho)

    def test_raio_de_retomada_no_apoio_e_no_par_unico(self):
        terceiro = pessoa(684.06, 350, 0.3, 0.06)
        a = [pessoa(683.856, 350, 0.36, 0.06), pessoa(683.994, 350, 0.36, 0.12)]
        b = [a[0], pessoa(684, 350, 0.36, 0.12)]
        vazios = [(t, []) for t in range(100, 600, 100)]
        for t in (600, 601):
            with self.subTest(t=t, apoio=True):
                serie = [(0, [None, None, terceiro])] + vazios[:3] + [(400, a), (500, a), (t, b)]
                self.conferir(serie, 700, (0, 4, 0, 0) if t == 600 else (4, 0, 0, 0))
                if t == 600:
                    self.conferir_vinculos(vinculos("novo", 1), vinculos("novo", 2, 3),
                                           vinculos("ambiguo", 4, 5), vinculos("ambiguo", 6, 7))
                else:
                    self.conferir_vinculos(vinculos("novo", 1), vinculos("novo", 2, 3),
                                           vinculos("continuo", 2, 3), vinculos("continuo", 2, 3))
            with self.subTest(t=t, unico=True):
                serie = [(0, [terceiro])] + vazios + [(t, [b[1]])]
                self.conferir(serie, 700, (1, 0, 0, 0) if t == 600 else (0, 1, 0, 0))
                retorno = vinculos("retomado", 1) if t == 600 else vinculos("novo", 2)
                self.conferir_vinculos(vinculos("novo", 1), retorno)
                self.assertTrue(all(r["deslocamento_px"] is None for r in self.rastros))
                antes, depois = self.mesa
                self.assertEqual((antes["limite_fim"], depois["limite_inicio"]), ("lacuna", "lacuna"))

    @unittest.skipUnless(find_spec("numpy"), "Simulação do detector requer NumPy")
    def test_raio_avanco_e_separacao_no_tensor(self):
        import numpy as np
        from test_yolox import incluir, previsao

        def detectar(lado, *caixas):
            tensor = previsao()
            for caixa in caixas:
                incluir(tensor, *caixa)
            return decodificar_recorte(tensor, lado)

        def origem(x, distancia):
            # Compense na origem o arredondamento do deslocamento no tensor.
            return x + (float(np.float32(distancia)) - distancia)

        for lado, x in ((54, 318.25), (19, 314.5)):
            with self.subTest(lado=lado):
                fixa = (x + 8, 304, 8, 32, 32)
                a, op = detectar(lado, (x - 8, 304, 12, 32, 32), fixa)
                b, _ = detectar(lado, (x, 312, 12, 16, 16), fixa)
                self.conferir_veto_no_raio(a, b, **op)
        trio, op = detectar(37, (308.25, 304, 12, 32, 32), (320.25, 304, 6, 32, 32), (328.25, 312, 3, 16, 16))
        self.conferir_terceiro_no_raio(*trio, concorre=True, **op)

        # Deslocar ora a primeira, ora a segunda caixa na ordem geométrica.
        for (lado, x, continua), dx in product(((170, 480, False), (169, 160, True)), (-6, 7)):
            with self.subTest(lado=lado, dx=dx):
                fixa = (x + dx, 312, 3, 16, 16)
                a, op = detectar(lado, (origem(x, 1.6), 304, 6, 32, 32), fixa)
                b, _ = detectar(lado, (x + 1.6, 304, 6, 32, 32), fixa)
                self.conferir_historias_de_distancia(a, b, 2, continua, (1, 2), **op)
        for lado, x, continua in ((51, 448, False), (85, 128, True)):
            with self.subTest(lado=lado):
                a, op = detectar(lado, (origem(x, 4.8), 304, 6, 32, 32), (x + 4.8, 312, 3, 16, 16))
                self.conferir_historias_de_distancia(a, a, 2, continua, (1, 2), **op)

    def test_deslocamento_de_cada_integrante_nos_dois_sentidos(self):
        for indice in (0, 1):
            for sentido in (-1, 1):
                for passo, n in ((5, 4), (5.0001, 0), (11, 0)):
                    xs = [700, 737]
                    xs[indice] += sentido * passo
                    with self.subTest(indice=indice, xs=xs):
                        serie = [(0, par(700, 737)), (100, par(700, 737)), (200, par(*xs))]
                        self.conferir(serie, 300, (n, 4 - n, 0, 0))

    def test_dois_passos_pelos_pts_inclusive_150_ms_sem_depender_de_hz(self):
        # A 8 Hz o limite de cobertura é 187,5 ms. Um passo de 151 ms ainda tem duração.
        for tempos, validos in (((0, 150, 260), 4), ((0, 130, 280), 4),
                                 ((0, 151, 260), 0), ((0, 130, 281), 0)):
            with self.subTest(tempos=tempos):
                for gerar, n in ((caixas, 0), (par, validos)):
                    serie = [(t, gerar(700, 737)) for t in tempos]
                    self.conferir(serie, 375, (n, 4 - n, 0, 0), hz=8)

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
        self.conferir(paradas, 300, (0, 4, 0, 0))
        self.conferir(troca, 300, (0, 4, 0, 0))

    def test_inversao_de_largura_ou_altura_veta_a_dupla_sem_atribuir_o_par_oposto(self):
        for altura, largura in ((100, 48), (100, 33), (120, 32)):
            for troca in (100, 200, 300):
                with self.subTest(altura=altura, largura=largura, troca=troca):
                    duracao = max(300, troca + 100)
                    serie = []
                    for t in range(0, duracao, 100):
                        x, y = (700, 737) if t < troca else (737, 700)
                        serie.append((t, [pessoa(x, 350, 100, 32), pessoa(y, 350, altura, largura)]))
                    ligacoes = 2 if troca == 300 and largura != 33 else 0
                    self.conferir(serie, duracao, (ligacoes, 2 * len(serie) - 2 - ligacoes, 0, 0))

    def test_empate_no_meio_nao_esconde_inversao_nas_pontas(self):
        for h, l in ((100, 48), (120, 32)):
            antes = [pessoa(700, 350, 100, 32), pessoa(737, 350, h, l)]
            empate = [pessoa(x, 350, (100 + h) / 2, (32 + l) / 2) for x in (700, 737)]
            depois = [pessoa(737, 350, 100, 32), pessoa(700, 350, h, l)]
            self.conferir([(0, antes), (100, empate), (200, depois)], 300, (0, 4, 0, 0))
            self.conferir([(0, antes), (100, antes), (200, empate), (300, depois)], 400, (0, 6, 0, 0))
            for n in (2, 7):
                serie = [(0, antes)] + [(100 * i, empate) for i in range(1, n + 1)]
                fim = 100 * (n + 1)
                for ultimo in (depois, antes):
                    self.conferir(serie + [(fim, ultimo)], fim + 100, (0, 2 * n + 2, 0, 0))

    def test_mesmas_caixas_com_troca_em_instantes_diferentes_do_empate(self):
        for n in (2, 3, 7):
            quadros = [par(700, 737, 32, 48)] + [par(700, 737, 40, 40)] * n + [par(700, 737, 48, 32)]
            for troca in range(1, len(quadros)):
                serie = [(100 * i, q if i < troca else q[::-1]) for i, q in enumerate(quadros)]
                self.conferir(serie, 100 * len(serie), (0, 2 * n + 2, 0, 0))

    def test_ordenacao_horizontal_muda_sem_inverter_as_dimensoes_da_dupla_vertical(self):
        serie = [(100 * i, [pessoa(700 + dx, 330, 100, 32), pessoa(700 - dx, 370, 100, 33)])
                 for i, dx in enumerate((-1, 1, -1, 1, -1))]
        self.conferir(serie, 500, (0, 8, 0, 0))
        serie = [(100 * i, [pessoa(700 + dx, 330, 100, 32), pessoa(700 - dx, 370, 100, 36)])
                 for i, dx in enumerate((-1.5, 1.5, -1.5, 1.5, -1.5))]
        self.conferir(serie, 500, (8, 0, 0, 0))

    def test_reinicio_da_dupla_descarta_a_ordem_apos_lacuna_retomada_e_corte(self):
        for largura, n in ((32, 0), (24, 8)):
            inicio = [(t, par(945, 982, largura, 33)) for t in (0, 100, 200)]
            fim = [(t, par(945, 982, 33, largura)) for t in (400, 500, 600)]
            self.conferir(inicio + fim, 700, (n, 10 - n, 0, 0), lacunas=(200,))
            self.conferir(inicio + [(300, [])] + fim, 700, (n + 2, 8 - n, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[4]["pessoas"]], ["retomado"] * 2)
            self.conferir(inicio + [(300, caixas(945, 984))] + fim, 700, (n, 11 - n, 0, 0))

    def test_oscilacao_sem_troca_nao_basta_para_distinguir_as_caixas(self):
        for x, delta, altura, validos in ((737, 1, 100, 0), (737, 1e-12, 100, 0), (880, 1, 100, 8),
                                         (737, 1, 115, 0), (737, 1e-12, 115, 8)):
            serie = [(100 * i, par(700, x, 32 + delta * (i % 2), 32 + delta * (1 - i % 2), hb=altura))
                     for i in range(5)]
            self.conferir(serie, 500, (validos, 8 - validos, 0, 0))

    def test_aproximacao_cruzamento_e_uma_caixa_disputada(self):
        for hz in (2, 10):
            passo = 1000 // hz
            for posicoes in ([(700, 737), (710, 727), (727, 710), (737, 700)],
                             [(700, 737), (700,), (700, 737)]):
                for gerar in (caixas, distintas):
                    with self.subTest(hz=hz, posicoes=posicoes, gerar=gerar.__name__):
                        serie = [(i * passo, gerar(*xs)) for i, xs in enumerate(posicoes)]
                        self.conferir(serie, len(serie) * passo, (0, sum(map(len, posicoes)) - 2, 0, 0), hz)

    def test_um_par_forte_nao_basta_nem_sobra_ligacao_por_eliminacao(self):
        for gerar in (caixas, distintas):
            for xs in ((700, 748), (700, 752), (705, 732), (700, 737, 772)):
                with self.subTest(xs=xs, gerar=gerar.__name__):
                    serie = [(0, gerar(700, 737)), (100, gerar(700, 737)), (200, gerar(*xs))]
                    self.conferir(serie, 300, (0, 4, 0, 0))
            serie = [(0, gerar(700, 737, 772)), (100, gerar(700, 737)), (200, gerar(700, 737))]
            self.conferir(serie, 300, (0, 4, 0, 0))

    def test_retomada_disputada_impede_apoio_mesmo_com_terceiro_rastro_oculto(self):
        for gerar in (caixas, par):
            serie = [(0, caixas(None, None, 757)), (100, []), (200, gerar(700, 734)),
                     (300, gerar(700, 735)), (400, gerar(700, 738))]
            self.conferir(serie, 500, (0, 4, 0, 0))

    def test_outra_dupla_na_mesma_amostra_nao_serve_de_apoio(self):
        for gerar in (caixas, distintas):
            serie = [(0, gerar(700, 737)), (100, gerar(700, 737, 830, 867)),
                     (200, gerar(None, None, 830, 867))]
            self.conferir(serie, 300, (0, 4, 0, 0))

    def test_concorrente_extra_interrompe_apenas_a_dupla_que_disputa(self):
        for x in (665, 912):
            iguais = caixas(700, 737, 840, 877)
            self.conferir([(0, iguais), (100, iguais), (200, iguais + caixas(x))], 300, (0, 8, 0, 0))
        quatro = par(700, 737) + par(840, 877)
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
        self.conferir(inicio + [(400, segunda), (500, segunda)], 600, (2, 7, 0, 0))
        self.conferir(inicio + [(t, segunda) for t in (400, 500, 600)], 700, (2, 9, 0, 0))
        inicio = [(t, par(700, 737)) for t in (0, 100, 200)] + [(300, caixas(658, 779))]
        segunda = [pessoa(658, 350, 100, 36), None, pessoa(621, 350, 100, 24)]
        self.conferir(inicio + [(400, segunda), (500, segunda)], 600, (6, 3, 0, 0))
        self.conferir(inicio + [(t, segunda) for t in (400, 500, 600)], 700, (10, 1, 0, 0))

    def test_apoio_nao_atravessa_lacuna_falha_ou_corte(self):
        for gerar in (caixas, par):
            serie = [(t, gerar(700, 737)) for t in (0, 50, 150, 200)]
            self.conferir(serie, 250, (0, 6, 0, 0), hz=20, lacunas=(50,))
            serie = [(t, gerar(700, 737) if t != 200 else []) for t in range(0, 500, 100)]
            self.conferir(serie, 500, (2, 4, 0, 0))
            self.assertEqual([p["vinculo"] for p in self.amostras[3]["pessoas"]], ["retomado"] * 2)
            self.assertTrue(all(r["deslocamento_px"] is None for r in self.rastros))
            self.assertEqual(len(self.mesa), 8)
        for gerar, borda in ((caixas, 984), (distintas, 982.5)):
            serie = [(t, gerar(945, borda if t == 200 else 982)) for t in range(0, 500, 100)]
            self.conferir(serie, 500, (0, 7, 0, 0))
            cortada = self.amostras[2]["pessoas"][1]
            self.assertEqual((cortada["rastro_id"], cortada["vinculo"]), (None, "posicao_incerta"))

    def test_saida_e_retorno_nao_unem_as_visitas(self):
        serie = [(i * 100, caixas(x, x + 37)) for i, x in enumerate((602, 598, 594, 598, 602))]
        self.conferir(serie, 500, (0, 8, 0, 0))
        serie = [(i * 100, par(x, x + 37)) for i, x in enumerate((602, 598, 594, 598, 602))]
        self.conferir(serie, 500, (8, 0, 0, 0))
        visitas = [v for v in self.mesa if v["rastro_id"] == "r1"]
        self.assertEqual([(v["inicio_pts"], v["fim_pts"]) for v in visitas], [(0, 100), (400, 500)])
        self.assertEqual((visitas[0]["limite_fim"], visitas[1]["limite_inicio"]), ("observado", "observado"))
