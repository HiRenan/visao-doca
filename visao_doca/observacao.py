"""Observações locais, independentes do resultado público e das regras de alerta."""

from contextlib import contextmanager
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ErroProcessamento
from .amostragem import amostrar, quadros_rgb
from .geometria import Transformacao, calibracao, zonas
from .processamento import caminho_local, ler_config
from .projecao import projetar
from .video import executar, inspecionar


SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"


def ler_pesos(modelo: Path) -> bytes:
    try:
        if modelo.stat().st_size == 35858002:
            pesos = modelo.read_bytes()
            if hashlib.sha256(pesos).hexdigest() == SHA256:
                return pesos
    except OSError:
        raise ErroProcessamento("Modelo indisponível. Confira --modelo e as permissões.") from None
    raise ErroProcessamento("Peso divergente. Confira o tamanho e o SHA-256 do YOLOX-S do OpenCV Zoo.")


def versoes():
    try:
        dados = {nome: version(nome) for nome in ("numpy", "onnxruntime")}
    except PackageNotFoundError:
        raise ErroProcessamento("Instale NumPy e ONNX Runtime para CPU. Consulte o README.") from None
    for nome in ("ffmpeg", "ffprobe"):
        falha = f"Falha ao consultar a versão de {nome}. Execute python -m visao_doca verificar."
        campos = executar(nome, ["-version"], falha).decode("utf-8", errors="replace").split()
        if len(campos) < 3 or campos[:2] != [nome, "version"]:
            raise ErroProcessamento(falha)
        dados[nome] = campos[2]
    return dados


def metadados(entrada, opcoes, faixa, vista, t):
    with entrada.open("rb") as arquivo:
        resumo = hashlib.file_digest(arquivo, "sha256").hexdigest()
    return {
        "formato": "observacoes-1",
        "camera": opcoes.camera,
        "calibracao": vista,
        "video": {
            "sha256": resumo, "quadro_px": t.quadro, "escala_pts": faixa.escala,
            "primeiro_pts": faixa.inicio, "duracao_pts": faixa.duracao,
        },
        "amostragem": {
            "hz": opcoes.hz, "inicio_s": opcoes.inicio,
            "fim_s": opcoes.fim if opcoes.fim is not None else faixa.duracao / faixa.escala,
        },
        "transformacao": {
            "versao": 1, "recorte": opcoes.recorte or vista["area_util"],
            "recorte_px": t.recorte, "redimensionado_px": t.tamanho,
        },
        "detector": {
            "modelo": "YOLOX-S", "sha256": SHA256, "provedor": "CPUExecutionProvider",
            "confianca": opcoes.confianca, "iou": opcoes.iou,
        },
        "versoes": versoes(),
    }


def linha(dados):
    texto = json.dumps(dados, ensure_ascii=False, allow_nan=False, sort_keys=True)
    return (texto + "\n").encode("utf-8")


def rodape(quantidade, resumo):
    return linha({"amostras": quantidade, "sha256": resumo.hexdigest()})


def compativel(destino, cabecalho, amostras):
    # Confira o arquivo inteiro antes de liberar qualquer medição para reuso.
    with destino.open("rb") as arquivo:
        if arquivo.readline() != cabecalho:
            return False
        resumo = hashlib.sha256(cabecalho)
        for pts in amostras.pts:
            registro = arquivo.readline()
            try:
                dados = json.loads(registro)
            except (ValueError, RecursionError):
                return False
            if (not isinstance(dados, dict) or dados.get("pts") != pts
                    or dados.get("tempo_s") != pts / amostras.escala
                    or not isinstance(dados.get("pessoas"), list)):
                return False
            resumo.update(registro)
        return arquivo.readline() == rodape(len(amostras.pts), resumo) and not arquivo.read(1)


@contextmanager
def novo_arquivo(destino):
    if os.path.lexists(destino):
        raise ErroProcessamento("O destino já existe. Escolha outro arquivo com --saida.")
    with TemporaryDirectory(dir=destino.parent, prefix=".visao-doca-") as pasta:
        temporario = Path(pasta) / "resultado"
        yield temporario
        # Publicação sem substituir um arquivo que surgiu durante a execução.
        os.link(temporario, destino)


def observar(entrada, destino, opcoes, faixa, vista, t):
    if not 0 < opcoes.confianca <= 1 or not 0 <= opcoes.iou <= 1:
        raise ErroProcessamento("Use 0 < --confianca <= 1 e 0 <= --iou <= 1.")
    amostras = amostrar(faixa, opcoes.hz, opcoes.inicio, opcoes.fim)
    pesos = ler_pesos(caminho_local(opcoes.modelo))
    cabecalho = linha({"metadados": metadados(entrada, opcoes, faixa, vista, t)})
    total = len(amostras.pts)
    if opcoes.reutilizar:
        if not destino.is_file() or not compativel(destino, cabecalho, amostras):
            raise ErroProcessamento(
                "Observações ausentes, incompletas ou incompatíveis. Gere outro arquivo sem --reutilizar."
            )
        return f"Reuso confirmado para {total} amostras. Nenhuma inferência executada."

    try:
        from .yolox import Detector
    except (ImportError, OSError):
        raise ErroProcessamento("Confira a instalação do NumPy. Consulte o README.") from None

    with novo_arquivo(destino) as caminho, caminho.open("wb") as arquivo:
        detector = Detector(pesos)
        arquivo.write(cabecalho)
        resumo = hashlib.sha256(cabecalho)
        for pts, rgb in quadros_rgb(entrada, t, amostras):
            pessoas = detector.detectar(rgb, t, opcoes.confianca, opcoes.iou)
            for pessoa in pessoas:
                pessoa["zonas"] = zonas(vista["docas"], pessoa["posicao"])
            registro = linha({"pts": pts, "tempo_s": pts / faixa.escala, "pessoas": pessoas})
            arquivo.write(registro)
            resumo.update(registro)
        arquivo.write(rodape(total, resumo))
    return f"Observações gravadas para {total} amostras."


def etapa_visual(comando, opcoes):
    entrada = caminho_local(opcoes.entrada)
    destino = caminho_local(opcoes.saida)
    vista = calibracao(ler_config(caminho_local(opcoes.config)), opcoes.camera)
    if not entrada.is_file():
        raise ErroProcessamento("Arquivo de entrada indisponível. Confira o caminho e as permissões.")
    if not destino.parent.is_dir():
        raise ErroProcessamento("Escolha um arquivo de saída em um diretório existente.")
    faixa = inspecionar(entrada)
    t = Transformacao.criar(faixa.quadro, vista["area_util"], opcoes.recorte)
    try:
        if comando == "projetar":
            with novo_arquivo(destino) as caminho:
                projetar(entrada, caminho, faixa.escala, vista, t)
            return "Projeção da calibração gravada em PNG."
        return observar(entrada, destino, opcoes, faixa, vista, t)
    except OSError:
        raise ErroProcessamento(
            "Falha ao ler ou gravar arquivos locais. Confira permissões, destino e espaço livre."
        ) from None
