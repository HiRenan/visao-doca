from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from visao_doca.video import tempos


RAIZ = Path(__file__).resolve().parents[1]


class TestTempos(unittest.TestCase):
    def test_tolerancia_de_um_passo_e_fim_ausente(self):
        faixa = {"time_base": "1/1000", "start_pts": 500, "has_b_frames": 0}
        pacotes = [{"pts": 500, "duration": 100, "flags": "K__"}]
        self.assertEqual(tempos(faixa, pacotes).duracao, 100)
        for fim in (99, 101):
            faixa["duration_ts"] = fim
            self.assertEqual(tempos(faixa, pacotes).duracao, 100)
        faixa["duration_ts"] = 102
        with self.assertRaises(ValueError):
            tempos(faixa, pacotes)

    def test_reordenacao_usa_fim_da_faixa_e_nao_a_duracao_de_decodificacao(self):
        faixa = {"time_base": "1/1000", "duration_ts": 600, "has_b_frames": 2}
        pacotes = [
            {"pts": 300, "duration": 100, "flags": "K__"},
            {"pts": 800, "duration": 400, "flags": "___"},
            {"pts": 400, "duration": 100, "flags": "___"},
        ]
        video = tempos(faixa, pacotes)
        self.assertEqual(video.pts, [0, 100, 500])
        self.assertEqual(video.duracao, 600)

    def test_recusa_pts_repetidos_e_fim_desconhecido(self):
        faixa = {"time_base": "1/1000", "has_b_frames": 0}
        quadro = {"pts": 100, "flags": "K__"}
        with self.assertRaises(ValueError):
            tempos(faixa, [quadro])
        with self.assertRaises(ValueError):
            tempos(faixa, [quadro, {**quadro, "duration": 25}])


def inspecionar(video):
    # Decodifica os quadros em ordem de apresentação, independentemente do produtor.
    dados = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_name,time_base,duration_ts:stream_tags:format_tags:frame=media_type,pts,duration",
        "-of", "json", str(video),
    ], timeout=15))
    faixa = dados["streams"][0]
    passo = Fraction(faixa["time_base"])
    tempos = [q["pts"] * passo for q in dados["frames"] if q["media_type"] == "video"]
    return dados, tempos, passo, faixa["duration_ts"] * passo


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requer FFmpeg e FFprobe")
class TestProcessamento(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory(prefix="visao doca ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.entrada = self.raiz / "entrada privada.mp4"
        self.config = self.raiz / "minhas cameras.json"
        self.config.write_text('{"cameras":{"c1":["d1","d2"],"c2":["d3"]}}', encoding="utf-8")
        self.saida = self.raiz / "novo resultado"

    def gerar(self, *opcoes, taxa="10", escala="1000"):
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            f"testsrc2=size=320x180:rate={taxa}:duration=0.6", *opcoes,
            "-metadata", "title=privado", "-metadata:s:v", "handler_name=privado",
            "-threads:v", "1", "-fps_mode", "passthrough", "-video_track_timescale", escala,
            str(self.entrada),
        ], check=True, timeout=20)

    def processar(self):
        return subprocess.run([
            sys.executable, "-m", "visao_doca", "processar", str(self.entrada),
            "--camera", "c1", "--config", str(self.config), "--saida", str(self.saida),
        ], cwd=RAIZ, capture_output=True, timeout=30, encoding="utf-8",
           env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def conferir_par(self):
        original = self.entrada.read_bytes()
        _, originais, passo_original, esperado = inspecionar(self.entrada)
        resultado = self.processar()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.entrada.read_bytes(), original)
        self.assertEqual({p.name for p in self.saida.iterdir()}, {"resultado.json", "video.mp4"})

        video, tempos, passo, duracao = inspecionar(self.saida / "video.mp4")
        self.assertEqual(passo, passo_original)
        self.assertEqual(tempos, [t - originais[0] for t in originais])
        self.assertAlmostEqual(duracao, esperado, delta=passo)
        fim = tempos[-1] + video["frames"][-1]["duration"] * passo
        self.assertAlmostEqual(fim, esperado, delta=passo)
        self.assertEqual([f["codec_name"] for f in video["streams"]], ["h264"])
        self.assertNotIn("privado", str(video))
        dados = json.loads((self.saida / "resultado.json").read_text(encoding="utf-8"))
        self.assertEqual(dados["versao"], "1.0")
        self.assertTrue(dados["video_id"])
        self.assertEqual(dados["video_id"], video["format"]["tags"]["title"])
        self.assertAlmostEqual(dados["duracao_s"], float(esperado), delta=float(passo))
        self.assertNotIn("privada", str(dados))
        self.assertEqual(dados["parametros"], {
            "espera_doca_s": 30, "permanencia_s": 20, "pausa_entre_visitas_s": None,
        })
        self.assertEqual([d["id"] for d in dados["docas"]], ["d1", "d2"])
        self.assertEqual(dados["presencas"], [])
        self.assertEqual(dados["ocorrencias"], [])
        for doca in dados["docas"]:
            trecho, = doca["linha_do_tempo"]
            self.assertEqual((trecho["inicio_s"], trecho["fim_s"]), (0, dados["duracao_s"]))
            self.assertEqual(trecho["porta"], "inconclusiva")
            self.assertIsNone(trecho["veiculo"])
            self.assertEqual(trecho["fluxo"], "nao_observavel")
            self.assertIn("não realizada", trecho["sinais"][0])
            self.assertEqual(doca["resumo"], {
                "estado_s": {
                    "fechada": 0, "aberta_com_veiculo": 0,
                    "aberta_sem_veiculo": 0, "inconclusivo": dados["duracao_s"],
                },
                "espera_s": 0, "pausa_com_veiculo_s": 0, "operacao_s": 0,
                "fluxo_inconclusivo_s": dados["duracao_s"],
                "ocupacao_s": 0, "ocupacao_simultanea_s": 0,
            })
        return tempos, duracao

    def test_h264_com_audio_mais_longo_deslocamento_lacunas_e_ultimo_quadro_longo(self):
        self.gerar(
            "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-bf", "0",
            "-vf", r"setpts=PTS+12+3*gte(N\,2)+4*gte(N\,5)",
            "-bsf:v", r"setts=duration=if(eq(N\,5)\,3\,DURATION)",
        )
        tempos, duracao = self.conferir_par()
        self.assertEqual(tempos, [Fraction(t, 10) for t in (0, 1, 5, 6, 7, 12)])
        self.assertEqual(duracao - tempos[-1], Fraction(3, 10))

    def test_hevc_sem_audio_com_reordenacao_e_tempo_fracionario(self):
        encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], timeout=10)
        if b"libx265" not in encoders:
            self.skipTest("FFmpeg sem libx265 para gerar o MP4 de teste")
        self.gerar(
            "-c:v", "libx265", "-x265-params", "log-level=error:pools=1:bframes=3",
            "-vf", r"setpts=PTS+4*gte(N\,6)", taxa="30000/1001", escala="30000",
        )
        tempos, _ = self.conferir_par()
        self.assertEqual(tempos[6] - tempos[5], Fraction(5 * 1001, 30000))

    def test_quadro_unico(self):
        self.gerar("-c:v", "libx264", "-frames:v", "1", taxa="30000/1001", escala="30000")
        self.assertEqual(self.conferir_par(), ([0], Fraction(1001, 30000)))

    def conferir_falha(self, mensagem):
        original = self.entrada.read_bytes()
        resultado = self.processar()
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertIn(mensagem, resultado.stderr)
        self.assertNotIn(self.entrada.name, resultado.stderr)
        self.assertNotIn(str(self.raiz), resultado.stderr)
        self.assertEqual(resultado.stdout, "")
        self.assertEqual(self.entrada.read_bytes(), original)
        self.assertEqual(set(self.raiz.iterdir()), {self.entrada, self.config})

    def test_mp4_sem_video(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=0.1", str(self.entrada),
        ], check=True, timeout=15)
        self.conferir_falha("faixa de vídeo")

    def test_conteudo_invalido(self):
        self.entrada.write_bytes(b"arquivo invalido")
        self.conferir_falha("MP4")

    def test_mp4_truncado_com_cabecalho_preservado(self):
        self.gerar("-c:v", "libx264", "-movflags", "+faststart")
        dados = self.entrada.read_bytes()
        self.entrada.write_bytes(dados[:len(dados) * 3 // 4])
        self.conferir_falha("MP4")

    def test_erro_de_decodificacao_no_ultimo_quadro(self):
        self.gerar("-c:v", "libx264", "-bf", "0")
        pacotes = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "packet=pos,size",
            "-of", "json", str(self.entrada),
        ], timeout=15))["packets"]
        # Preserva o índice e o cabeçalho da amostra, corrompendo só sua segunda metade.
        ultimo = pacotes[-1]
        tamanho = int(ultimo["size"])
        with self.entrada.open("r+b") as arquivo:
            arquivo.seek(int(ultimo["pos"]) + tamanho // 2)
            arquivo.write(bytes(tamanho - tamanho // 2))
        self.conferir_falha("decodificar")
