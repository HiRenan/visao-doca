"""Camadas de revisão. Só as marcas de localização ficam na imagem calibrada."""

from functools import lru_cache
from math import ceil, dist
from textwrap import wrap

from . import ErroProcessamento
from .apresentacao import quadros
from .geometria import faixas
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
LIMITES = {"observado": "observado", "lacuna": "com lacuna", "arquivo": "do arquivo"}
TIPOS = {"espera_doca": "espera da doca", "permanencia": "permanência", "interacao": "interação"}
LARGURA = 580
PASSO = 23
RAIO = 5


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
    else:
        tempo += f"  |  Fim em {segundos(o['fim_s'])} s"
    yield TEXTO, tempo
    if o["decisao"] == "revisao":
        yield SINAL, o["motivo"]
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
            yield SINAL, (f"{v['id']}  |  Início {LIMITES[v['limite_inicio']]}  |  "
                          f"Fim {LIMITES[v['limite_fim']]}")
            for sinal in m["sinais"]:
                yield SINAL, sinal
        for o in cena.ocorrencias:
            yield from detalhes(o, False)
        for o in cena.marcadores:
            yield from detalhes(o, True)


def livre(area, reservados):
    x0, y0, x1, y1 = area
    return all(x0 > direita or x1 < esquerda or y0 > fim or y1 < topo
               for esquerda, topo, direita, fim in reservados)


def rotulo(quadro, centro, comprimento, centros, reservados):
    """Prefira o próprio círculo como vizinho mais próximo do centro do texto."""
    largura, altura = quadro
    a, b = centro
    dx, dy = ceil(comprimento / 2) + 2, PASSO // 2
    coluna = max(dx, min(a, largura - dx))
    linha = max(dy, min(b, altura - dy))
    lados = a + dx + RAIO + 3, a - dx - RAIO - 3
    candidatos = []
    # Acima e abaixo do próprio círculo ou da base que contém o ponto.
    for esquerda, topo, direita, fim in reservados:
        if esquerda - dx <= a <= direita + dx and topo - dy <= b <= fim + dy:
            for y in (topo - dy - 3, fim + dy + 3):
                candidatos.extend((x, y) for x in (coluna, *lados))
    candidatos.extend((x, linha) for x in lados)

    livres = []
    for x, y in candidatos:
        if not (dx <= x <= largura - dx and dy <= y <= altura - dy):
            continue
        if not livre((x - dx, y - dy, x + dx, y + dy), reservados):
            continue
        distancia = dist((x, y), centro)
        vizinho = min((dist((x, y), outro) for outro in centros if outro != centro), default=float("inf"))
        if distancia < vizinho:
            # Evite o meio de dois pontos, mesmo quando o texto cabe entre eles.
            livres.append((vizinho - distancia < RAIO, distancia, (x, y)))
    if livres:
        _, _, (x, y) = min(livres, key=lambda c: c[:2])
        reservados.append((x - dx, y - dy, x + dx, y + dy))
        return (x, y), None

    # Num canto apertado, ligue o ID à borda sem cruzar outro círculo ou a base.
    for sentido in (1, -1):
        inicio = a + sentido * (RAIO + 1)
        fim = inicio + sentido * PASSO
        x = fim + sentido * dx
        texto = (x - dx, linha - dy, x + dx, linha + dy)
        traco = (min(inicio, fim), b, max(inicio, fim), b + 1)
        if (dx <= x <= largura - dx and dy <= linha <= altura - dy
                and livre(texto, reservados) and livre(traco, reservados)):
            reservados.extend((texto, traco))
            return (x, linha), [(inicio, b), (fim, b)]
    return None, None


def localizar(desenho, quadro, vista, cenas, pontos, fonte):
    largura, altura = quadro
    rastros = {}
    reservados = []
    for numero, (nome, cena) in enumerate(cenas.items(), 1):
        # Uma ocorrência sem visita localiza só o vão da própria doca.
        cores = {o["visita_id"]: MARCADOR for o in cena.marcadores}
        for o in cena.ocorrencias:
            cores[o["visita_id"]] = REVISAO if o["decisao"] == "revisao" else AVISO
        cor = cores.get(None, DOCA)
        vao = vista["docas"][nome]["vao"]
        for i, (x, y) in enumerate(vao[:2]):
            a, b = round(x * largura), round(y * altura)
            desenho.line([(a, b+12), (a, b), (a+12*(-1 if i else 1), b)], cor, width=3)
            if not i:
                texto = f"[{numero}]"
                desenho.text((min(a, largura - fonte.getlength(texto)), max(0, b-24)),
                             texto, fill=cor, stroke_width=2, stroke_fill=FUNDO, font=fonte)
        if pontos:
            xs, ys = zip(*faixas(vao)["base"])
            reservados.append((min(xs)*largura, min(ys)*altura, max(xs)*largura, max(ys)*altura))
        for p, v, _ in cena.visitas:
            rastro = p["rastro_id"]
            if rastro in pontos:
                rastros.setdefault(rastro, DOCA)
                if v["id"] in cores:
                    rastros[rastro] = cores[v["id"]]

    # Uma posição por rastro, mesmo em zonas sobrepostas. Priorize os cantos
    # com menos espaço, independentemente da ordem das visitas.
    centros = {r: (round(pontos[r][0] * largura), round(pontos[r][1] * altura)) for r in rastros}

    def prioridade(rastro):
        a, b = centros[rastro]
        return min(a, largura - a) + min(b, altura - b), a, b, rastro

    ordem = sorted(centros, key=prioridade)
    for rastro in ordem:
        a, b = centros[rastro]
        circulo = (a-RAIO, b-RAIO, a+RAIO, b+RAIO)
        reservados.append(circulo)
        desenho.ellipse(circulo, outline=rastros[rastro], width=2)
    for rastro in ordem:
        posicao, traco = rotulo(quadro, centros[rastro], fonte.getlength(rastro),
                                centros.values(), reservados)
        if traco:
            desenho.line(traco, rastros[rastro], width=2)
        if posicao:
            desenho.text(posicao, rastro, anchor="mm", fill=rastros[rastro],
                         stroke_width=2, stroke_fill=FUNDO, font=fonte)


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
