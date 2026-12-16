"""Medições heurísticas em uma grade percentual interna ao vão calibrado."""

from math import dist

import numpy as np

from .geometria import Transformacao, juntas_distribuidas


_GRADIENTE_MINIMO = 10
_CONTRASTE_MINIMO = 24


def menor_borda(pontos):
    return min(dist(p, q) for p, q in zip(pontos, pontos[1:] + pontos[:1]))


def limiar_borda(contraste):
    return max(_GRADIENTE_MINIMO, 0.18 * contraste)


class Grade:
    def __init__(self, vao, t: Transformacao):
        originais = [(x * t.quadro[0], y * t.quadro[1]) for x, y in vao]
        cantos = [t.projetar(p) for p in vao]
        self.menor = min(menor_borda(originais), menor_borda(cantos))
        self.tamanho = t.tamanho
        # Mesma interpolação das faixas da calibração, nos centros das células.
        a, b, c, d = np.asarray(cantos)
        u = (np.arange(3, 97) + 0.5) / 100
        topo = a + (b - a) * u[:, None]
        base = d + (c - d) * u[:, None]
        pontos = topo + (base - topo) * u[:, None, None]
        self.completa = bool(((pontos >= 0) & (pontos < t.tamanho)).all())
        self.x, self.y = np.moveaxis(pontos.astype(int), 2, 0)

    def medir(self, rgb: bytes) -> dict:
        medidas = {"menor_borda_px": self.menor, "grade_completa": self.completa}
        if self.menor < 48 or not self.completa:
            return medidas
        largura, altura = self.tamanho
        quadro = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
        r, g, b = quadro[self.y, self.x].astype(np.float32).transpose(2, 0, 1)
        luz = np.zeros((100, 100), dtype=np.float32)
        luz[3:97, 3:97] = 0.299 * r + 0.587 * g + 0.114 * b
        iluminacao, contraste_painel = medir_luz(luz)
        medidas.update(iluminacao)
        limiar = limiar_borda(medidas["contraste"])
        # Não deixar sombras ou marcações de fora da margem entrarem nas diferenças.
        gx = np.zeros_like(luz)
        gy = np.zeros_like(luz)
        gx[3:97, 4:96] = luz[3:97, 5:97] - luz[3:97, 3:95]
        gy[4:96, 3:97] = luz[5:97, 3:97] - luz[3:95, 3:97]
        dx, dy = np.abs(gx), np.abs(gy)
        direcao_horizontal = dy > 2 * dx
        horizontais_contorno = (dy >= limiar) & direcao_horizontal
        horizontais_painel = (dy >= limiar_borda(contraste_painel)) & direcao_horizontal
        verticais = (dx >= limiar) & (dx > 2 * dy)
        bordas = (dx >= limiar) | (dy >= limiar)
        profundidade = medir_profundidade(luz, gx, gy, limiar)
        ha_profundidade = profundidade["par_principal_valido"] or "par_alternativo" in profundidade
        medidas.update({
            "densidade_bordas": [float(bordas[a:b, 3:97].mean()) for a, b in ((3, 56), (56, 83))],
            "painel": medir_painel(horizontais_contorno, horizontais_painel, gy, luz,
                                   medidas["regioes"], ha_profundidade),
            **profundidade,
            "contorno": contorno(horizontais_contorno, verticais, gy),
            **detalhes_fundo(bordas[:, 3:97]),
        })
        return medidas


def medir_luz(luz):
    """Separe o contraste usado nas juntas das medidas publicadas do vão."""
    def contraste(regiao):
        minimo, maximo = np.percentile(regiao, [1, 99])
        return float(maximo - minimo)

    regioes = {}
    for nome, x in (("esquerda", slice(3, 20)), ("centro", slice(20, 80)), ("direita", slice(80, 97))):
        for faixa, y in (("painel", slice(3, 85)), ("base", slice(85, 97))):
            parte = luz[y, x]
            regioes[faixa + "_" + nome] = {
                "contraste": contraste(parte),
                "extremos": float(((parte <= 4) | (parte >= 251)).mean()),
            }
    p1, p10, p90, p95, p99 = np.percentile(luz[3:97, 3:97], [1, 10, 90, 95, 99])
    # Descarte os 10% ou 5% mais claros só se ainda houver contraste
    # suficiente sem as marcas escuras esparsas. Mantenha P1 para as juntas.
    claro_painel = next((p for p in (p90, p95) if p - p10 >= _CONTRASTE_MINIMO), p99)
    return {"contraste": float(p99 - p1), "regioes": regioes}, float(claro_painel - p1)


def alargar(mascara):
    """Aceitar um desvio transversal de uma célula ao medir o apoio."""
    ampliada = mascara.copy()
    ampliada[1:] |= mascara[:-1]
    ampliada[:-1] |= mascara[1:]
    return ampliada


def centros_faixas(linhas, bases_ocupadas=()):
    # O gradiente e a tolerância podem espalhar a mesma transição por
    # várias linhas. Cada faixa contínua tem uma única linha central.
    limites = np.flatnonzero(np.diff(linhas, prepend=False, append=False)).tolist()
    centros = []
    for inicio, fim in zip(limites[::2], limites[1::2]):
        # Uma faixa lateral mais larga pode incluir o fechamento já
        # identificado com apoio central. Não a reutilize como junta.
        if not any(inicio <= base < fim for base in bases_ocupadas):
            centros.append((inicio + fim - 1) // 2)
    return centros


def juntas_painel(centros):
    elegiveis = [y for y in centros if 8 <= y <= 83]
    juntas = []
    for y in elegiveis:
        if not juntas or y - juntas[-1] >= 7:
            juntas.append(y)
    # Os centros vêm em ordem. Avançar só a última junta maximiza
    # a extensão sem reduzir o espaço entre as juntas escolhidas.
    if len(juntas) >= 3:
        juntas[-1] = elegiveis[-1]
    return juntas


def limiar_base(luz):
    # Uma faixa pode ter uma subida e uma descida. Outra transição no
    # mesmo sentido indica que o contraste da coluna mistura estruturas.
    passos = np.diff(luz[84:97], axis=0)
    subidas = np.count_nonzero(passos >= _GRADIENTE_MINIMO, axis=0)
    descidas = np.count_nonzero(passos <= -_GRADIENTE_MINIMO, axis=0)
    # Sob iluminação desigual admita um nível a menos na borda somente
    # se a própria coluna atingir o contraste necessário sem outra faixa.
    suficiente = np.ptp(luz[85:97], axis=0) >= _CONTRASTE_MINIMO
    tolerancia = (subidas <= 1) & (descidas <= 1) & suficiente
    return np.where(tolerancia, _CONTRASTE_MINIMO - 1, _CONTRASTE_MINIMO)


def bordas_base(luz, gy, pares):
    """Confira a transição comum aos dois gradientes que apoiam a base."""
    # As bordas em 84–95 podem participar dos pares 83/84 até 94/95.
    # A linha 96 tem luminância válida, mas já não tem gradiente.
    inicio, fim = 83, 96
    gradientes = gy[inicio:fim]
    passo = np.diff(luz[inicio:fim], axis=0)
    modulo = np.abs(passo)
    comuns = pares[inicio:fim - 1] & (passo * gradientes[:-1] > 0) & (modulo >= _GRADIENTE_MINIMO)
    limiar = limiar_base(luz)

    def extremos(passos, duplas):
        # Alinhe as diferenças de uma e duas células pelo ponto de chegada.
        pontos = passos >= _GRADIENTE_MINIMO
        pontos[1:] |= duplas >= _GRADIENTE_MINIMO
        return pontos

    def contexto(a, b, sentido, *, acima):
        # Percorra cada lado a partir do passo comum, sem incluí-lo.
        # Oriente a luz para que a volta do patamar seja sempre decrescente.
        # Acima há uma célula para completar a queda, duas para a volta
        # e uma para conferir seu apoio. Só os passos da busca iniciam bordas.
        duplas = gy[a + 1:b] * sentido
        if acima:
            niveis = luz[a - 4:b + 1][::-1] * -sentido
            duplas = duplas[::-1]
        else:
            niveis = luz[a:b + 1] * sentido
        passos = np.diff(niveis[:b - a + 1], axis=0)
        return niveis, passos, duplas, extremos(-passos, -duplas)

    def fundo_sustentado(distancia, inversao, oposto, salto):
        # Use a extensão de um gradiente (três células) nos dois lados.
        # Na saída da outra marca, o primeiro salto pode parar a meio caminho.
        # Tome o menor contraste com o patamar nas três primeiras amostras.
        niveis, _, _, saidas = oposto
        apos = np.logical_or.accumulate(saidas, axis=0)
        primeiras = apos.copy()
        primeiras[3:] &= ~apos[:-3]
        perfil = salto + (niveis[1:] - niveis[0])
        contrastes = perfil[:len(saidas)]
        referencia = np.min(contrastes, axis=0, where=primeiras, initial=np.inf)

        def no_fundo(valores):
            return (valores >= limiar) & (np.abs(valores - referencia) < _GRADIENTE_MINIMO)

        # A saída pode continuar depois de um trecho plano. Só separe
        # outra queda se a luz já voltou à ponta externa do gradiente
        # com contraste suficiente. Uma nova subida também encerra a saída.
        minimo = np.minimum.accumulate(np.where(apos, contrastes, np.inf), axis=0)
        ponta = contrastes[0]
        voltou = apos & (contrastes <= ponta) & (contrastes >= limiar)
        alcancou = np.logical_or.accumulate(voltou, axis=0)
        nova_queda = alcancou & (ponta - contrastes >= _GRADIENTE_MINIMO)

        # Fundo, entrada, vale e volta em um ou dois passos. A amostra
        # seguinte, se ainda na grade, só pode vetar um pico isolado.
        transicao = perfil[:len(saidas) + 3]
        antes, vale = transicao[:-3], transicao[2:-1]
        volta = no_fundo(transicao[3:])
        seguintes = perfil[4:]
        volta[:len(seguintes)] &= seguintes >= limiar
        depois = np.where(volta, transicao[3:], -np.inf)
        depois[:-1] = np.maximum(depois[:-1], depois[1:])
        suave = no_fundo(antes) & (np.minimum(antes, depois) - vale >= _GRADIENTE_MINIMO)
        # Delimite a nova queda desde a entrada, uma célula antes do vale.
        n = min(len(suave), len(nova_queda) - 1)
        nova_queda[1:n + 1] |= alcancou[:n] & suave[:n]

        outra_marca = nova_queda | (contrastes - minimo >= _GRADIENTE_MINIMO)
        retorno = apos & ~np.logical_or.accumulate(outra_marca, axis=0)
        insuficiente = (retorno & (contrastes < limiar)).any(axis=0)

        # Uma luz espessa também pode ter tom estável. Exija o mesmo
        # fundo antes da inversão, com contraste suficiente nos dois lados.
        apoio = no_fundo(distancia) & ~np.logical_or.accumulate(inversao, axis=0)
        sustentado = (apoio[:-2] & apoio[1:-1] & apoio[2:]).any(axis=0)
        return saidas[:-2].any(axis=0) & (referencia >= limiar) & ~insuficiente & sustentado

    def avaliar(lado, oposto, salto):
        niveis, passos, duplas, saidas = lado

        # Um patamar ou uma inversão encerra a transição desse lado.
        continuos = np.logical_and.accumulate(passos > 0, axis=0)
        outra = np.sum(passos, axis=0, where=continuos) >= _GRADIENTE_MINIMO

        # Conte só a primeira volta contínua depois do patamar.
        patamar = np.logical_and.accumulate(passos == 0, axis=0)
        volta = np.logical_and.accumulate(patamar | (passos < 0), axis=0)
        total = -np.sum(passos, axis=0, where=volta)
        propria = patamar[0] & (total >= limiar)
        if propria.any():
            # Só o último ponto do patamar precede um passo não nulo.
            primeiro = -np.sum(passos[1:], axis=0, where=patamar[:-1])
            # A inversão deve chegar a um tom distinto dos dois extremos.
            # Se a volta já se sustentou no fundo, a inversão é de outra faixa.
            distancia = niveis[0] - niveis[1:len(passos) + 1]
            fundo = (distancia >= _GRADIENTE_MINIMO) & (total - distancia >= _GRADIENTE_MINIMO)
            inversao = extremos(passos, duplas) & fundo
            vizinha = (primeiro < limiar) & (total - primeiro >= _GRADIENTE_MINIMO) & inversao.any(axis=0)
            if (propria & vizinha).any():
                propria &= ~vizinha | fundo_sustentado(distancia, inversao, oposto, salto)
        return saidas.any(axis=0), outra, propria

    contraste = np.abs(gradientes)
    fortes = contraste >= limiar
    outro = np.maximum(contraste[:-1], contraste[1:]) - modulo
    soma = (fortes[:-1] | fortes[1:]) & (modulo < limiar)
    # Limite a busca à altura da base para evitar juntas distantes.
    alcance = len(passo)
    for i in np.flatnonzero((comuns & soma).any(axis=1)):
        y = inicio + i
        sentido = np.sign(passo[i])
        superior = contexto(y - alcance, y, sentido, acima=True)
        inferior = contexto(y + 1, min(y + 1 + alcance, fim), sentido, acima=False)
        antes, acima, base_acima = avaliar(superior, inferior, modulo[i])
        depois, abaixo, base_abaixo = avaliar(inferior, superior, modulo[i])
        # Mantenha o veto dos dois saltos diretos. Para uma transição
        # suavizada, confira a contribuição do mesmo lado da borda.
        combinada = (outro[i] >= _GRADIENTE_MINIMO)
        combinada |= fortes[i] & acima & ~base_abaixo
        combinada |= fortes[i + 1] & abaixo & ~base_acima
        comuns[i] &= ~(soma[i] & combinada & antes & depois)

    # A última borda só pode receber apoio do par 94/95.
    comuns[:-1] |= comuns[1:]
    return comuns & fortes[1:]


def medir_painel(fortes, candidatas, gy, luz, regioes, profundidade):
    original = painel(alargar(fortes))
    # Uma marca intermediária pode fundir faixas já distintas. Preserve
    # o conjunto inteiro, inclusive a separação entre juntas e base.
    if (juntas_distribuidas(original["juntas_y"])
            or (original["base_continua"] and juntas_distribuidas(original["juntas_laterais_y"]))
            or np.array_equal(fortes, candidatas)):
        return original

    # Uma transição larga produz dois gradientes consecutivos no mesmo
    # sentido. Um risco de uma célula produz dois isolados e opostos.
    bordas = np.abs(gy) >= _GRADIENTE_MINIMO
    pares = bordas[:-1] & bordas[1:] & (gy[:-1] * gy[1:] > 0)
    duplas = np.zeros_like(candidatas)
    duplas[:-1] |= pares
    duplas[1:] |= pares
    base_visivel = all(
        regioes["base_" + lado]["contraste"] >= _CONTRASTE_MINIMO
        for lado in ("esquerda", "centro", "direita")
    )
    apoio = alargar(candidatas)
    espessas = alargar(candidatas & duplas)
    sustentadas = 2 * espessas.sum(axis=1) >= apoio.sum(axis=1)
    recuperado = painel(apoio & sustentadas[:, None], base_visivel=base_visivel)
    # O apoio parcial ainda pode contradizer uma abertura. Preserve essa
    # evidência quando não há um possível fechamento a verificar.
    if (profundidade or not recuperado["base_continua"]
            or not juntas_distribuidas(recuperado["juntas_y"])):
        return recuperado

    # Só os pontos espessos contam para o apoio em cada região. Confira
    # a borda da própria base antes de aplicar a tolerância de uma célula.
    locais = candidatas & duplas
    locais[84:96] &= bordas_base(luz, gy, pares)
    return painel(alargar(locais))


def painel(horizontais, *, base_visivel=True):
    apoio = np.array([horizontais[:, a:b].mean(axis=1) for a, b in ((3, 20), (20, 80), (80, 97))])
    esquerda, direita = apoio[0] >= 0.75, apoio[2] >= 0.75
    completas = centros_faixas(esquerda & (apoio[1] >= 0.85) & direita)
    faixas_base = [y for y in completas if 85 <= y < 97]
    bases = faixas_base if base_visivel else []

    def perto_do_centro(lado):
        # Exija apoio na mesma linha, a até uma célula do centro de
        # cada faixa. Só a sobreposição das pontas pode ser acidental.
        centros = np.zeros_like(lado)
        centros[centros_faixas(lado, faixas_base)] = True
        return lado & alargar(centros)

    alinhadas = perto_do_centro(esquerda) & perto_do_centro(direita)
    juntas_laterais = juntas_painel(centros_faixas(alinhadas))
    return {
        "juntas_y": juntas_painel(completas),
        "juntas_laterais_y": juntas_laterais,
        "apoio_juntas_laterais": apoio[:, juntas_laterais].T.tolist(),
        "bases_y": bases,
        "apoio_maximo": apoio[:, 8:84].max(axis=1).tolist(),
        "apoio_base": apoio[:, 85:97].max(axis=1).tolist(),
        "base_continua": bool(bases),
    }


def componentes(mascara, *, diagonais):
    """Numere regiões conectadas, reservando zero para fora da máscara."""
    # Cada trecho horizontal começa com um número próprio.
    inicios = mascara.copy()
    inicios[:, 1:] &= ~mascara[:, :-1]
    trechos = np.cumsum(inicios).reshape(mascara.shape) * mascara
    acima, abaixo = trechos[:-1], trechos[1:]
    pares = [(acima, abaixo)]
    if diagonais:
        pares.extend([(acima[:, 1:], abaixo[:, :-1]), (acima[:, :-1], abaixo[:, 1:])])

    # Basta um contato por sobreposição entre dois trechos de linhas vizinhas.
    origens, destinos = [], []
    for a, b in pares:
        contato = (a != 0) & (b != 0)
        contato[:, 1:] &= ~contato[:, :-1]
        origens.append(a[contato])
        destinos.append(b[contato])
    origem, destino = np.concatenate(origens), np.concatenate(destinos)

    # Una os grupos pelo menor número até todos os pares concordarem.
    grupo = np.arange(inicios.sum() + 1)
    while True:
        a, b = grupo[origem], grupo[destino]
        if np.array_equal(a, b):
            return grupo[trechos]
        np.minimum.at(grupo, np.maximum(a, b), np.minimum(a, b))
        grupo = grupo[grupo]  # Encurte os caminhos até o representante.


def bordas_externas(bordas):
    # Quatro vizinhos impedem cruzar uma borda fechada pela diagonal.
    regioes = componentes(~bordas, diagonais=False)
    lados = np.zeros(regioes.max() + 1, dtype=int)
    for lado in (regioes[0], regioes[-1], regioes[:, 0], regioes[:, -1]):
        lados[np.unique(lado)] += 1
    lados[0] = 0
    # Um único lado pode completar o contorno de uma obstrução cortada.
    # A moldura inclui as próprias bordas que chegam ao limite da grade.
    exterior = np.pad(lados[regioes] >= 2, 1, constant_values=True)
    return bordas & (
        exterior[:-2, 1:-1] | exterior[2:, 1:-1]
        | exterior[1:-1, :-2] | exterior[1:-1, 2:]
    )


def detalhes_fundo(bordas):
    # Siga os contornos pelo vão interno inteiro antes de medir o fundo.
    margem = 3
    grade = bordas[margem:-margem]
    contornos = componentes(grade, diagonais=True)
    expostos = np.zeros(contornos.max() + 1, dtype=bool)
    expostos[contornos[bordas_externas(grade)]] = True

    tercos = np.array_split(contornos[10 - margem:50 - margem], 3, axis=1)
    contagem = np.array([np.bincount(p.ravel(), minlength=len(expostos)) for p in tercos])
    # Cada contorno exposto contribui apenas no terço em que predomina.
    maiores = contagem == contagem.max(axis=0)
    unicos = expostos & (maiores.sum(axis=0) == 1)
    independentes = (contagem * maiores * unicos).sum(axis=1)
    return {
        "detalhe_fundo": [float((p != 0).mean()) for p in tercos],
        "detalhe_independente": [int(n) / p.size for n, p in zip(independentes, tercos)],
    }


# Retas em meia imagem, a partir de x na linha 82. Espelhar a direita permite
# comparar os dois lados com a mesma família de inclinações.
_X, _INCLINACAO = np.meshgrid(np.arange(3, 50), np.arange(5, 23) / 20)
_DENTRO = _X + 26 * _INCLINACAO < 50
_X, _INCLINACAO = _X[_DENTRO], _INCLINACAO[_DENTRO]
_Y = np.arange(56, 97)
_COLUNAS = np.rint(_X[:, None] + (82 - _Y) * _INCLINACAO[:, None]).astype(int)
_VALIDAS = (_COLUNAS >= 3) & (_COLUNAS < 50)
_INDICES = np.clip(_COLUNAS, 3, 49) - 3
_APOIO_MINIMO = 0.8
_SEPARACAO_MINIMA = 40


def obliqua(bordas, direita=False):
    if direita:
        bordas = bordas[:, ::-1]
    # O apoio fora da metade ou do vão vale zero, inclusive na extensão até a base.
    meia = bordas[:, 3:50]
    pontos = alargar(alargar(meia.T)).T
    apoio = pontos[_Y, _INDICES] & _VALIDAS
    # Em empates de cobertura, preferir a reta com mais pontos exatos.
    exatos = meia[_Y, _INDICES] & _VALIDAS
    contagem = apoio[:, :27].sum(axis=1)
    pontuacao = contagem * 28 + exatos[:, :27].sum(axis=1)

    def reta(i):
        x = int(_X[i])
        return {
            "x82": 99 - x if direita else x,
            "inclinacao": float(_INCLINACAO[i]) * (1 if direita else -1),
            "apoio": float(contagem[i] / 27),
            "apoio_base": float(apoio[i, 29:].mean()),
        }

    melhor = reta(pontuacao.argmax())
    if melhor["apoio"] < _APOIO_MINIMO:
        return melhor, None
    # Na metade espelhada o menor x também é o mais externo.
    x = _X[contagem >= 27 * _APOIO_MINIMO].min()
    externa = reta(np.where(_X == x, pontuacao, -1).argmax())
    return melhor, externa


def obliquas(bordas_esq, bordas_dir):
    esquerda, externa_esq = obliqua(bordas_esq)
    direita, externa_dir = obliqua(bordas_dir, direita=True)
    medidas = {"esquerda": esquerda, "direita": direita, "par_principal_valido": False}
    if externa_esq is None or externa_dir is None:
        return medidas
    # O par mais afastado basta para testar se existe uma combinação válida.
    if direita["x82"] - esquerda["x82"] >= _SEPARACAO_MINIMA:
        medidas["par_principal_valido"] = True
    elif externa_dir["x82"] - externa_esq["x82"] >= _SEPARACAO_MINIMA:
        medidas["par_alternativo"] = {"esquerda": externa_esq, "direita": externa_dir}
    return medidas


def medir_profundidade(luz, gx, gy, limiar):
    """Confira a direção em uma vizinhança maior se só uma reta teve apoio."""
    dx = np.abs(gx)
    fortes = dx >= limiar

    def inclinadas(vertical):
        dy = np.abs(vertical)
        return fortes & (dy >= 0.15 * dx) & (dy <= 1.5 * dx)

    locais = inclinadas(gy)
    medidas = obliquas(locais & (gx * gy > 0), locais & (gx * gy < 0))
    falta_esq = medidas["esquerda"]["apoio"] < _APOIO_MINIMO
    falta_dir = medidas["direita"]["apoio"] < _APOIO_MINIMO
    if falta_esq == falta_dir:
        return medidas

    # Em uma borda pouco inclinada há degraus com várias linhas na mesma
    # coluna. Dobre a distância vertical sem misturar o exterior da grade.
    longo = gy.copy()
    longo[56:95] = (luz[58:97] - luz[54:93]) / 2
    sentido = gx * longo < 0 if falta_dir else gx * longo > 0
    candidatas = inclinadas(longo) & sentido
    metade = slice(50, 97) if falta_dir else slice(3, 50)
    if candidatas[56:83, metade].any(axis=1).mean() < _APOIO_MINIMO:
        return medidas
    reta, _ = obliqua(candidatas, direita=falta_dir)
    if reta["apoio"] < _APOIO_MINIMO:
        return medidas
    lado = "direita" if falta_dir else "esquerda"
    par = {**medidas, lado: reta}
    if par["direita"]["x82"] - par["esquerda"]["x82"] < _SEPARACAO_MINIMA:
        return medidas
    if mesmo_piso(par, luz, gx, gy, fortes, limiar):
        par["par_principal_valido"] = True
        return par
    return medidas


def contorno_piso(par, luz, gx, gy, sentido, limiar):
    """Siga as laterais até o fundo e ligue-as só pela borda entre as pontas."""
    y = np.arange(83)
    x = np.arange(luz.shape[1])

    def lateral(linha, sinal):
        previsto = linha["x82"] + (y - 82) * linha["inclinacao"]
        perto = np.abs(x - previsto[:, None]) <= 2
        return previsto, perto & (gx[:83] * sinal >= limiar)

    e, esquerda = lateral(par["esquerda"], sentido)
    d, direita = lateral(par["direita"], -sentido)
    # Parta da primeira linha da busca. Uma faixa no meio das retas
    # não pode servir de fundo nem ligar trechos separados das laterais.
    ambas = esquerda.any(axis=1) & direita.any(axis=1)
    fundo = np.flatnonzero(~ambas[:_Y[0] + 1]).max(initial=2) + 1
    if fundo <= 3 or fundo > _Y[0]:
        return None
    a, b = e[fundo], d[fundo]
    interior = (x > a + 2) & (x < b - 2)
    if not interior.any():
        return None

    # A primeira linha pode ser uma faixa. Compare os tons acima com
    # todo o intervalo observado em cada coluna até o fim das laterais.
    piso = luz[fundo + 1:83, interior]
    acima = luz[3:fundo, interior]
    distinto = (piso.min(axis=0) - acima >= limiar) | (acima - piso.max(axis=0) >= limiar)
    if (distinto.mean(axis=1) <= 0.5).any():
        return None

    # Uma travessa pode mudar de polaridade ao cruzar as laterais.
    topo = slice(fundo - 1, fundo + 2)
    prolongamento = (np.abs(gy[topo]) >= limiar).any(axis=0)
    fora = ((x >= 3) & (x < a - 2), (x < 97) & (x > b + 2))
    if all(prolongamento[lado].mean() >= _APOIO_MINIMO for lado in fora):
        return None

    laterais = esquerda | direita
    laterais[:fundo] = False
    entre = (x >= a - 2) & (x <= b + 2)
    laterais[topo] |= entre & (gy[topo] * sentido >= limiar)
    return componentes(laterais, diagonais=True)


def mesmo_piso(par, luz, gx, gy, fortes, limiar):
    # As primeiras transições vistas do centro devem acompanhar as duas
    # retas e delimitar a mesma superfície, sem outra borda entre elas.
    y = _Y[:27]
    e = 49 - fortes[y, 49::-1].argmax(axis=1)
    d = 50 + fortes[y, 50:].argmax(axis=1)

    def acompanha(x, linha):
        previsto = linha["x82"] + (y - 82) * linha["inclinacao"]
        return np.abs(x - previsto) <= 2

    comuns = acompanha(e, par["esquerda"]) & acompanha(d, par["direita"])
    comuns &= fortes[y, e] & fortes[y, d] & (gx[y, e] * gx[y, d] < 0)
    # Se forem só faixas de tinta, o tom central volta logo após a marca.
    # Exija o mesmo sentido de contraste na maioria de cada lado externo.
    sinal = np.sign(gx[y, e])
    contraste = (luz[y, 50, None] - luz[y, 3:97]) * sinal[:, None] >= limiar
    x = np.arange(3, 97)
    for fora in (x < e[:, None], x > d[:, None]):
        comuns &= 2 * (contraste & fora).sum(axis=1) > fora.sum(axis=1)
    sentido = np.sign(sinal[comuns].sum())
    comuns &= sinal == sentido
    if comuns.mean() < _APOIO_MINIMO:
        return False

    contornos = contorno_piso(par, luz, gx, gy, sentido, limiar)
    if contornos is None:
        return False
    grupos = contornos[y, e]
    comuns &= (grupos != 0) & (grupos == contornos[y, d])
    ids, contagens = np.unique(grupos[comuns], return_counts=True)
    if contagens.max(initial=0) < len(y) * _APOIO_MINIMO:
        return False

    # A tolerância de duas células pode ajustar a reta mínima até a uma
    # junta quase vertical. Confira a inclinação dos pontos observados
    # por mínimos quadrados, usando só as linhas desse contorno e sinal.
    comuns &= grupos == ids[contagens.argmax()]
    altura = y[comuns] - y[comuns].mean()
    minimo = _INCLINACAO.min() * (altura @ altura)
    return min(altura @ -e[comuns], altura @ d[comuns]) >= minimo


def apoio_com_tolerancia(bordas):
    # Exigir metade da linha na posição exata antes de aceitar desvios.
    exato = bordas.mean(axis=1)
    return np.where(exato >= 0.5, alargar(bordas).mean(axis=1), exato)


def contorno(horizontais, verticais, gy):
    # Em duas bordas igualmente fortes escolher sempre a mais externa.
    colunas = apoio_com_tolerancia(verticais[28:79].T)
    x0 = 6 + int(colunas[6:26].argmax())
    x1 = 94 - int(colunas[94:74:-1].argmax())
    faixa = horizontais[:, x0:x1 + 1]
    linhas = apoio_com_tolerancia(faixa)
    y0 = 5 + int(linhas[5:29].argmax())
    y1 = 93 - int(linhas[93:79:-1].argmax())
    # Verificar os quatro encontros, não só o comprimento dos lados isolados.
    cantos = all(
        horizontais[y - 1:y + 2, x - 2:x + 3].any() and verticais[y - 2:y + 3, x - 1:x + 2].any()
        for x in (x0, x1) for y in (y0, y1)
    )
    # Uma obstrução pode criar uma única transição no lugar da soleira.
    # Procurar também a outra borda da faixa, com sentido oposto.
    sinal = gy[:, x0:x1 + 1]
    positiva = alargar(faixa & (sinal > 0))
    negativa = alargar(faixa & (sinal < 0))
    retorno = max(
        float(((positiva[y] & negativa[y1]) | (negativa[y] & positiva[y1])).mean())
        for y in range(80, 97) if 2 <= abs(y - y1) <= 10
    )
    return {
        "x0": x0, "x1": x1, "y0": y0, "y1": y1,
        "laterais": [float(colunas[x0]), float(colunas[x1])],
        "travessas": [float(linhas[y0]), float(linhas[y1])],
        "cantos": cantos, "borda_oposta_soleira": retorno,
    }
