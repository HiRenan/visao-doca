"""YOLOX-S do OpenCV Zoo. Importado somente para observação local."""

import numpy as np

from . import ErroProcessamento
from .geometria import LADO, Transformacao


def grade():
    niveis = []
    for passo in (8, 16, 32):
        lado = LADO // passo
        y, x = np.indices((lado, lado))
        niveis.append(np.column_stack((x.ravel(), y.ravel(), np.full(x.size, passo))))
    return np.concatenate(niveis)


GRADE = grade()


def tensor(rgb: bytes, tamanho: tuple[int, int]):
    largura, altura = tamanho
    imagem = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
    entrada = np.full((1, 3, LADO, LADO), 114, dtype=np.float32)
    entrada[0, :, :altura, :largura] = imagem.transpose(2, 0, 1)
    return entrada


def suprimir(caixas, escores, iou):
    """Mantém primeiro o maior escore e suprime sobreposições acima do limiar."""
    ordem = np.argsort(-escores, kind="stable")
    areas = np.prod(caixas[:, 2:] - caixas[:, :2], axis=1)
    while ordem.size:
        i, outras = ordem[0], ordem[1:]
        yield i
        inicio = np.maximum(caixas[i, :2], caixas[outras, :2])
        fim = np.minimum(caixas[i, 2:], caixas[outras, 2:])
        intersecao = np.prod(np.maximum(fim - inicio, 0), axis=1)
        uniao = areas[i] + areas[outras] - intersecao
        ordem = outras[intersecao <= iou * uniao]


def decodificar(saida, t: Transformacao, confianca: float, iou: float) -> list[dict]:
    if saida.shape != (1, len(GRADE), 85) or not np.isfinite(saida).all():
        raise ErroProcessamento("Saída inesperada do detector YOLOX-S.")
    predicoes = saida[0]
    # O índice 4 contém o escore de objeto e o índice 5 é a primeira classe (pessoa).
    escores = predicoes[:, 4] * predicoes[:, 5]
    indices = np.flatnonzero(escores >= confianca)
    indices = indices[np.argmax(predicoes[indices, 5:], axis=1) == 0]
    if not indices.size:
        return []

    celulas = GRADE[indices]
    passos = celulas[:, 2:]
    centros = (predicoes[indices, :2] + celulas[:, :2]) * passos
    raios = np.exp(predicoes[indices, 2:4].astype(float)) * passos / 2
    brutas = np.column_stack((centros - raios, centros + raios))
    caixas = np.clip(brutas, 0, t.tamanho * 2)
    visiveis = np.all(caixas[:, 2:] > caixas[:, :2], axis=1)
    caixas, indices = caixas[visiveis], indices[visiveis]

    resultado = []
    for i in suprimir(caixas, escores[indices], iou):
        x0, y0, x1, y1 = caixas[i].tolist()
        largura, altura = t.tamanho
        a, b = t.original((x0, y0))
        c, d = t.original((x1, y1))
        linha = indices[i]
        resultado.append({
            "caixa": [a, b, c, d],
            "posicao": [(a + c) / 2, d],
            "altura": d - b,
            "cortada": x0 == 0 or y0 == 0 or x1 == largura or y1 == altura,
            "objeto": float(predicoes[linha, 4]),
            "classe_pessoa": float(predicoes[linha, 5]),
            "escore": float(escores[linha]),
        })
    return resultado


class Detector:
    def __init__(self, pesos: bytes):
        try:
            import onnxruntime as ort
        except (ImportError, OSError):
            raise ErroProcessamento("Instale ONNX Runtime para CPU. Consulte o README.") from None

        try:
            opcoes = ort.SessionOptions()
            opcoes.intra_op_num_threads = 1
            self.sessao = ort.InferenceSession(
                pesos, sess_options=opcoes, providers=["CPUExecutionProvider"],
            )
            self.nome = self.sessao.get_inputs()[0].name
        except Exception:
            # O runtime usa diferentes tipos de exceção e pode incluir caminhos nos detalhes.
            raise ErroProcessamento("Falha ao iniciar o YOLOX-S com ONNX Runtime em CPU.") from None

    def detectar(self, rgb, t, confianca, iou):
        entrada = tensor(rgb, t.tamanho)
        try:
            saida, = self.sessao.run(None, {self.nome: entrada})
        except Exception:
            raise ErroProcessamento("Falha na inferência local do YOLOX-S em CPU.") from None
        return decodificar(saida, t, confianca, iou)
