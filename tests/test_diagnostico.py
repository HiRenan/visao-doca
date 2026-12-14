from contextlib import redirect_stdout
from io import StringIO
import subprocess
import unittest
from unittest.mock import call, patch

from visao_doca.__main__ import main


def resposta(texto, codigo=0):
    return subprocess.CompletedProcess([], codigo, stdout=texto)


FFMPEG = resposta("ffmpeg version 8.0.1-teste Copyright\nbuilt with compilador\n")
FFPROBE = resposta("ffprobe version 7.1.0-test2 Copyright\n")


class TestDiagnostico(unittest.TestCase):
    def diagnosticar(self, caminhos, respostas):
        with (
            patch("visao_doca.__main__.shutil.which", side_effect=caminhos) as localizar,
            patch("visao_doca.__main__.subprocess.run", side_effect=respostas) as executar,
            redirect_stdout(StringIO()) as saida,
        ):
            codigo = main(["verificar"])
        self.assertEqual(localizar.call_args_list, [call("ffmpeg"), call("ffprobe")])
        return codigo, saida.getvalue(), executar.call_args_list

    def test_consulta_cada_executavel_e_mostra_apenas_as_versoes_e_o_resumo(self):
        caminhos = ["pasta com espaços/ffmpeg", "pasta com espaços/ffprobe"]
        codigo, saida, chamadas = self.diagnosticar(caminhos, [FFMPEG, FFPROBE])
        self.assertEqual(codigo, 0)
        self.assertEqual(
            saida.splitlines(),
            ["ffmpeg 8.0.1-teste", "ffprobe 7.1.0-test2", "2/2 ferramentas disponíveis."],
        )
        self.assertEqual(
            [chamada.args[0] for chamada in chamadas],
            [[caminho, "-version"] for caminho in caminhos],
        )
        for chamada in chamadas:
            self.assertEqual(chamada.kwargs["timeout"], 5)
            self.assertFalse(chamada.kwargs.get("shell", False))

    def test_uma_ferramenta_ausente_preserva_a_versao_da_outra(self):
        for ausente, presente, versao in [
            ("ffmpeg", "ffprobe", FFPROBE),
            ("ffprobe", "ffmpeg", FFMPEG),
        ]:
            with self.subTest(ausente=ausente):
                caminhos = [None if nome == ausente else nome for nome in ("ffmpeg", "ffprobe")]
                codigo, saida, chamadas = self.diagnosticar(caminhos, [versao])
                self.assertEqual(codigo, 1)
                self.assertIn(f"{ausente} ausente no PATH. Instale", saida)
                self.assertIn(f"{presente} {versao.stdout.split()[2]}", saida)
                self.assertIn("1/2", saida)
                self.assertEqual([chamada.args[0] for chamada in chamadas], [[presente, "-version"]])

    def conferir_falha_do_ffmpeg(self, falha, orientacao):
        codigo, saida, _ = self.diagnosticar(["ffmpeg", "ffprobe"], [falha, FFPROBE])
        self.assertEqual(codigo, 1)
        self.assertIn(orientacao, saida)
        self.assertIn("ffprobe 7.1.0-test2", saida)
        self.assertIn("1/2", saida)

    def test_termino_com_erro(self):
        self.conferir_falha_do_ffmpeg(
            resposta("ffmpeg version 8.0.1", codigo=9),
            "ffmpeg falhou com código 9. Execute ffmpeg -version",
        )

    def test_permissao_negada_ao_iniciar(self):
        self.conferir_falha_do_ffmpeg(
            PermissionError(), "ffmpeg falhou ao iniciar. Confira a instalação e as permissões"
        )

    def test_tempo_esgotado(self):
        self.conferir_falha_do_ffmpeg(
            subprocess.TimeoutExpired(["ffmpeg", "-version"], 5),
            "ffmpeg excedeu o limite de 5 s. Confira se ffmpeg -version",
        )

    def test_saida_sem_versao_do_proprio_executavel(self):
        for texto in ("", "ffmpeg version\n", "ffprobe version 8.0.1"):
            with self.subTest(texto=texto):
                self.conferir_falha_do_ffmpeg(
                    resposta(texto), "ffmpeg não informou sua versão. Confira a instalação"
                )
