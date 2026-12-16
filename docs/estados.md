# Ensaio de estados das docas em CPU

O módulo experimental `visao_doca.estados` mede a estrutura visível no vão de cada doca em todos os quadros de um MP4 local. O resultado é um diagnóstico em JSONL para conferir os sinais, a persistência e as lacunas. Os controles sintéticos mostraram uma limitação importante. **Em uma das vistas, o baú e um corredor com degrau deram a mesma leitura de porta aberta com veículo incerto.** A avaliação em câmeras depende de calibração conferida e referência humana independente.

O ensaio não avalia transferência, pessoas ou alertas. Um compartimento visível pode estar parado. O vídeo com relógio e o JSON 1.0 de `processar` e o JSONL de pessoas de `observar` permanecem independentes.

## Reproduzir os exemplos e o contraexemplo do corredor

Use o [ambiente do projeto](../README.md#verificar-o-ambiente), o FFmpeg com os filtros descritos em [observações locais](observacoes.md) e NumPy. Pillow só é necessário aqui para desenhar os exemplos. O ensaio dispensa modelos e ONNX Runtime. As versões usadas foram Python 3.13.5, FFmpeg e FFprobe 8.0.1, NumPy 2.2.1 e Pillow 11.3.0. A ajuda funciona só com a biblioteca padrão.

Na raiz do projeto, rode em PowerShell. Cada execução cria uma pasta temporária nova fora do repositório.

```powershell
python -m visao_doca.estados --help
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("ensaio docas " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
python -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from cenas_docas import duas_docas; from reserva_docas import reserva; p = Path(sys.argv[1]); duas_docas(p/'duas.mp4', p/'duas.json'); reserva(p/'reserva.mp4', p/'reserva.json')" "$pasta"
python -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from reserva_docas import corredor; p = Path(sys.argv[1]); corredor(p/'corredor.mp4', p/'corredor.json')" "$pasta"
python -m visao_doca.estados "$pasta/duas.mp4" --camera ensaio --config "$pasta/duas.json" --saida "$pasta/duas.jsonl"
python -m visao_doca.estados "$pasta/reserva.mp4" --camera vista --config "$pasta/reserva.json" --saida "$pasta/reserva.jsonl"
python -m visao_doca.estados "$pasta/corredor.mp4" --camera vista --config "$pasta/corredor.json" --saida "$pasta/corredor.jsonl"
$linhas = Get-Content -LiteralPath "$pasta/duas.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json }
$reserva = Get-Content -LiteralPath "$pasta/reserva.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json }
$corredor = Get-Content -LiteralPath "$pasta/corredor.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json }
$linhas[-2].intervalos | Format-Table inicio_s, fim_s, porta, veiculo, confirmacao_porta_s, confirmacao_veiculo_s
$linhas[-1].estado_pts | Format-List
($linhas | Where-Object { $_.tempo_s -eq 2.6 }).docas.A | ConvertTo-Json -Depth 8
$reserva[-1].estado_s | Format-List
$corredor[-1].intervalos | Format-Table inicio_s, fim_s, porta, veiculo, confirmacao_veiculo_s
[pscustomobject]@{
    Veiculo_2_6s = ($linhas | Where-Object { $_.tempo_s -eq 2.6 }).docas.A.medidas.contorno.borda_oposta_soleira
    Bau_2s = ($reserva | Where-Object { $_.tempo_s -eq 2 }).docas.D.medidas.contorno.borda_oposta_soleira
    Original_0s = ($corredor | Where-Object { $_.tempo_s -eq 0 }).docas.D.medidas.contorno.borda_oposta_soleira
    Claro_1s = ($corredor | Where-Object { $_.tempo_s -eq 1 }).docas.D.medidas.contorno.borda_oposta_soleira
    Original_2s = ($corredor | Where-Object { $_.tempo_s -eq 2 }).docas.D.medidas.contorno.borda_oposta_soleira
} | Format-List
python -m unittest discover -s tests -p "*estados.py" -v
```

Use a [calibração existente](observacoes.md#como-calibrar-uma-vista). O comando exige um arquivo novo em diretório existente. Retorna 0 em caso de sucesso, 1 para falha de execução e 2 para uso inválido. Só publica o diagnóstico após conferir a decodificação até o último quadro. Guarde os arquivos localmente, fora do Git. Mesmo sem imagens ou caminhos, o JSONL contém identificadores e geometria da câmera.

### O que conferir no primeiro exemplo

A origem é 36 000 passos em uma escala de 30 000 passos/s. O primeiro quadro aparece em 0 s no ensaio. Há 43 quadros com espaçamentos irregulares. Cada doca deve somar exatamente 147 000 passos, ou 4,9 s.

| Doca | Fechada | Aberta com veículo | Aberta sem veículo | Inconclusivo |
| --- | ---: | ---: | ---: | ---: |
| A | 0,9 s | 0,8 s | 1,5 s | 1,7 s |
| B | 0 s | 4,3 s | 0 s | 0,6 s |

Na doca A, a passagem entre 1,7 e 1,9 s encobre uma aresta. A abertura volta a ser visível em 1,9 s e se confirma em 2,4 s. O compartimento aparece em 2,6 s e se confirma em 3,1 s. Aos 3,4 s a porta continua visível e o veículo fica incerto. Ambas as docas têm uma lacuna de 3,5 a 4,1 s. Em A, o painel visto nos últimos 0,2 s fica sem confirmação. Na doca B, o compartimento permanece visível dos dois lados da lacuna.

### O que conferir no exemplo de reserva

As nove cenas duram 1 s cada e usam outra projeção, espaçamento, cores e resolução. Ficaram separadas dos ajustes. O painel ocupou 1 s de porta fechada. Dos **8 s inconclusivos**, 5 s ainda tiveram abertura visível com veículo incerto. São o pátio, o baú, o baú com a lateral coberta, o piso sem contexto e o corredor com degrau. A porta ficou inconclusiva no painel obstruído, na moldura sem profundidade e no reflexo.

O baú completo continuou sem confirmação. Também se perdeu 1 s de pátio livre. Nessa projeção, as bordas se unem e parte do detalhe fica dentro de outros contornos. No primeiro quadro do pátio, o detalhe bruto foi de 27,9%, 26,5% e 21,0% nos três terços. O detalhe independente foi de 24,4%, 0% e 0%. O pátio detalhado da doca A no primeiro exemplo manteve a leitura de abertura sem veículo.

O recorte influencia a separação das bordas na redução. Com o mesmo vídeo e os mesmos vértices, a leitura anterior reconheceu o pátio em um de seis recortes. Ao excluir contornos internos, esse único acerto também se perdeu. Com `area_util` igual a `[0.025, 0.02, 0.975, 1]` e redução para 640 × 371, o detalhe independente à esquerda caiu de 4,30% para 0,78% no primeiro quadro. Nos seis recortes, a porta continuou aberta nesse segundo.

### Quando o corredor parece um compartimento

No vídeo de 3 s, apenas o piso do corredor muda no segundo central, de RGB (70, 64, 58) para (94, 88, 82). O vão permanece aberto. Com o piso original, o veículo fica incerto. **Com o piso claro há 1 s de falsa presença de veículo**, desde 1 s com confirmação em 1,5 s. Os comandos acima mostram os intervalos e o apoio da segunda borda da soleira no primeiro quadro de cada trecho.

| Cena | Instante | Apoio | Leitura de veículo |
| --- | ---: | ---: | --- |
| Compartimento da doca A | 2,6 s | 89,5% | Presente |
| Baú da reserva | 2 s | 12,8% | Incerto |
| Corredor original | 0 e 2 s | 2,6% | Incerto |
| Corredor mais claro | 1 s | 89,7% | Presente por engano |

O baú e o corredor têm laterais, travessas, cantos e arestas de piso compatíveis com um compartimento. O contraste do degrau altera o apoio da segunda borda e pode fazê-lo ultrapassar os 80% da regra. Os demais sinais medidos nesses casos não distinguem de forma confiável um degrau fixo de uma soleira de veículo. Essa distinção precisa de contexto da câmera e conferência com uma referência independente. Os controles sintéticos não medem desempenho em gravações reais.

## Ler o diagnóstico

- A primeira linha traz `metadados` com os vértices dos vãos no quadro original, área útil, recorte e dimensões em pixels, origem, escala e duração. A leitura usa a área útil com lado maior de 640 pixels, sem rotação pelos metadados.
- Uma linha por quadro traz `pts_original`, `pts` relativo à origem, `tempo_s` e, para cada doca, `medidas` e `candidato`. O candidato inclui o motivo da leitura instantânea. Para repetir a observação, use a mesma geometria e o mesmo PTS. Divida `pts` por `escala_pts` para obter os segundos.
- As últimas linhas, uma por doca, registram `intervalos`, `estado_pts` e `estado_s`. Cada trecho inclui o início e exclui o fim. Os limites indicam `arquivo`, `observado` ou `lacuna` junto a uma incerteza. A soma exata usa os inteiros em `estado_pts`. Quando `porta` é `aberta` e `veiculo` é `null`, a duração conta em `inconclusivo`.

A persistência de **0,5 s** e o intervalo máximo de **0,25 s** são hipóteses técnicas deste ensaio. O primeiro PTS com evidência e o primeiro PTS que confirma sua continuidade ficam separados. A classificação confirmada vale desde o início observado. A porta pode continuar aberta durante vários trechos de veículo. Nesse caso, `inicio_porta_s` e `confirmacao_porta_s` referem-se à abertura inteira, mesmo se a confirmação cair em outro trecho. Para o veículo, use `inicio_s` do trecho e `confirmacao_veiculo_s`. Os campos equivalentes em passos terminam em `_pts`. Uma confirmação ausente fica nula.

Se a distância até o próximo PTS ou até o fim da gravação exceder 0,25 s, todo esse intervalo fica inconclusivo. Uma lacuna interrompe a confirmação. A exposição de um único quadro longo não estabelece persistência. Abaixo de quatro quadros por segundo, mesmo uma cena nítida pode ficar inteiramente inconclusiva.

## Sinais e limites da estimativa

O vão é interpolado em uma grade de 100 × 100 pelos quatro cantos calibrados. Descartam-se as três células externas de cada lado. As coordenadas abaixo são índices dessa grade. O apoio é a fração de pontos com borda ao longo do segmento testado. Todos os critérios são heurísticos.

| Sinal | Critério local |
| --- | --- |
| Visibilidade | Borda do vão de pelo menos 48 px no original e na redução. Contraste de luminância P99 − P1 ≥ 24. Em cada região decisiva, no máximo 25% dos pontos com luminância ≤ 4 ou ≥ 251. |
| Estrutura | Diferenças entre vizinhos opostos de pelo menos 10 ou 18% do contraste, valendo o maior. Só as horizontais do painel usam o ajuste para realces descrito abaixo. Mais de 50% de pontos de borda no bloco superior ou no das oblíquas deixam a estrutura incerta. |
| Painel | Pelo menos três juntas entre as linhas 8 e 83, separadas por 7 ou mais, com a primeira antes de 45, a última em 45 ou depois e extensão de pelo menos 35. Uma faixa distinta deve fechar a base entre 85 e 96. Cada faixa precisa de apoio de 75% em cada lateral e 85% no centro. |
| Abertura | As duas arestas de maior apoio, uma de cada lado, convergem para o fundo entre as linhas 56 e 82. Exige-se inclinação absoluta de 0,25 a 1,1, apoio ≥ 80% por lado e separação de pelo menos 40 na linha 82. Outro par que atenda aos mesmos limites pode indicar conflito com o painel. |
| Compartimento | Contorno interno de largura ≥ 55 com quatro cantos, duas laterais e duas travessas com apoio ≥ 80%. As oblíquas devem chegar a até 8 células dos cantos inferiores. A soleira requer uma segunda borda oposta a 2–10 células, apoio ≥ 80% e contraste ≥ 10 no centro da base. |
| Piso livre | Apoio ≥ 75% na extensão das duas arestas até a base e ≥ 4% de detalhe independente em cada terço do fundo. Duas laterais, ou uma lateral com travessa, impedem concluir ausência de veículo. |

Após aplicar a tolerância, cada faixa horizontal contínua conta uma vez pela linha central, arredondada para baixo. Um centro na linha 84 fica fora das duas regiões. O apoio bruto na base pode ser alto mesmo sem uma faixa própria de fechamento. Uma pequena mudança de projeção perto desse limite pode deixar um painel completo inconclusivo.

Nas juntas completas e nas laterais, o ensaio percorre os centros de 8 a 83 de cima para baixo. Mantém o primeiro e escolhe cada próximo a pelo menos sete linhas do anterior. Se encontrar três ou mais, usa o maior centro elegível como última junta. Assim preserva o espaçamento e cobre a maior extensão possível. Se existir uma trinca válida entre os centros medidos, a distribuição será reconhecida. Essa garantia só vale depois de separar as faixas. Marcas que se fundem na imagem podem formar um único centro.

A busca tolera até duas células de desvio nas oblíquas e uma nas juntas e lados do contorno. Neste último, pelo menos metade do segmento precisa ter apoio na posição exata. Padrões de pintura, sombras, reflexos, corredores e oclusões podem imitar contornos. Portas lisas, pisos sem linhas e veículos com soleira pouco contrastada podem passar despercebidos.

### Quando uma faixa clara aparece entre as juntas

Uma faixa clara pode elevar P99 sem cobrir nenhuma junta. Primeiro, o ensaio mede o painel com o limiar geral do vão. Se já encontrou juntas completas distribuídas, preserva essa medição inteira, mesmo sem base. Também a preserva quando há juntas laterais distribuídas e uma base contínua. Assim, uma marca intermediária mais fraca não une duas faixas fortes que já sustentam um conflito com a profundidade.

Para recuperar juntas que o limiar geral pode ter deixado de fora, o ensaio tenta desconsiderar os 10% mais claros da grade interna. Usa **P90 − P1** se **P90 − P10 ≥ 24**. Se faltar contraste, tenta **P95 − P1** com a mesma exigência de 24 níveis entre P95 e P10. Se ambos falharem, vale P99 − P1.

P90 permite lidar com faixas mais largas. P95 preservou a leitura em um painel com brilho desigual após compressão. A comparação com P10 evita que apenas algumas sombras finas e um realce isolado reduzam o limiar em um fundo uniforme. O campo `contraste`, a visibilidade, a densidade de bordas, o fundo, o contorno e a profundidade continuam usando P99 − P1.

Quando a recuperação muda as bordas candidatas, o ensaio procura pares de diferenças verticais de mesmo sentido em células consecutivas da mesma coluna. Ambas precisam ter módulo de pelo menos 10. Um risco de uma célula tende a produzir diferenças isoladas de sentidos opostos.

Na primeira leitura da recuperação, pelo menos metade do apoio da linha precisa ter esses pares. Para reconhecer a base, cada região também precisa de P99 − P1 de pelo menos 24. Essa leitura parcial pode sustentar um conflito com a profundidade e manter a porta inconclusiva. Uma borda com `apoio_base` alto pode ficar fora de `bases_y` por falta de contraste.

Se a recuperação indicar juntas distribuídas e base contínua sem evidência de profundidade, o ensaio verifica o possível fechamento com duas exigências adicionais.

1. Só contam pontos com o par de diferenças. Na mesma faixa, esses pontos precisam cobrir pelo menos 75% de cada lateral e 85% do centro. Engrossar apenas o centro de um risco deixa as laterais sem apoio suficiente.
2. Na base, o contraste da própria borda precisa chegar a 24. Sob iluminação desigual, admite-se um nível a menos se a coluna atingir 24 entre as linhas 85 e 96 e tiver no máximo uma subida e uma descida de pelo menos 10, incluindo a entrada na base. Uma variação menor que 10 pode passar por iluminação desigual e ainda levar a um falso fechamento perto desse limite.

Cada diferença vertical compara células a duas linhas de distância. Duas diferenças consecutivas compartilham o passo entre as duas células centrais. Na base recuperada, esse passo precisa ter o mesmo sentido das duas diferenças e módulo de pelo menos 10. Assim, um trecho plano entre a luz e um risco fino impede que as bordas formem um par.

Uma luz e uma sombra separadas por uma única célula de fundo também podem somar dois saltos fracos na mesma diferença. Se o outro salto atingir 10 no mesmo sentido e houver uma variação oposta de pelo menos 10 antes e outra depois, o passo comum precisa atingir sozinho o contraste exigido.

A segunda transição pode estar suavizada. Nesse caso, o ensaio parte do passo vizinho que contribui para a diferença e soma os passos consecutivos no mesmo sentido até encontrar um trecho plano ou uma inversão. Exclui o passo comum dessa soma. Se a transição alcançar 10 e as duas extremidades estiverem visíveis, as marcas também ficam separadas.

Uma base legítima pode ter um patamar do outro lado do passo comum. A primeira volta contínua a partir desse patamar pode comprovar o contraste da própria faixa. Se o primeiro salto já atingir o contraste exigido, ele basta. Caso contrário, a volta pode incluir uma marca vizinha. Há indício dessa mistura quando os passos restantes contribuem com pelo menos 10 níveis e uma inversão de pelo menos 10 chega a um tom intermediário, separado dos dois extremos por pelo menos 10 níveis.

Nesse caso, o ensaio só aceita a soma se observar o fundo dos dois lados da faixa. Na saída da marca do lado oposto ao patamar, toma como referência o menor contraste com o patamar nas três primeiras células, a extensão de um gradiente. A referência precisa atingir o contraste exigido. Na volta do patamar, antes da inversão, três células consecutivas também precisam atingir esse contraste e diferir da referência em menos de 10 níveis.

Uma luz pode manter um tom intermediário por várias células. Se a saída continuar e o contraste com o patamar ficar abaixo do corte da coluna, o ensaio descarta esse apoio. A comparação segue a mesma regra nos dois sentidos e com os tons invertidos. Contando a saída como uma descida, uma subida de 10 níveis a partir do mínimo observado indica outra marca. Uma queda de 10 ou mais abaixo do tom da ponta externa do gradiente também indica outra marca se a saída já alcançou essa ponta ou passou por ela mantendo contraste suficiente.

Depois que a luz alcança o fundo, a entrada de outra junta pode ocupar dois passos. O ensaio atribui o primeiro passo à junta se a queda completa atingir 10 níveis e a volta ao fundo recuperar pelo menos 10 em até dois passos. Antes e depois da junta, o contraste precisa atingir o corte da coluna e diferir da referência em menos de 10 níveis. Um pico isolado que perde o contraste na amostra seguinte não comprova a volta.

A busca por bordas começa no passo comum e alcança até 12 células de cada lado, a altura da região da base. Se a entrada começar na última célula da busca, o ensaio pode consultar mais uma para completar a queda e duas para conferir a volta. Quando a amostra seguinte ainda está na grade útil, ela serve apenas para descartar um pico isolado. A linha 96 pode comprovar a volta sozinha no fim da grade. Se o fundo só reaparece na linha 97, falta evidência para distinguir duas marcas de uma borda suavizada.

O ensaio aplica a tolerância espacial de uma célula uma vez em cada máscara, sempre a partir das bordas originais. Publica as medidas do painel usadas na decisão. A verificação adicional pode perder um fechamento verdadeiro se a compressão ou uma obstrução reduzir o apoio numa das três regiões.

Rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k faixa_clara -v`. Os controles comparam os mesmos desenhos de 640 × 360 com e sem uma faixa de luminância 239 entre 30% e 65% da largura e 15% e 19% da altura do vão. Combinam duas projeções, cinco cenas, contrastes de junta de 26, 40 e 60 e variações de brilho de −12, zero e +12. No painel frontal de tom 100 e juntas de tom 74, a faixa elevou o contraste publicado de 26 para 165. O limiar geral subiu de 10 para 29,7. Nas horizontais do painel, o limiar ficou em 10 e preservou as seis juntas e a base na linha 91.

Nos quatro MP4 a 10 Hz, a faixa só aparece de 1 a 2 s. Confira `candidato.porta` e os intervalos de `porta` e `veiculo` separadamente. Antes do ajuste, a cena de conflito tinha 1 s de abertura indevida com confirmação em 1,5 s. O veículo incerto deixava o estado conjunto inconclusivo pelos mesmos 3 s.

| Cena | Porta nos 3 s após o ajuste | Veículo | Confirmação |
| --- | --- | --- | --- |
| Painel completo | Fechada | `null` | Porta em 0,5 s |
| Juntas e profundidade | Inconclusiva | `null` | Nenhuma |
| Painel sem base | Inconclusiva | `null` | Nenhuma |
| Vão livre | Aberta | Ausente | Porta e veículo em 0,5 s |

Para conferir as marcas, rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k marca_no_painel -v`. Nos quatro MP4 o realce fica visível por 3 s e a marca adicional aparece de 1 a 2 s. Nos dois conflitos, a medição preserva as juntas em 11, 23, 35 e 48. No fundo liso, a luz distante das sombras finas não produz um painel. Na porta sem base, o traço fraco não comprova fechamento. A porta permanece inconclusiva e o veículo nulo, sem início de evidência nem confirmação em nenhum dos quatro arquivos.

Para conferir o apoio parcial, rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k apoio_da_base -k marcas_proximas -v`. Nos controles das duas projeções, as combinações de luz e sombra ou risco, com uma ou duas células de fundo entre elas, mantêm a porta inconclusiva e o veículo nulo. Uma base completa com a mancha afastada mantém o fechamento. Quando a faixa ganha espessura em toda a largura só no segundo central, a porta fecha nesse segundo com confirmação após 0,5 s de evidência.

Para conferir os limites da busca, rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k marcas_na_borda -v`. No painel sem base de tom 100, uma faixa de tom 114 em 83–87 e outra de tom 86 em 88–90 deixam uma célula de fundo em 87. O salto de 82 para 83 ajuda a distinguir as marcas. Nas duas vistas, mesmo invertendo os tons, a porta fica inconclusiva nos 3 s, sem confirmação de porta ou veículo.

Para conferir a transição suavizada, rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k transicao_interna -v`. No frontal, a sequência de tons 82, 100, 107 e 114 produz uma diferença de 25 entre 82 e 107. Os dois passos de 7 a partir do fundo 100 revelam a segunda marca. A porta fica inconclusiva. No controle com base de contraste 26, o fechamento permanece com e sem a sombra vizinha. Ainda há falsos fechamentos após compressão forte. Em CRF 30, com a marca escura em 83–90 e a clara em 91–93, a segunda transição visível ficou entre 5 e 8 níveis e a porta fechou indevidamente por 1 s.

Para conferir a volta do patamar, rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k volta_do_patamar -v`. Na sequência RGB 82 → 100 → 114 → 100, a primeira faixa contribui com 18 níveis. Os 14 seguintes pertencem ao risco, cuja saída revela de novo o fundo 100. No MP4 frontal, a soma de 19 e 15 níveis gerava 1 s de fechamento indevido, com confirmação em 1,5 s. Agora a porta fica inconclusiva nos 3 s, com `veiculo` nulo e sem confirmações.

No controle com três marcas, o gradiente de 82 a 107 aparenta ter 25 níveis de contraste. A luz vizinha desce de 122 para 111 e só depois para 100. Mesmo com três células em 111 ou uma descida por 111, 110 e 109, o fundo visível em 100 deixa apenas 18 níveis de contraste. Prolongar a transição de duas para três células gerava 1 s de falso fechamento. No original, em CRF 18 e em CRF 30, a porta permanece inconclusiva pelos 3 s nas duas variações.

No controle refletido, a entrada na linha 75 e o vale na 74 permitem uma volta até a linha 72. O pico de tom 111 nessa linha dá 29 níveis de contraste com o patamar de tom 82. Na linha 71, o contraste já caiu para 18. O ensaio descarta o pico mesmo que a luz suba de novo na linha 70.

No controle positivo, a volta 74 → 84 → 94 → 100 recupera 26 níveis. Há sete células de fundo antes da junta de tom 86. Com o realce apenas no segundo central, a junta antes interrompia o fechamento por 1 s. Com junta e realce fixos, a perda chegava a 3 s. No original e em CRF 18, a porta agora permanece fechada nos 3 s, com início em zero, confirmação em 0,5 s e veículo nulo. Em CRF 30 o patamar pode perder a uniformidade e ainda há perda de fechamento.

No lado da luz, a volta a 100 também sustenta os 26 níveis antes de uma segunda junta em 86. Na entrada suavizada 100 → 93 → 86, a queda de 14 e a volta a 100 na linha 96 distinguem a junta. Alterar só a primeira célula da entrada no segundo central interrompia o fechamento por 1 s. No original e em CRF 18, a porta agora permanece fechada nos 3 s, com confirmação em 0,5 s e veículo nulo.

Com tom 93 nas duas células, a queda de apenas 7 níveis se confunde com a continuação da saída. Quando o realce aparece no segundo central, esse trecho continua inconclusivo no original e em CRF 18. No sentido inverso, uma saída que pareça outra junta depois de um trecho de contraste suficiente ainda pode causar falso fechamento.

O ajuste é heurístico. Um realce amplo pode alcançar até P90. Juntas fracas, compressão forte ou uma lateral coberta ainda podem levar a uma abertura indevida. Sem o realce, marcas que já passam pelo limiar geral ainda podem unir juntas ou simular uma base. Sombras largas e contrastadas podem imitar a própria estrutura do painel. Esses controles sintéticos não medem a frequência dos erros nas câmeras.

### Como conferir a profundidade

Em `medidas`, `esquerda` e `direita` registram a reta de maior apoio de cada lado. Em empate, vence a que tem mais pontos na posição exata dentro da própria metade do vão. Cada registro traz a posição horizontal `x82`, a inclinação, a fração de linhas com apoio de 56 a 82 (`apoio`) e de 85 a 96 (`apoio_base`).

- `par_principal_valido=true` indica que as duas retas têm pelo menos 22 apoios em 27 e estão separadas por pelo menos 40 células na linha 82. Só esse par permite prosseguir para a leitura de abertura e veículo, após descartar conflitos com o painel.
- Se essas retas estiverem próximas demais, o ensaio verifica a reta mais à esquerda e a mais à direita entre as que atingem o apoio mínimo. Esse par tem a maior separação possível. Quando alcança 40 células, `par_alternativo` registra as duas retas com seus próprios apoios. **A alternativa só sustenta uma decisão de conflito.** Sem evidência de painel, a porta continua inconclusiva.

Quando só uma lateral alcança 22 apoios, a outra pode formar degraus de várias linhas na mesma coluna. O ensaio repete a busca apenas nessa lateral, comparando a luminância duas linhas acima e duas abaixo e dividindo a diferença por dois. Na linha 95, o limite da grade só permite a diferença original. O cálculo do gradiente horizontal, o contraste mínimo e os critérios de separação e apoio seguem iguais.

Em pelo menos 22 das 27 linhas, o ensaio exige que as primeiras transições fortes a partir do centro fiquem a no máximo duas células das respectivas retas. Elas devem ter sentidos opostos e pertencer ao mesmo contorno. O contraste do centro com a maioria dos pontos externos de cada lado deve atingir o limiar de borda. O centro precisa permanecer mais claro ou mais escuro nos dois lados e nas linhas contadas. A inclinação medida nos pontos dessas linhas deve atingir 0,25 em cada lado.

Para ligar as laterais, o ensaio segue as duas transições da linha 56 em direção ao fundo enquanto ambas acompanham as retas. Só aceita a ligação entre as pontas nessa última linha comum ou a uma linha de distância. A borda deve ter o mesmo sentido de contraste ao entrar no piso pelo fundo e pelas laterais. Assim, uma ligação que passa pela moldura, pela base ou por uma faixa no meio das marcas não comprova profundidade.

O ensaio rejeita a ligação se a borda transversal se prolongar por pelo menos 80% da região externa de cada lado, mesmo que inverta o contraste. Uma faixa curta pode terminar entre as pontas e ocupar toda a primeira linha abaixo delas. Para conferir se a superfície continua, o ensaio acompanha as colunas entre as pontas, descontando as duas células de tolerância em cada lateral. Em cada coluna, mede o menor e o maior tom desde a linha seguinte até a linha 82.

Em cada linha acima das pontas, mais da metade dessas colunas deve ter um tom fora do intervalo medido na própria coluna, com diferença de pelo menos o limiar de borda. Assim, o retorno ao tom anterior logo depois da faixa impede a recuperação. Um realce distante pode ser mais claro que o piso se mantiver essa separação. Quando falta apoio, ficam as medições originais.

Rode `python -B -m unittest discover -s tests -p "test*estados*.py" -k perspectiva_deslocada -v`. No MP4 com piso livre, a abertura começa em 0 s e se confirma em 0,5 s. Ao ocultar uma lateral de 1 a 2 s, a porta fica inconclusiva. A evidência volta em 2 s e se confirma em 2,5 s, a 10 e 30 Hz. Para avaliar o veículo, o ensaio ainda precisa do contorno do compartimento ou do piso até a base e dos detalhes de fundo.

Nos controles em MP4, ligar as marcas por uma faixa ou pela moldura mantém a porta inconclusiva durante os 3 s. Isso vale também para a sequência com um segundo sem faixa, um com a faixa curta inteira e outro com a faixa partida. Com juntas e base contínuas, o painel permanece fechado desde zero, com confirmação em 0,5 s. O veículo fica incerto em todos esses controles. Confira o campo `porta` separadamente, pois o estado conjunto também fica inconclusivo quando há abertura com veículo incerto.

Essa verificação adicional só se aplica à recuperação. Duas faixas que já fornecem apoio suficiente na busca original ainda podem simular abertura. Uma borda quase vertical, uma interrupção do contorno, marcas internas ou uma região ao fundo com tom parecido com o do piso podem impedir a recuperação de uma abertura real.

Rode `python -m unittest discover -s tests -p "test_ensaio_estados.py" -k arestas_internas -v`. No pátio com barras horizontais, um trapézio interno aparece de 1 a 1,7 s. Em 1,3 s, as retas principais têm 27 apoios cada, mas ficam nas colunas 31 e 68, a 37 células de distância. O par alternativo em 21 e 78 tem 24 apoios por lado. As juntas completas em 10, 24 e 46 entram em conflito com a profundidade. Os 27 quadros formam um intervalo inconclusivo de 2,7 s, sem confirmação de porta ou veículo.

A tolerância de duas células pode dar apoio a outras retas mesmo sem uma segunda borda desenhada. Em dois controles de 9,6 s com trapézios de larguras diferentes, a abstenção eliminou 2,4 s de falso fechamento no pátio com barras e retirou 2,4 s de fechamento correto no painel fechado.

### Quando uma obstrução simula abertura

Uma obstrução pode esconder o centro do painel e produzir as duas arestas convergentes. Se houver juntas completas distribuídas em altura, essas arestas já indicam conflito. Se o centro perder apoio, o ensaio verifica a mesma distribuição nas duas laterais e exige também uma faixa distinta de fechamento na base, com apoio central. Essa combinação deixa a porta **inconclusiva**. Para confirmar fechamento, continua sendo necessário observar as juntas também no centro.

Confira estes campos de `medidas.painel` no mesmo quadro do candidato.

- `juntas_y` e `bases_y` dão as posições das faixas com apoio nas três regiões na mesma linha após aplicar a tolerância. Uma faixa lateral que contém uma dessas posições de base fica fora da contagem de juntas laterais.
- `juntas_laterais_y` registra as linhas com apoio de pelo menos 75% dos dois lados, a até uma célula do centro de cada faixa lateral. Isso evita combinar máximos de alturas diferentes ou apenas as pontas de faixas desalinhadas.
- `apoio_juntas_laterais` traz, na mesma ordem, as frações de apoio à esquerda, no centro e à direita. No controle de passagem sobre o painel, em 1,3 s, a junta na linha 35 teve 100%, 38,3% e 100%. As seis juntas laterais continuaram alinhadas e a base permaneceu na linha 91.

Para reproduzir esse controle, rode `python -m unittest discover -s tests -p "test_ensaio_estados.py" -k passagem_sobre_painel -v`. Na sequência de 27 quadros, a porta está fechada de 0 a 1 s e de 1,7 a 2,7 s, com confirmações em 0,5 e 2,2 s. Nos sete quadros cobertos, `candidato.porta` e a `porta` do intervalo ficam inconclusivas por conflito. O início do trecho é 1 s. O início da evidência de porta e as duas confirmações ficam nulos. Confira esses campos e o motivo, pois os mesmos 21 000 passos em `inconclusivo` também seriam possíveis com abertura confirmada e veículo incerto.

Para testar uma marca próxima da última junta, use o mesmo comando com `-k marca_perto_da_ultima_junta`. Dos centros 11, 27, 42 e 48, o ensaio conserva 11, 27 e 48. As linhas 42 e 48 estão a apenas seis células uma da outra. A linha 48 permite cruzar a linha 45 e atingir 37 células de extensão. Com a marca só nas laterais ou em toda a largura, a passagem continua inconclusiva por conflito e os vinte quadros descobertos continuam fechados.

**Limites do alinhamento.** Só as juntas laterais exigem proximidade dos centros de cada lado. Nas completas, as pontas de faixas desencontradas podem se sobrepor após a tolerância. Em um controle com base e quatro barras, deslocar os trechos centrais duas linhas para baixo e os direitos cinco produziu `juntas_y=[14,29,49,68]` e `juntas_laterais_y=[]`. Houve falso fechamento por 0,8 s no fundo liso e conflito com o piso em perspectiva.

Uma linha na base ou uma junta isolada não basta para o conflito lateral. Com a base oculta, uma obstrução ainda pode simular abertura. Em um vão realmente aberto, marcas alinhadas nas duas paredes e uma linha contínua na base podem levar à abstenção. Nos controles com marcas próximas, o tempo de abertura reconhecido caiu de 4,8 s para 2,4 s tanto no pátio quanto no piso sem contexto. Os 2,4 s com base visível ficaram inconclusivos em cada cena.

### Quando o fundo fornece evidência de pátio livre

Nas linhas 10 a 49, `detalhe_fundo` mede a fração bruta de bordas em cada terço. Com as duas arestas até a base, 4% por terço já sinalizam conflito se também houver evidência de compartimento. Para concluir ausência de veículo, `detalhe_independente` exige contornos expostos ao exterior.

1. A medição agrupa as bordas pelos oito vizinhos no vão interno inteiro. Nas regiões sem bordas, só une vizinhos horizontais ou verticais. Assim, uma ligação diagonal fecha o contorno.
2. Uma região sem bordas dá acesso ao exterior se alcançar pelo menos dois lados da grade interna. Um único lado pode completar o contorno de um objeto cortado pelo enquadramento. Conta como exposto o contorno que toca o limite da grade ou tem um ponto vizinho, na horizontal ou na vertical, de uma região com acesso ao exterior.
3. Cada contorno exposto contribui só com os pontos do terço em que tem mais pontos nas linhas de medição. Empates ficam de fora.

Nos testes, os espaços entre os braços e o tronco de uma silhueta e as marcas internas de uma placa deixaram de fornecer evidência independente. A porta permaneceu aberta com veículo incerto. **O recorte e a resolução ainda podem fragmentar uma obstrução.** Três tiras ligadas apenas nos 2% superiores do vão produziram as mesmas medidas que três tiras separadas. A ligação ficou na margem descartada de 3%. Houve 0,7 s de falsa ausência no vídeo de sete quadros a 10 Hz. Quando a ligação chegou a 6% da altura, o veículo ficou incerto. Uma borda pouco contrastada também pode desaparecer, e contornos de objetos distintos podem se unir na redução.

## Custo local

Medianas de três execuções por exemplo em Windows, com leitura, medição e gravação. O tempo decorrido inclui os subprocessos de vídeo. O tempo de CPU do Python exclui esses subprocessos. A geração dos vídeos ficou fora das duas medições.

| Exemplo | Resolução e volume | Tempo decorrido | CPU do Python | JSONL |
| --- | --- | ---: | ---: | ---: |
| Duas docas, 4,9 s | 640 × 240, 43 quadros | 0,72 s | 0,52 s | 129 033 bytes |
| Reserva, 9 s | 960 × 540, 108 quadros, uma doca | 0,71 s | 0,50 s | 170 905 bytes |
| Corredor, 3 s | 960 × 540, 36 quadros, uma doca | 0,51 s | 0,30 s | 58 103 bytes |

São vídeos curtos. O custo por arquivo inclui a inicialização. O volume do diagnóstico cresce com o número de quadros e de docas.

Para medir o custo da verificação da volta do patamar, repeti `decidir(grade.medir(rgb))` com grades e bytes RGB prontos. A tabela mostra a média de CPU por observação em 12 rodadas de cada lote, após aquecimento.

| Controles | Observações por lote | Antes | Com a verificação |
| --- | ---: | ---: | ---: |
| Matriz de contraste e brilho | 180 × 3 | 2,62 ms | 2,57 ms |
| Apoio parcial e fechamento | 20 × 9 | 3,45 ms | 3,31 ms |
| Marcas próximas à borda | 20 × 9 | 3,52 ms | 3,25 ms |
| Transição interna e base suavizada | 32 × 6 | 2,92 ms | 3,00 ms |
| Volta do patamar com risco, luz ou base verdadeira | 40 × 5 | 2,99 ms | 3,16 ms |

Os tempos dos lotes variaram, com sobreposição entre as versões em todos os grupos. O custo em uma gravação depende da frequência com que o ensaio precisa conferir um possível fechamento.

Em uma segunda comparação, medi o efeito de conferir o fundo dos dois lados da faixa. Usei 12 rodadas após aquecimento, alternando a ordem das versões. A média de CPU por observação passou de 2,44 para 2,42 ms na matriz de 180 casos, de 3,00 para 3,09 ms nos 200 exemplos de volta do patamar e de 2,91 para 2,94 ms nas 192 observações com junta distante ou luz espessa. Os intervalos de tempo por lote se sobrepuseram nos três grupos.

Ao conferir a continuação da saída da luz, em oito rodadas alternadas após aquecimento, a média passou de 2,28 para 2,29 ms por observação na matriz de 180 casos, de 2,82 para 2,86 ms em 200 observações com diferentes contrastes de junta e de 3,05 para 3,14 ms em 192 observações com saída em etapas. Houve sobreposição dos tempos dos lotes em todos os grupos.
