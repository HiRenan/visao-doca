"""Configuração local e publicação do vídeo e do resultado JSON 1.0."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import ErroProcessamento
from .video import gerar_video, inspecionar


def caminho_local(valor: str) -> Path:
    _, caminho = os.path.splitdrive(valor)
    if not valor.strip() or valor.replace("\\", "/").startswith("//") or ":" in caminho:
        raise ErroProcessamento("Informe apenas caminhos locais para entrada, configuração e saída.")
    return Path(valor).absolute()


def sem_repeticoes(pares: list[tuple]) -> dict:
    objeto = dict(pares)
    if len(objeto) != len(pares):
        raise ErroProcessamento(
            "Há uma chave repetida no JSON. Confira os identificadores de câmera e os demais campos."
        )
    return objeto


def ler_config(config: Path) -> dict:
    try:
        dados = json.loads(config.read_text(encoding="utf-8-sig"), object_pairs_hook=sem_repeticoes)
    except (OSError, ValueError, RecursionError):
        raise ErroProcessamento("Confira o arquivo de configuração JSON em UTF-8.") from None

    if not isinstance(dados, dict) or not isinstance(dados.get("cameras"), dict):
        raise ErroProcessamento("A configuração deve conter o objeto cameras.")
    return dados


def docas_da_camera(dados: dict, camera: str) -> list[str]:
    if not camera.strip() or camera not in dados["cameras"]:
        raise ErroProcessamento("Câmera ausente da configuração. Confira --camera e --config.")
    docas = dados["cameras"][camera]
    if (
        not isinstance(docas, list)
        or not docas
        or not all(isinstance(d, str) and d.strip() and d.isprintable() for d in docas)
        or len(set(docas)) != len(docas)
    ):
        raise ErroProcessamento("Informe uma lista de docas com identificadores únicos e não vazios.")
    return docas


def ler_docas(config: Path, camera: str) -> list[str]:
    return docas_da_camera(ler_config(config), camera)


def doca_sem_analise(identificador: str, duracao: float) -> dict:
    return {
        "id": identificador,
        "linha_do_tempo": [{
            "inicio_s": 0,
            "fim_s": duracao,
            "porta": "inconclusiva",
            "veiculo": None,
            "fluxo": "nao_observavel",
            "sinais": ["Análise visual não realizada. Estado e fluxo inconclusivos."],
        }],
        "resumo": {
            "estado_s": {
                "fechada": 0,
                "aberta_com_veiculo": 0,
                "aberta_sem_veiculo": 0,
                "inconclusivo": duracao,
            },
            "espera_s": 0,
            "pausa_com_veiculo_s": 0,
            "operacao_s": 0,
            "fluxo_inconclusivo_s": duracao,
            "ocupacao_s": 0,
            "ocupacao_simultanea_s": 0,
        },
    }


def resultado(video_id: str, docas: list[str], duracao: float) -> dict:
    return {
        "versao": "1.0",
        "video_id": video_id,
        "duracao_s": duracao,
        "parametros": {
            "espera_doca_s": 30,
            "permanencia_s": 20,
            "pausa_entre_visitas_s": None,
        },
        "docas": [doca_sem_analise(doca, duracao) for doca in docas],
        "presencas": [],
        "ocorrencias": [],
    }


def processar(entrada: str, camera: str, config: str, saida: str, *, modelo: str | None = None) -> str:
    origem = caminho_local(entrada)
    destino = caminho_local(saida)
    arquivo = caminho_local(config)
    if modelo is None:
        docas = ler_docas(arquivo, camera)
    else:
        from .geometria import calibracao

        vista = calibracao(ler_config(arquivo), camera)
    if not origem.is_file():
        raise ErroProcessamento("Arquivo de entrada indisponível. Confira o caminho e as permissões.")
    if os.path.lexists(destino):
        raise ErroProcessamento("O destino já existe. Escolha uma nova pasta com --saida.")
    if not destino.parent.is_dir():
        raise ErroProcessamento("Escolha uma pasta nova dentro de um diretório existente.")

    video_id = uuid4().hex
    try:
        with TemporaryDirectory(prefix=".visao-doca-", dir=destino.parent) as pasta:
            par = Path(pasta) / "par"
            par.mkdir()
            video = par / "video.mp4"
            if modelo is None:
                duracao = gerar_video(origem, video, video_id)
                dados = resultado(video_id, docas, duracao)
            else:
                from .analise import analisar
                from .anotacao import gravar

                faixa = inspecionar(origem)
                dados, posicoes = analisar(origem, camera, modelo, Path(pasta), faixa, vista, video_id)
                gravar(origem, video, faixa, vista, dados, posicoes)
            (par / "resultado.json").write_text(
                json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False, default=float) + "\n",
                encoding="utf-8",
            )
            if os.path.lexists(destino):
                raise ErroProcessamento("O destino já existe. Escolha uma nova pasta com --saida.")
            par.rename(destino)
    except (ValueError, OverflowError):
        raise ErroProcessamento(
            "Falha ao conferir os dados e tempos da análise. Confira o MP4 e a calibração."
        ) from None
    except OSError:
        raise ErroProcessamento(
            "Falha ao gravar os resultados. Confira o destino, as permissões e o espaço livre."
        ) from None
    return video_id
