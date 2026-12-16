from fractions import Fraction
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from cenas_presencas import DOCA, pessoa
from test_avisos import aberto
from test_avisos_presencas import observar
from visao_doca import analise, anotacao, operacao
from visao_doca.apresentacao import quadros
from visao_doca.resultado import montar, picos
from visao_doca.video import Faixa


def exemplo(nome):
    arquivo = Path(__file__).resolve().parents[1] / "docs" / "exemplos" / (nome + "-ocorrencias.json")
    return json.loads(arquivo.read_text(encoding="utf-8"), parse_float=Fraction)


class TestApresentacao(unittest.TestCase):
    def test_limites_da_visita_sem_aviso_independem_do_movimento_e_da_cobertura_global(self):
        faixa = Faixa(1000, 0, list(range(0, 2500, 100)), 2500, (1000, 500))
        for antes, depois, inicio, fim, texto in (
            (90, 90, "observado", "observado", "Início observado  |  Fim observado"),
            (None, None, "lacuna", "lacuna", "Início com lacuna  |  Fim com lacuna"),
            (None, 90, "lacuna", "observado", "Início com lacuna  |  Fim observado"),
        ):
            with self.subTest(inicio=inicio, fim=fim):
                serie = [(i * 500, [pessoa(x, altura=200 + i % 2)] if x else [])
                         for i, x in enumerate((antes, 110, 110, 110, depois))]
                pontos = {}
                registros = analise.localizar(observar(serie, faixa, hz=2), pontos)
                visitas, incertas = operacao.presencas(registros)
                dados = montar("teste", faixa, {"A": [aberto(0, 2.5)]}, visitas, incertas, pontos)
                self.assertFalse(dados["ocorrencias"])
                v, = dados["presencas"][0]["visitas"]
                self.assertEqual((v["inicio_s"], v["fim_s"]), (0.5, 2))
                self.assertEqual((v["limite_inicio"], v["limite_fim"]), (inicio, fim))
                for t, cenas in quadros(dados, faixa):
                    painel = "\n".join(linha for _, linha in anotacao.painel(t, cenas))
                    self.assertEqual(f"v1  |  {texto}" in painel, 0.5 <= t < 2)
                    self.assertEqual("movimento incerto" in painel, 1.5 <= t < 2)
                    self.assertNotIn("Lacuna na amostragem", painel)

    def test_bordas_de_arquivo_da_visita_durante_obstrucao(self):
        _, (t, cenas) = quadros(exemplo("sem"), Faixa(1, 0, [0, 19], 38))
        painel = [linha for _, linha in anotacao.painel(t, cenas)]
        self.assertTrue(painel[0].startswith("00:00:19.000"))
        self.assertIn("v1  |  Início do arquivo  |  Fim do arquivo", painel)
        self.assertIn("Fluxo não observável", painel)

    def conferir(self, nome, esperados, pico):
        dados = exemplo(nome)
        faixa = Faixa(1000, 1200, [0, *esperados], 1000 * dados["duracao_s"])
        self.assertEqual(picos(dados), {"d1": pico})
        for t, por_doca in quadros(dados, faixa):
            if not t:
                continue
            with self.subTest(t=t):
                cena = por_doca["d1"]
                self.assertEqual((cena.linha["porta"], cena.linha["fluxo"],
                                  len({p["rastro_id"] for p, v, m in cena.visitas}),
                                  [o["id"] for o in cena.ocorrencias]), esperados[t * 1000])
                self.assertFalse(cena.marcadores)
                for o in cena.ocorrencias:
                    self.assertEqual(o, next(x for x in dados["ocorrencias"] if x["id"] == o["id"]))
                    self.assertTrue(o["sinais"] and o["confianca"]["justificativa"])

    def test_42_segundos(self):
        espera = ("aberta", "sem_transferencia", 2)
        fechada = ("fechada", "nao_se_aplica")
        self.conferir("com", {
            27999: (*espera, []), 28000: (*espera, ["o2"]), 29999: (*espera, ["o2"]),
            30000: (*espera, ["o1", "o2"]), 31999: (*espera, ["o1", "o2"]),
            32000: ("aberta", "transferencia", 2, []), 37999: (*fechada, 2, []),
            38000: (*fechada, 1, ["o3"]), 39999: (*fechada, 1, ["o3"]), 40000: (*fechada, 0, []),
        }, 2)

    def test_38_segundos(self):
        espera = ("aberta", "sem_transferencia", 1, [])
        duvida = ("inconclusiva", "nao_observavel", 1, [])
        self.conferir("sem", {
            17999: espera, 18000: duvida, 19000: duvida, 20999: duvida, 21000: espera, 37999: espera,
        }, 1)

    def test_primeiro_pts_e_marcador_sem_antecipar_ou_prolongar(self):
        for fim in (31000, 30040, 30000):
            with self.subTest(fim=fim):
                dados = exemplo("com")
                aviso = dict(dados["ocorrencias"][0], fim_s=Fraction(fim, 1000))
                dados["ocorrencias"] = [aviso]
                faixa = Faixa(1000, 1200, [0, 29990, 30060, 30120, 31000], 42000)
                cenas = list(quadros(dados, faixa))
                self.assertEqual([t*1000 for t, _ in cenas], faixa.pts)
                self.assertEqual([t*1000 for t, d in cenas if d["d1"].ocorrencias],
                                 [30060, 30120] if fim == 31000 else [])
                self.assertEqual([(t*1000, o["confirmacao_s"]) for t, d in cenas
                                  for o in d["d1"].marcadores],
                                 [] if fim == 31000 else [(29990, 30)])

    def test_marcador_so_na_doca_certa_no_ultimo_quadro_do_arquivo(self):
        dados = exemplo("com")
        dados["docas"].append(dict(dados["docas"][0], id="outra"))
        dados["ocorrencias"] = [dict(dados["ocorrencias"][0], fim_s=30, limite_fim="arquivo")]
        faixa = Faixa(1000, 0, [0, 29999], 30000)
        (_, inicio), (_, fim) = quadros(dados, faixa)
        self.assertFalse(inicio["d1"].marcadores)
        self.assertEqual(fim["d1"].marcadores, dados["ocorrencias"])
        self.assertFalse(fim["d1"].ocorrencias)
        self.assertFalse(fim["outra"].marcadores or fim["outra"].visitas)


class TestLocalizacao(unittest.TestCase):
    def marcas(self, cenas, pontos):
        desenho = Mock()
        fonte = Mock()
        fonte.getlength.side_effect = lambda texto: 10 * len(texto)
        vista = {"docas": dict.fromkeys(cenas, DOCA)}
        anotacao.localizar(desenho, (1000, 500), vista, cenas, pontos, fonte)
        rotulos = {c.args[1]: (c.args[0], c.kwargs["fill"]) for c in desenho.text.call_args_list}
        circulos = [(c.args[0], c.kwargs["outline"]) for c in desenho.ellipse.call_args_list]
        return rotulos, circulos

    def test_aviso_segue_a_visita_mesmo_com_espera_e_zonas_sobrepostas(self):
        dados = exemplo("com")
        _, (_, cenas), (_, espera) = quadros(dados, Faixa(1, 0, [0, 28, 30], 42))
        for cena in (cenas["d1"], espera["d1"]):
            p, v, m = cena.visitas[0]
            cena.visitas.append((dict(p, zona="circulacao"), dict(v, id="v3"), m))
        for quadro, cor in ((cenas, anotacao.DOCA), (espera, anotacao.AVISO)):
            for x, y in ((300, 500), (500, 300)):
                rotulos, circulos = self.marcas(quadro, {"r1": (x/1000, .45), "r2": (y/1000, .45)})
                self.assertEqual(rotulos["[1]"][1], cor)
                self.assertEqual(len(circulos), 2)
                for rastro, centro, destaque in (("r1", x, anotacao.AVISO), ("r2", y, anotacao.DOCA)):
                    (esquerda, topo), tinta = rotulos[rastro]
                    self.assertEqual(tinta, destaque)
                    self.assertLessEqual(abs(esquerda - centro), 20)
                    self.assertGreater(topo, 225)  # fora da base do vão
                    self.assertIn(((centro-5, 220, centro+5, 230), destaque), circulos)
        rotulos, circulos = self.marcas(espera, {})
        self.assertEqual(list(rotulos), ["[1]"])
        self.assertFalse(circulos)

    def test_revisao_sem_vinculo_e_marcador_pessoal(self):
        _, (_, cenas) = quadros(exemplo("com"), Faixa(1, 0, [0, 38], 42))
        cena = cenas["d1"]
        pontos = {"r1": (.3, .7)}
        rotulos, _ = self.marcas(cenas, pontos)
        self.assertEqual(rotulos["r1"][1], anotacao.REVISAO)
        cena.ocorrencias[0]["visita_id"] = None
        rotulos, _ = self.marcas(cenas, pontos)
        self.assertEqual(rotulos["[1]"][1], anotacao.REVISAO)
        self.assertEqual(rotulos["r1"][1], anotacao.DOCA)

        dados = exemplo("com")
        dados["ocorrencias"] = [dict(dados["ocorrencias"][1], fim_s=28)]
        _, (_, cenas) = quadros(dados, Faixa(1, 0, [0, 27], 42))
        rotulos, _ = self.marcas(cenas, pontos)
        self.assertEqual(rotulos["r1"][1], anotacao.MARCADOR)
        self.assertEqual(rotulos["[1]"][1], anotacao.DOCA)
