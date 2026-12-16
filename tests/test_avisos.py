from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import unittest

from visao_doca.avisos import decidir, medir
from visao_doca.intervalos import Leitura, resumir
from visao_doca.video import Faixa


def exemplo(nome):
    caminho = Path(__file__).resolve().parents[1] / "docs" / "exemplos" / nome
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    doca, = dados["docas"]
    visitas = [
        dict(v, doca_id=p["doca_id"], zona=p["zona"], rastro_id=p["rastro_id"])
        for p in dados["presencas"] for v in p["visitas"]
    ]
    return medir(doca["id"], dados["duracao_s"], doca["linha_do_tempo"], visitas)


def aberto(a, b, fluxo="sem_transferencia", veiculo=False):
    return {"inicio_s": a, "fim_s": b, "porta": "aberta", "veiculo": veiculo,
            "fluxo": fluxo, "sinais": ["Porta aberta.", "Fluxo observado no vão."]}


def movimento(a, b, nivel="pouco"):
    return {"inicio_s": a, "fim_s": b, "nivel": nivel, "sinais": ["Posição do rastro."]}


def visita(a, b, zona="proximidade", rastro="r1", nome="v1", doca="A", **campos):
    return {
        "inicio_s": a, "fim_s": b, "limite_inicio": "observado", "limite_fim": "observado",
        "id": nome, "rastro_id": rastro, "doca_id": doca, "zona": zona,
        "movimento": [movimento(a, b)], **campos,
    }


def tempos(avisos):
    return [(a["tipo"], a["visita_id"], a["inicio_s"], a["confirmacao_s"], a["fim_s"])
            for a in avisos]


class TestAvisos(unittest.TestCase):
    def test_carrinho_encerra_os_dois_avisos_mas_a_visita_continua(self):
        medidas = exemplo("com-ocorrencias.json")
        avisos = decidir(medidas)
        self.assertEqual(tempos(avisos), [
            ("espera_doca", None, 0, 30, 32), ("permanencia", "v1", 8, 28, 32),
        ])
        self.assertEqual([(a["limite_inicio"], a["limite_fim"]) for a in avisos],
                         [("arquivo", "observado"), ("observado", "observado")])
        for aviso in avisos:
            self.assertEqual(aviso["doca_id"], "d1")
            self.assertEqual(aviso["decisao"], "aviso")
            self.assertTrue(aviso["motivo"] and aviso["sinais"] and aviso["confianca"]["justificativa"])
        self.assertEqual(medidas.resumo, {
            "estado_s": {"fechada": 6, "aberta_com_veiculo": 0,
                         "aberta_sem_veiculo": 36, "inconclusivo": 0},
            "espera_s": 32, "pausa_com_veiculo_s": 0, "operacao_s": 4,
            "fluxo_inconclusivo_s": 0, "ocupacao_s": 34, "ocupacao_simultanea_s": 18,
        })

    def test_obstrucao_separa_esperas_sem_interromper_presenca(self):
        medidas = exemplo("sem-ocorrencias.json")
        self.assertEqual(decidir(medidas), [])
        self.assertEqual(medidas.resumo["ocupacao_s"], 38)
        self.assertEqual(medidas.resumo["espera_s"], 35)
        self.assertEqual(medidas.resumo["fluxo_inconclusivo_s"], 3)
        self.assertEqual([(t.inicio_s, t.fim_s, t.limite_inicio, t.limite_fim)
                          for t in medidas.esperas],
                         [(0, 18, "arquivo", "lacuna"), (21, 38, "lacuna", "arquivo")])

    def test_limite_inclusivo_no_fim_do_arquivo(self):
        for fim in (19.99, 20, 29.99, 30):
            with self.subTest(fim=fim):
                v = visita(0, fim, limite_inicio="arquivo", limite_fim="arquivo")
                medidas = medir("A", fim, [aberto(0, fim)], [v])
                self.assertEqual(medidas.resumo["espera_s"], Fraction(str(fim)))
                self.assertEqual(medidas.resumo["ocupacao_s"], Fraction(str(fim)))
                avisos = decidir(medidas)
                esperados = {"permanencia": 20, "espera_doca": 30}
                self.assertEqual({a["tipo"]: a["confirmacao_s"] for a in avisos},
                                 {k: t for k, t in esperados.items() if t <= fim})
                for a in avisos:
                    self.assertEqual((a["inicio_s"], a["fim_s"]), (0, Fraction(str(fim))))
                    self.assertEqual((a["limite_inicio"], a["limite_fim"]), ("arquivo", "arquivo"))

    def test_duas_visitas_e_passagem_curta_nao_se_somam(self):
        visitas = [visita(0, 12), visita(13, 25, nome="v2"), visita(26, 30, nome="v3")]
        medidas = medir("A", 30, [aberto(0, 30, veiculo=True)], visitas)
        self.assertEqual(decidir(medidas), [])
        self.assertEqual(medidas.resumo["ocupacao_s"], 28)
        self.assertEqual(medidas.resumo["pausa_com_veiculo_s"], 30)

    def test_carga_entre_esperas_e_conferente_durante_operacao(self):
        linha = [aberto(0, 12), aberto(12, 37, "transferencia"), aberto(37, 56)]
        medidas = medir("A", 56, linha, [visita(0, 56)])
        self.assertEqual(decidir(medidas), [])
        self.assertEqual(medidas.resumo["espera_s"], 31)
        self.assertEqual(medidas.resumo["operacao_s"], 25)
        self.assertEqual(medidas.resumo["ocupacao_s"], 56)

    def test_veiculo_parado_so_avisa_a_pessoa(self):
        medidas = medir("A", 35, [aberto(0, 35, veiculo=True)], [visita(0, 22)])
        self.assertEqual(tempos(decidir(medidas)), [("permanencia", "v1", 0, 20, 22)])
        self.assertEqual(medidas.resumo["pausa_com_veiculo_s"], 35)
        self.assertEqual(medidas.resumo["espera_s"], 0)

    def test_so_o_veiculo_fica_incerto(self):
        linha = [aberto(0, 31), aberto(31, 35, veiculo=None),
                 aberto(35, 38, veiculo=True), aberto(38, 60)]
        medidas = medir("A", 60, linha, [visita(20, 58)])
        avisos = decidir(medidas)
        self.assertEqual(tempos(avisos), [
            ("espera_doca", None, 0, 30, 31), ("permanencia", "v1", 20, 40, 58),
        ])
        self.assertEqual(avisos[0]["limite_fim"], "lacuna")
        self.assertEqual(medidas.resumo["estado_s"]["inconclusivo"], 4)
        self.assertEqual(medidas.resumo["espera_s"], 53)
        self.assertEqual(medidas.resumo["pausa_com_veiculo_s"], 3)
        self.assertEqual(medidas.resumo["fluxo_inconclusivo_s"], 0)

    def test_porta_visivel_com_duvida_no_fluxo_interrompe_ambos(self):
        for duvida in ("ambiguo", "nao_observavel"):
            with self.subTest(duvida=duvida):
                linha = [aberto(0, 31), aberto(31, 32, duvida), aberto(32, 63)]
                medidas = medir("A", 63, linha, [visita(2, 63)])
                avisos = decidir(medidas)
                self.assertEqual(tempos(avisos), [
                    ("espera_doca", None, 0, 30, 31), ("permanencia", "v1", 2, 22, 31),
                    ("espera_doca", None, 32, 62, 63), ("permanencia", "v1", 32, 52, 63),
                ])
                self.assertTrue(all(a["limite_fim"] == "lacuna" for a in avisos[:2]))
                self.assertTrue(all(a["limite_inicio"] == "lacuna" for a in avisos[2:]))
                self.assertEqual(medidas.resumo["estado_s"]["aberta_sem_veiculo"], 63)
                self.assertEqual(medidas.resumo["fluxo_inconclusivo_s"], 1)

    def test_incerteza_de_movimento_preserva_a_visita(self):
        v = visita(0, 46, movimento=[movimento(0, 12), movimento(12, 21),
                                    movimento(21, 22, "inconclusivo"), movimento(22, 46)])
        medidas = medir("A", 46, [aberto(0, 46, veiculo=True)], [v])
        antes, depois = decidir(medidas)
        self.assertEqual((antes["fim_s"], antes["limite_fim"]), (21, "lacuna"))
        self.assertEqual((depois["confirmacao_s"], depois["limite_inicio"]), (42, "lacuna"))
        self.assertEqual(medidas.resumo["ocupacao_s"], 46)

    def test_mesa_so_corta_a_mesma_doca_e_rastro_e_limites_nao_alteram_medidas(self):
        linha = [aberto(0, 45)]
        visitas = [visita(0, 45), visita(0, 45, "trabalho", nome="v2"),
                   visita(0, 45, "mesa", "r2", "v3"), visita(0, 45, "mesa", nome="v4", doca="B")]
        sem = medir("A", 45, linha, visitas)
        self.assertEqual(tempos(decidir(sem)), [
            ("espera_doca", None, 0, 30, 45), ("permanencia", "v1", 0, 20, 45),
        ])
        visitas.append(visita(12, 23, "mesa", nome="v5"))
        originais = deepcopy(visitas)
        com = medir("A", 45, linha, visitas)
        copia = deepcopy(com)
        self.assertEqual(tempos(decidir(com)), [
            ("espera_doca", None, 0, 30, 45), ("permanencia", "v1", 23, 43, 45),
        ])
        self.assertEqual(tempos(decidir(com, espera_doca_s=46, permanencia_s=12)), [
            ("permanencia", "v1", 0, 12, 12), ("permanencia", "v1", 23, 35, 45),
        ])
        self.assertEqual(com, copia)
        self.assertEqual(visitas, originais)
        self.assertEqual(com.resumo, sem.resumo)
        self.assertEqual(com.resumo["ocupacao_s"], 45)
        self.assertEqual(com.resumo["ocupacao_simultanea_s"], 45)

    def test_trabalho_e_mesa_isolados_nao_avisam(self):
        for zona in ("trabalho", "mesa", "circulacao"):
            with self.subTest(zona=zona):
                medidas = medir("A", 45, [aberto(0, 45)], [visita(0, 45, zona)])
                self.assertEqual(tempos(decidir(medidas)), [("espera_doca", None, 0, 30, 45)])
                self.assertEqual(medidas.resumo["ocupacao_s"], 45)

    def test_duas_partes_de_doze_segundos_separadas_pela_mesa(self):
        visitas = [visita(0, 31), visita(12, 19, "mesa", nome="v2")]
        medidas = medir("A", 31, [aberto(0, 31)], visitas)
        self.assertEqual([(t.inicio_s, t.fim_s) for t in medidas.permanencias["v1"]],
                         [(0, 12), (19, 31)])
        self.assertEqual(tempos(decidir(medidas)), [("espera_doca", None, 0, 30, 31)])

    def test_sinais_ficam_restritos_ao_trecho_do_aviso(self):
        linha = [dict(aberto(0, 10, veiculo=True), sinais=["Veículo presente."]),
                 dict(aberto(10, 40), sinais=["Veículo ausente."])]
        v = visita(0, 40, movimento=[dict(movimento(0, 10), sinais=["À mesa."]),
                                    movimento(10, 40)])
        mesa = visita(0, 10, "mesa", nome="v2")
        medidas = medir("A", 40, linha, [v, mesa])
        espera, pessoa = decidir(medidas)
        self.assertEqual(espera["sinais"], ["Veículo ausente."])
        self.assertCountEqual(pessoa["sinais"], ["Veículo ausente.", "Posição do rastro."])
        self.assertEqual(medidas.resumo["ocupacao_simultanea_s"], 0)

    def test_fechamento_e_retomada_sem_emprestar_tempo(self):
        fechada = dict(aberto(20, 21), porta="fechada", veiculo=None, fluxo="nao_se_aplica")
        linha = [aberto(0, 20), fechada, aberto(21, 40)]
        medidas = medir("A", 40, linha, [visita(0, 40)])
        aviso, = decidir(medidas)
        self.assertEqual((aviso["confirmacao_s"], aviso["fim_s"], aviso["limite_fim"]),
                         (20, 20, "observado"))
        self.assertEqual(medidas.resumo["espera_s"], 39)
        self.assertEqual(medidas.resumo["estado_s"]["aberta_sem_veiculo"], 39)

    def test_corte_entre_passos_e_limiar_entre_quadros(self):
        v = visita(0.1, 20.12, inicio_pts=100, fim_pts=None, limite_fim="recorte")
        medidas = medir("A", 21, [aberto(0, 21)], [v], escala_pts=1000)
        aviso, = decidir(medidas, permanencia_s=20.015)
        self.assertEqual(aviso["limite_fim"], "recorte")
        self.assertEqual(aviso["confirmacao_s"], Fraction(20115, 1000))
        self.assertEqual(aviso["fim_s"], Fraction(2012, 100))

    def test_cobertura_invalida_e_limites_nao_positivos(self):
        for linha in ([aberto(0, 29)], [aberto(0, 10), aberto(11, 30)],
                      [aberto(0, 20), aberto(19, 30)]):
            with self.assertRaises(ValueError):
                medir("A", 30, linha)
        medidas = medir("A", 30, [aberto(0, 30)])
        for limiar in (0, -1):
            with self.assertRaises(ValueError):
                decidir(medidas, espera_doca_s=limiar)

    def test_pts_regulares_e_irregulares_com_origem_deslocada(self):
        escala = 30000
        fim = 31 * escala
        irregular = sorted([0, 1001, 3107, 601000, 601001, *range(6000, fim, 3000)])
        for pts in (list(range(0, fim, 3000)), list(range(0, fim, 1000)), irregular):
            with self.subTest(amostras=len(pts)):
                inicio = pts[1]
                faixa = Faixa(escala, 36000, pts, fim)
                estados = resumir(faixa, [Leitura("aberta", False, "Piso visível.")] * len(pts))
                linha = [dict(t, fluxo="sem_transferencia", sinais=[t["motivo"]])
                         for t in estados["intervalos"]]
                for delta in ((-1, 0) if pts is irregular else (0,)):
                    ultimo = inicio + 20 * escala + delta
                    m = dict(movimento(inicio / escala, ultimo / escala),
                             inicio_pts=inicio, fim_pts=ultimo)
                    v = visita(m["inicio_s"], m["fim_s"], inicio_pts=inicio, fim_pts=ultimo,
                               movimento=[m])
                    medidas = medir("A", 31, linha, [v], escala_pts=escala)
                    avisos = decidir(medidas)
                    self.assertEqual(len(avisos), 2 + delta)
                    self.assertEqual(avisos[0]["confirmacao_s"], 30)
                    if delta == 0:
                        self.assertEqual(avisos[1]["confirmacao_s"], Fraction(ultimo, escala))
