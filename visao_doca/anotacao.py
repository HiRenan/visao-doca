"""Camadas de revisão. Os textos ficam fora da imagem calibrada."""

from functools import lru_cache
from textwrap import wrap

from . import ErroProcessamento
from .apresentacao import quadros
from .resultado import picos
from .video import anotar


FUNDO = "#101923"
TEXTO = "#f4f7ff"
SINAL = "#bdccdd"
DOCA = "#7ae7ef"
INCERTO = "#ffc981"
AVISO = "#ffad43"
REVISAO = "#e6a7ff"
MARCADOR = "#ff979f"
TRANSFERENCIA = "#74ed9b"
FECHADA = "#b9b9ff"
FLUXOS = {
    "nao_se_aplica": "não se aplica", "transferencia": "transferência",
    "sem_transferencia": "sem transferência", "ambiguo": "ambíguo",
    "nao_observavel": "não observável",
}
ZONAS = {"mesa": "mesa", "critica": "crítica", "circulacao": "circulação"}
TIPOS = {"espera_doca": "espera da doca", "permanencia": "permanência", "interacao": "interação"}
LARGURA = 580
PASSO = 23


def segundos(t):
    return f"{float(t):.3f}".rstrip("0").rstrip(".").replace(".", ",")


def relogio(t):
    minutos, ms = divmod(round(t * 1000), 60000)
    horas, minutos = divmod(minutos, 60)
    return f"{horas:02}:{minutos:02}:{ms//1000:02}.{ms%1000:03}"


def resumo(dados, vista):
    yield DOCA, f"RESUMO DO VÍDEO   /   {segundos(dados['duracao_s'])} s"
    maximos = picos(dados)
    for doca in dados["docas"]:
        nome = doca["id"]
        r = doca["resumo"]
        e = {k: segundos(v) for k, v in r["estado_s"].items()}
        pico = maximos[nome]
        rotulo = "rastro" if pico == 1 else "rastros simultâneos"
        yield TEXTO, f"Doca {nome}   /   Pico de {pico} {rotulo}"
        yield SINAL, f"Fechada {e['fechada']} s  |  Inconclusivo {e['inconclusivo']} s"
        yield SINAL, (f"Aberta com veículo {e['aberta_com_veiculo']} s  |  "
                      f"Sem veículo {e['aberta_sem_veiculo']} s")
        yield SINAL, (f"Espera {segundos(r['espera_s'])} s  |  Pausa com veículo "
                      f"{segundos(r['pausa_com_veiculo_s'])} s  |  Operação {segundos(r['operacao_s'])} s")
        visitas = [p for p in dados["presencas"] if p["doca_id"] == nome]
        maiores = []
        for zona, titulo in ZONAS.items():
            if zona == "mesa" and "mesa" not in vista["docas"][nome]:
                maiores.append("mesa sem calibração")
                continue
            maior = max((v["fim_s"] - v["inicio_s"] for p in visitas if p["zona"] == zona
                         for v in p["visitas"]), default=0)
            maiores.append(f"{titulo} {segundos(maior)} s")
        yield SINAL, (f"Ocupação {segundos(r['ocupacao_s'])} s  |  "
                      f"Simultânea {segundos(r['ocupacao_simultanea_s'])} s")
        yield TEXTO, "Maior visita por zona"
        yield SINAL, "  |  ".join(maiores)


def detalhes(o, marcador):
    if marcador:
        cor, titulo = MARCADOR, "MARCADOR DE FIM"
    elif o["decisao"] == "revisao":
        cor, titulo = REVISAO, "REVISÃO"
    else:
        cor, titulo = AVISO, "AVISO"
    visita = f" / {o['visita_id']}" if o["visita_id"] else ""
    yield cor, f"{titulo}  {o['id']}  |  {TIPOS[o['tipo']]}{visita}"
    tempo = f"Desde {segundos(o['inicio_s'])} s"
    if o["confirmacao_s"] is not None:
        exato = str(float(o["confirmacao_s"])).removesuffix(".0").replace(".", ",")
        tempo += f"  |  Confirmação em {exato} s"
    yield TEXTO, tempo
    if o["limite_inicio"] != "observado" or o["limite_fim"] != "observado":
        yield SINAL, f"Limites do trecho ({o['limite_inicio']} / {o['limite_fim']})"
    for sinal in o["sinais"]:
        yield SINAL, sinal
    c = o["confianca"]
    nivel = "média" if c["nivel"] == "media" else c["nivel"]
    justificativa = c["justificativa"].removeprefix("Estimativa heurística. ")
    yield cor, f"Confiança heurística {nivel}. {justificativa}"


def painel(t, cenas):
    yield TEXTO, f"{relogio(t)}    /    ANÁLISE LOCAL"
    for i, (nome, cena) in enumerate(cenas.items(), 1):
        linha = cena.linha
        porta, veiculo = linha["porta"], linha["veiculo"]
        estado = f"[{i}] Doca {nome}  |  Porta {porta}"
        if porta == "aberta":
            estado += "  |  " + {True: "com veículo", False: "sem veículo", None: "veículo incerto"}[veiculo]
        yield DOCA, estado
        fluxo = linha["fluxo"]
        cor = {"ambiguo": INCERTO, "nao_observavel": INCERTO, "transferencia": TRANSFERENCIA,
               "nao_se_aplica": FECHADA}.get(fluxo, TEXTO)
        yield cor, "Fluxo " + FLUXOS[fluxo]
        if cena.espera_desde is not None:
            yield TEXTO, f"Espera observada há {segundos(t - cena.espera_desde)} s"
        for sinal in linha["sinais"]:
            yield SINAL, sinal
        for p, v, m in cena.visitas:
            tempo = segundos(t - v["inicio_s"])
            movimento = {"pouco": "pouco movimento", "inconclusivo": "movimento incerto",
                         "deslocamento": "deslocamento"}[m["nivel"]]
            yield TEXTO, f"{p['rastro_id']} / {v['id']}  {ZONAS[p['zona']]}  {tempo} s  |  {movimento}"
            for sinal in m["sinais"]:
                yield SINAL, sinal
        for o in cena.ocorrencias:
            yield from detalhes(o, False)
        for o in cena.marcadores:
            yield from detalhes(o, True)


def localizar(desenho, quadro, vista, cenas, pontos, fonte):
    largura, altura = quadro
    for numero, (nome, cena) in enumerate(cenas.items(), 1):
        # Apenas os cantos superiores. A base e o interior do vão ficam livres.
        cor = DOCA
        if cena.ocorrencias:
            cor = REVISAO if cena.ocorrencias[0]["decisao"] == "revisao" else AVISO
        elif cena.marcadores:
            cor = MARCADOR
        for i, (x, y) in enumerate(vista["docas"][nome]["vao"][:2]):
            a, b = round(x * largura), round(y * altura)
            desenho.line([(a, b+12), (a, b), (a+12*(-1 if i else 1), b)], cor, width=3)
            if not i:
                texto = f"[{numero}]"
                desenho.text((min(a, largura - fonte.getlength(texto)), max(0, b-24)),
                             texto, fill=cor, stroke_width=2, stroke_fill=FUNDO, font=fonte)
        for rastro in {p["rastro_id"] for p, v, m in cena.visitas}:
            if rastro in pontos:
                x, y = pontos[rastro]
                a, b = round(x * largura), round(y * altura)
                desenho.ellipse((a-5, b-5, a+5, b+5), outline=cor, width=2)


def gravar(origem, destino, faixa, vista, dados, posicoes):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except (ImportError, OSError):
        raise ErroProcessamento("Instale Pillow para anotar o vídeo. Consulte o README.") from None

    for nome in ("consola.ttf", "DejaVuSansMono.ttf"):
        try:
            fonte = ImageFont.truetype(nome, 17)
            break
        except OSError:
            continue
    else:
        fonte = ImageFont.load_default(size=17)

    @lru_cache(maxsize=1024)
    def linhas(texto):
        limite = int((LARGURA - 40) / fonte.getlength("W"))
        return wrap(texto, width=limite)

    def escrever(itens, x, y, desenho=None):
        for cor, texto in itens:
            if cor in (DOCA, AVISO, REVISAO, MARCADOR):
                y += 8
            if desenho and cor not in (SINAL, TEXTO):
                desenho.rectangle((x+4, y, x+10, y+18), fill=cor)
            for linha in linhas(texto):
                if desenho:
                    desenho.text((x+18, y), linha, fill=cor, font=fonte)
                y += PASSO
        return y + 16

    largura, altura = faixa.quadro
    coluna = max(largura, LARGURA)
    # Dimensione a margem para o quadro com mais avisos simultâneos.
    totais = list(resumo(dados, vista))
    base = escrever(totais, 0, altura + 8)
    lateral = max(escrever(painel(t, cenas), coluna, 16) for t, cenas in quadros(dados, faixa))
    tamanho = ((coluna + LARGURA + 1) // 2 * 2, (max(base, lateral) + 1) // 2 * 2)
    modelo = Image.new("RGBA", tamanho, FUNDO)
    desenho = ImageDraw.Draw(modelo)
    desenho.rectangle((0, 0, largura-1, altura-1), fill=(0, 0, 0, 0))
    escrever(totais, 0, altura + 8, desenho)

    def camadas():
        for t, cenas in quadros(dados, faixa):
            imagem = modelo.copy()
            desenho = ImageDraw.Draw(imagem)
            escrever(painel(t, cenas), coluna, 16, desenho)
            localizar(desenho, faixa.quadro, vista, cenas, posicoes.get(t * faixa.escala) or {}, fonte)
            yield imagem.tobytes()

    anotar(origem, destino, faixa, dados["video_id"], tamanho, camadas())
