# Ensaio de presença por zona em CPU

O módulo experimental `visao_doca.presencas` estima visitas, deslocamento e ocupação de cada zona a partir das [observações locais](observacoes.md) de um vídeo. Usa apenas a biblioteca padrão do Python. Dispensa vídeo, pesos, FFmpeg, rede e nova inferência. Preserva o vídeo com relógio e o JSON 1.0 de `processar`.

**O tempo ocupado conta uma vez cada instante com uma ou mais pessoas observadas.** No exemplo abaixo, duas visitas de 3 s à mesa têm 1 s em comum. São 6 s na soma individual e 5 s de ocupação. Cada identificador representa um rastro temporário no arquivo. Um mesmo indivíduo pode gerar vários rastros.

## Como executar

Na raiz do projeto, use o JSONL criado por `observar` com transformação 2. Escolha um arquivo de saída novo em uma pasta local existente.

```console
python -S -m visao_doca.presencas --help
python -S -m visao_doca.presencas ENTRADA.jsonl --saida NOVO.jsonl
```

O comando retorna 0 após publicar o diagnóstico, 1 em falha de leitura, validação ou escrita e 2 em erro de uso. Confere o formato `observacoes-1`, a calibração, a transformação, os parâmetros, a ordem e os períodos dos PTS, as caixas, os escores, as zonas, a contagem e o SHA-256 do corpo. Recusa arquivos incompletos, linhas adicionais e sobrescrita. A conferência é interna ao JSONL. Sem a gravação, não é possível autenticar o conteúdo ou verificar se faltou um quadro da fonte.

O leitor compara cada par de caixas do mesmo PTS com o limite de sobreposição do detector. A razão entre a área de interseção e a de união (IoU) pode alcançar o limite. Se o ultrapassar mesmo considerando o arredondamento das bordas na conversão de coordenadas, o arquivo é recusado por inteiro. A ordem das caixas é livre. Com `--iou 1`, o produtor permite até caixas iguais.

O leitor converte `objeto` e `classe_pessoa` para `float32` antes de multiplicá-los, como faz o detector. Nessa mesma precisão, o produto deve coincidir com `escore` e atingir o mínimo de `--confianca`.

**Evite um mínimo tão pequeno que vire zero nessa precisão.** Por exemplo, com `--confianca 1e-50`, o produtor pode gravar caixas de escore zero. O consumidor exige escores positivos e recusa esse arquivo. Nesse caso, gere novas observações com um mínimo que permaneça positivo nessa precisão, como o padrão 0,3.

Guarde a entrada e o diagnóstico fora do Git. Contêm identificadores locais, hashes, posições e tempos que permitem localizar trechos da gravação.

### Reproduzir as duas visitas em PowerShell

O exemplo cria apenas observações sintéticas. A primeira pessoa aparece de 0 a 3 s e a segunda, de 2 a 5 s. O teste automatizado repete a cena com a ordem das caixas invertida.

```powershell
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("ensaio presencas " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
$entrada = Join-Path $pasta "pessoas.jsonl"
$saida = Join-Path $pasta "presencas.jsonl"
python -S -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from cenas_presencas import pessoa, sintetizar; serie = [(t, ([pessoa(620)] if t < 3000 else []) + ([pessoa(880)] if t >= 2000 else [])) for t in range(0, 5000, 500)]; sintetizar(Path(sys.argv[1]), serie, 5000, hz=2)" "$entrada"
python -S -m visao_doca.presencas "$entrada" --saida "$saida"
$dados = Get-Content -LiteralPath $saida -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json }
$dados | Where-Object { $_.visita.zona -eq "mesa" } | ForEach-Object { $_.visita } | Format-Table rastro_id, inicio_s, fim_s, limite_inicio, limite_fim
$dados | Where-Object { $_.resumo.zona -eq "mesa" } | ForEach-Object { $_.resumo } | ConvertTo-Json -Depth 5
python -m unittest discover -s tests -p "test_presencas*.py" -v
```

As duas pessoas aparecem já dentro da zona e não há posição fora dela no mesmo rastro. Por isso há duas visitas e zero transições observadas. O primeiro rastro vai de `arquivo` a `lacuna`, o segundo de `lacuna` a `arquivo`. A união contém apenas `[0, 5)`.

## Como ler o diagnóstico

O JSONL em UTF-8 tem os seguintes registros, na ordem de gravação.

| Registro | O que conferir |
| --- | --- |
| `metadados` | Formato `presencas-experimental-1`, câmera, vídeo com origem, escala e duração, amostragem, recorte em pixels, parâmetros e limitações. |
| Uma linha por `pts` | Tempo relativo `tempo_s`, fim do passo `fim_s`, `cobertura` e `pessoas`, inclusive lista vazia. Cada caixa traz o ponto inferior e a altura em frações do quadro original, escore do detector, corte, zonas candidatas, ID e motivo do vínculo. |
| `rastro` e suas linhas de `visita` | Quantidade de amostras, passos medidos e `deslocamento_px` na trajetória. Cada visita tem ID, doca, zona, rastro, limites, tempos e trechos de movimento. Procure o instante na visita por `inicio_s ≤ t < fim_s`. |
| `resumo` por doca e zona | Contagens de visitas e transições, tempos em `por_rastro_s`, `soma_individual_s`, união em `intervalos` e `ocupacao_s`. `zona_inteira_no_recorte` informa se todos os vértices caem no recorte efetivo. |
| `origem` | Contagem e hash conferidos no rodapé do arquivo de observações. |

As zonas físicas `trabalho`, `proximidade` e `mesa` incluem as bordas. O mesmo rastro pode estar em várias zonas e docas ao mesmo tempo. Cada resumo vale para sua própria zona. Evite somar resumos sobrepostos. Uma mesa sem calibração fica fora da lista. Uma zona parcial ou totalmente fora do recorte pode perder visitas. **Zero segundos observados não comprovam que a zona estava vazia**, mesmo com cobertura geométrica completa.

O ensaio mede a presença independentemente da porta, inclusive quando fechada. A [regra de permanência](regras.md#pessoas-e-visitas) considera crítica a proximidade fora da mesa da mesma doca. O diagnóstico mantém as zonas físicas sem classificar postura, autorização, operação ou alerta.

## Tempos e lacunas

Os PTS já são relativos ao primeiro quadro. Divida por `video.escala_pts` para obter segundos e some `video.primeiro_pts` ao PTS relativo para recuperar o PTS original. A medição usa passos inteiros e frações para os cortes. Quando `fim_s` coincide com a duração padrão gravada por `observar`, vale o inteiro `duracao_pts`. Um recorte explícito entre dois passos com duração representável conserva os segundos e deixa `fim_pts` nulo.

Se o fim explícito e o último PTS coincidirem nos segundos publicados, a linha da amostra conserva o PTS e as detecções para conferência. Nesse caso, `tempo_s` e `fim_s` iguais indicam um ponto sem duração. Ele pode encerrar um movimento ou registrar uma saída, sem somar presença após o ponto. Também se omite a lacuna inicial quando os dois limites coincidem em segundos. Na escala 30 000, o PTS 4004 e o corte em 0,13346666666666668 s coincidem. Já o corte em 0,133467 s preserva o terço de microssegundo após esse PTS.

- Cada posição sustenta uma estimativa em `[PTS atual, próximo PTS)`. Na última amostra, vale o fim solicitado ou o do arquivo. A primeira posição nunca é antecipada. Se houver uma parte do recorte anterior à primeira amostra, ela aparece em `sem_amostra_inicial`.
- Em trechos contínuos, uma transição física entre amostras só aparece na próxima leitura. A incerteza pode chegar a um passo efetivo por transição. Uma passagem inteira entre duas leituras pode desaparecer. A frequência solicitada serve para limitar o passo tolerado. A duração vem das diferenças de PTS.
- Se o passo, inclusive o último, exceder `min(1 s, 1,5 / hz)`, toda essa faixa recebe `cobertura: lacuna`. O ponto continua no diagnóstico, sem duração atribuída. O vínculo é interrompido. A 2 Hz o máximo é 0,75 s. Solicitar uma frequência muito acima da disponível pode deixar grande parte do trecho sem medição.
- Uma mudança entre dentro e fora da zona no mesmo rastro contínuo recebe limite `observado`. A borda da gravação recebe `arquivo`, e o corte de amostragem, `recorte`. A perda de evidência ou de vínculo recebe `lacuna`, inclusive na primeira aparição sem transição visível. Uma detecção ausente interrompe a visita no PTS dessa ausência. O retorno abre outra visita. A pausa de agrupamento permanece nula.

## Vínculo e movimento

O ponto médio inferior da caixa aproxima os pés. Uma caixa cortada recebe `posicao_incerta`, ID nulo e apenas zonas candidatas. Mesmo em uma caixa inteira, o móvel ou outra pessoa pode esconder o piso. O JSONL não informa se os pés ou o piso estão visíveis. O escore do detector não mede a certeza do vínculo.

O ensaio ordena as caixas pela geometria. Busca correspondências a até metade da menor altura das duas caixas, em pixels do quadro original. Uma caixa sem candidato inicia um rastro `novo`. Um par único nos dois sentidos mantém o vínculo `continuo` em amostras consecutivas. Quando uma detecção some sem disputa, o ID pode voltar como `retomado` por até 0,5 s desde a primeira falha, a até 20% da menor altura. A falha não acrescenta presença ou distância.

Uma disputa encerra os vínculos envolvidos e cria novos IDs com motivo `ambiguo`, com uma exceção para duas trajetórias próximas. Para manter **os dois** vínculos como `continuo`, o ensaio exige as condições abaixo.

1. Os mesmos dois rastros disputam apenas as mesmas duas caixas inteiras. As quatro ligações são candidatas antes de qualquer atribuição. Uma terceira opção, inclusive uma possível retomada, impede o desempate.
2. A dupla é separável em dois passos consecutivos, cada um de até 0,15 s pelos PTS. Em cada passo, o ponto inferior de cada caixa se desloca até 5% da menor altura do respectivo par de caixas. As duas alternativas cruzadas e a distância entre as pessoas em cada instante atingem pelo menos 30% da menor altura em cada comparação. Como essas alturas podem diferir, **nos dois passos** a maior das duas distâncias diretas em pixels também precisa ser estritamente menor que cada distância cruzada.
3. Em cada uma das três leituras, as caixas se distinguem em largura ou altura. Para cada dimensão, considere uma margem de 5% para cima e para baixo. As faixas precisam ficar separadas em pelo menos uma dimensão. Para medidas de 38 e 42 px, as faixas se tocam em 39,9 px e essa dimensão é insuficiente. Em cada vínculo, tanto a largura quanto a altura podem variar até 5% da menor medida correspondente entre os dois instantes.
4. Se as larguras ou as alturas tinham uma ordem conhecida e agora empatam ou invertem a ordem, os dois IDs se encerram nessa disputa. A quebra ocorre mesmo quando a diferença volta na próxima leitura. Uma dimensão que sempre foi igual pode continuar igual se a outra distinguir as caixas. O tamanho nunca escolhe o par oposto.

**Apoio para manter o vínculo.** Para iniciar a exceção, o consumidor precisa de um segundo passo em disputa com separação, estabilidade e movimento dentro dos limites, sem inversão. Depois, o passo anterior confirmado também pode fornecer apoio. Pares únicos preservam a última ordem distinta de cada dimensão entre os mesmos IDs contínuos, inclusive ao passar por empates, mas não fornecem apoio temporal.

**Precisão da associação.** A busca de candidatos, a retomada, a separação, o avanço e a comparação entre diretas e cruzadas usam a mesma distância euclidiana em pixels. O consumidor subtrai as posições normalizadas e multiplica a diferença horizontal pela largura do quadro original e a vertical pela altura. Isso evita que o arredondamento das posições absolutas desfaça um empate ou exclua uma opção no limite do raio. A tolerância relativa permanece em 10⁻¹². O cálculo não recupera precisão já perdida na entrada. O percurso e o movimento continuam usando as posições absolutas em pixels.

**Veto por contradição.** Mesmo com apoio anterior, o consumidor confere a próxima leitura dentro da cobertura. A continuação direta precisa ter exatamente dois destinos, sem outra origem concorrente, inclusive retomável. Vale a mesma comparação estrita com cada alternativa cruzada candidata. Se nenhuma correspondência satisfaz essa condição, a continuação fica indeterminada. O mesmo ocorre com uma única detecção ou com terceiros disputando os mesmos pontos. Uma continuação indeterminada não serve de apoio nem de veto por tamanho ao passo anterior.

Quando a continuação é inequívoca, uma inversão já visível veta os vínculos atuais. Se há três ou quatro ligações candidatas, a disputa seguinte também permite vetar por falta de distinção entre as caixas ou por variação excessiva de tamanho. Esses vetos valem mesmo acima de 0,15 s ou do limite de movimento. Se há dois pares únicos, apenas a inversão serve de veto. A consulta não atribui IDs na próxima amostra. Cada passo volta a considerar todas as opções originais.

Uma caixa cortada, uma falha de detecção, uma lacuna ou uma mudança de parceiro interrompem o histórico comum. A retomada não o recupera. A 8 Hz, um passo de 151 ms ainda permite verificar uma inversão dentro dos 187,5 ms de cobertura. Com 188 ms há lacuna e a leitura posterior fica fora da decisão. A 2 Hz regulares, as disputas continuam abrindo novos IDs.

O percurso soma as distâncias euclidianas entre pontos consecutivos válidos do rastro, inclusive fora das zonas. Fica nulo sem nenhum par. Uma ida e volta soma os dois caminhos. Oscilações da caixa aumentam o percurso mesmo com a pessoa parada. A perspectiva e a resolução impedem interpretar pixels como distância física.

Dentro da visita, cada bloco compara as posições à inicial até alcançar 0,5 s ou o último ponto disponível. A fronteira é compartilhada para permitir comparação a 2 Hz. O afastamento máximo até 5% da altura inicial indica `pouco`. A partir de 15%, indica `deslocamento`. Entre esses valores e no último passo sem outra posição na visita, o movimento fica `inconclusivo`. A presença continua. Todos os limiares são hipóteses técnicas do ensaio.

## Controles sintéticos e limitações

| Referência | Resultado local |
| --- | --- |
| Visita de 1 a 3 s a 10 e 30 quadros/s e a 2 Hz | 2 s nas três séries. Fora da grade, as duas transições atrasaram menos de um passo cada. |
| Pessoa sentada simulada, caixa com variação de posição e altura | 4 s de visita à mesa, pouco movimento até a última posição e movimento final inconclusivo. |
| Saída e retorno com vínculo contínuo | Visitas de 0,1 a 0,3 s e de 0,5 a 0,7 s, total de 0,4 s. |
| Falha de 0,5 s ou 0,501 s | Um rastro no primeiro caso e dois no segundo. Duas visitas e 20 px de percurso acumulado em ambos. |
| Aproximação e cruzamento com duas caixas por amostra | Seis rastros em quatro amostras. A união preservou 0,4 s à mesa, com 0,8 s na soma individual. |
| Troca completa de posições entre duas leituras a 2 Hz | **As duas associações ficaram erradas.** Os IDs ficaram nas posições iniciais. O percurso medido foi zero para cada rastro, embora cada pessoa tenha se deslocado 260 px. |

O cruzamento mostra o custo de separar vínculos ambíguos. A troca completa mostra o limite da geometria quando não há uma posição intermediária. Os controles de trajetória partem de caixas sintéticas conhecidas. O teste adicional com o modelo local em um MP4 sintético confere a leitura do produtor. A acurácia visual em câmera continua pendente.

### Duas pessoas próximas

Para repetir os controles, execute `python -B -S -m unittest discover -s tests -p "test_presencas_duplas.py" -v`. Os rótulos ficam no teste. O consumidor recebe as observações, inclusive em ordem invertida. Cada resultado traz **ligações corretas / quebras / ligações falsas / trocas de ID**. Uma quebra inicia outro ID para uma pessoa já vista. Uma ligação falsa reutiliza o ID de outra pessoa. Conta também como troca quando o receptor já tinha outro ID.

| Série sintética | Apenas pares únicos | Duplas com tamanho estável |
| --- | ---: | ---: |
| Paradas ou lado a lado a 10 px/s por 2,5 s, 2 Hz, por série | 0 / 8 / 0 / 0 | 0 / 8 / 0 / 0 |
| Mesmas trajetórias a 10 Hz, larguras de 32 e 32 px | 0 / 48 / 0 / 0 | 0 / 48 / 0 / 0 |
| Mesmas trajetórias a 10 Hz, larguras de 24 e 36 px | 0 / 48 / 0 / 0 | 48 / 0 / 0 / 0 |
| Caminhada a 20 px/s, 11 leituras a 10 Hz, alturas de 124 e 136 px | 0 / 20 / 0 / 0 | 20 / 0 / 0 / 0 |
| Caminhada diagonal com oscilação de tamanho, 12 leituras a 10 Hz | 0 / 22 / 0 / 0 | 22 / 0 / 0 / 0 |
| Aproximação e cruzamento em quatro amostras, 2 ou 10 Hz | 0 / 6 / 0 / 0 | 0 / 6 / 0 / 0 |
| Duas pessoas disputam uma única caixa e voltam a aparecer, 2 ou 10 Hz | 0 / 3 / 0 / 0 | 0 / 3 / 0 / 0 |
| Troca próxima entre só duas leituras, 2 ou 10 Hz | 0 / 2 / 0 / 0 | 0 / 2 / 0 / 0 |
| Troca na terceira leitura a 10 Hz com as mesmas caixas do repouso | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 |
| Troca oculta durante empate, inversão visível só na quarta leitura | 0 / 6 / 0 / 0 | 0 / 6 / 0 / 0 |
| Pares únicos, empate e inversão na disputa seguinte | 2 / 4 / 0 / 0 | 2 / 4 / 0 / 0 |
| Substituição de uma pessoa por outra com caixa mais estreita | 0 / 3 / 0 / 0 | 0 / 3 / 0 / 0 |
| Cruzamento que preserva a ordem das larguras | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 |
| Troca na terceira leitura, inversão de altura na quarta com três opções | 0 / 6 / 0 / 0 | 2 / 4 / 0 / 0 |
| Substituição com as mesmas quatro observações | 0 / 5 / 0 / 0 | 2 / 3 / 0 / 0 |
| Repouso com as mesmas quatro observações | 0 / 6 / 0 / 0 | 2 / 4 / 0 / 0 |
| Troca na terceira leitura, empate de altura seguido de avanço de 6 px sem inversão | 0 / 6 / 0 / 0 | 2 / 4 / 0 / 0 |
| Repouso ou troca no empate, com retorno da diferença na quarta leitura | 0 / 6 / 0 / 0 | 2 / 4 / 0 / 0 |
| Substituição no mesmo empate, com retorno da diferença | 0 / 5 / 0 / 0 | 2 / 3 / 0 / 0 |
| Troca seguida de avanço de 6 px e perda de distinção ou estabilidade | 0 / 6 / 0 / 0 | 2 / 4 / 0 / 0 |
| Empate de distância na terceira leitura, com as mesmas pessoas ou troca | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 |
| Substituição de uma pessoa no mesmo empate | 0 / 3 / 0 / 0 | 0 / 3 / 0 / 0 |
| Troca oculta com a direta ligeiramente mais curta, x = 598,9999 px | 0 / 4 / 0 / 0 | 2 / 0 / 2 / 2 |
| Troca distante em meio segundo, separação de 260 px | 0 / 0 / 2 / 2 | 0 / 0 / 2 / 2 |

Nas séries com pés inicialmente em x = 700 e 737 px e altura de 100 px, a mesa manteve 2,5 s de ocupação e 5 s individuais. A 10 Hz, manter os vínculos apenas pela proximidade das posições produzia dois rastros até com caixas idênticas, mas também duas ligações falsas na troca oculta. Agora, com caixas iguais, há 50 rastros em vez de dois, mesmo em repouso. Com larguras estáveis de 24 e 36 px, continuam dois. A 2 Hz, são dez em ambos os casos.

**Confira os intervalos por ID.** Em uma troca na borda da mesa, uma pessoa esteve ali de 0 a 0,2 s e a outra de 0,2 a 0,4 s. Unir tudo em um único rastro daria os mesmos 0,4 s na ocupação e na soma individual. O ensaio interrompeu o primeiro ID aos 0,2 s e dividiu os 0,2 s finais em duas visitas de 0,1 s, sem atribuir o trecho seguinte à primeira pessoa.

**Empate com retorno da diferença.** A 10 Hz, os pés ficaram em x = 575 e 615 px, com larguras de 32 e 36 px. A altura da esquerda foi sempre 100 px e a da direita foi 102, 102, 100 e 102 px. A quebra no empate aos 0,2 s custa quatro ligações corretas no repouso. Ela evita atribuir a uma pessoa os últimos 0,2 s da visita de outra quando há troca ou substituição.

**Tamanho no passo seguinte.** Em outro ensaio, ambas as alturas ficaram em 100 px. Na quarta leitura as larguras passaram de 32 e 36 para 33 e 35 px, perdendo distinção, ou para 32 e 50 px, excedendo a variação admitida. Com x final direito de 620, 620,0001, 621 ou 626 px, a primeira visita da mesa terminou em 0,2 s nos dois casos. Ultrapassar 5 px de avanço impede o apoio, mas preserva a verificação do tamanho na disputa.

**Custo em quebras.** Nas 358 séries sintéticas que incluem as três histórias do empate, interromper ao perder a diferença custou 49 ligações corretas e acrescentou 51 quebras em relação à regra anterior. Evitou três vínculos falsos, dois deles trocas de ID. A versão atual recuperou 720 ligações corretas sobre a base de pares únicos. As duas tiveram cinco vínculos falsos e quatro trocas nesse conjunto, na troca distante e nos pares únicos separados por 50,0001 px. Outros 82 controles recuperaram 198 ligações sem falsos vínculos.

**Risco residual.** No exemplo do empate, mude apenas a terceira altura direita para 100,0001 ou 102 px. A ordem se mantém. Para cada valor, as mesmas caixas permitem três histórias. No repouso houve seis ligações corretas. Na troca oculta houve quatro corretas, duas falsas e duas trocas. Na substituição houve cinco corretas e uma falsa, sem troca de ID. Nos dois últimos casos um único ID recebeu os 0,4 s de mesa de duas pessoas. A base separou as visitas sem vínculos falsos. Esses ensaios adicionais mostram por que o resultado das séries de regressão não garante identidade nem mede precisão em câmera.

**Empate de distância com alturas diferentes.** Em duas leituras a 10 Hz, os pés ficaram em (590, 350) e (608, 350) px, com alturas de 310 e 48 px e larguras de 88 e 16 px. Na terceira, só o primeiro ponto mudou para (599, 362). Ele ficou a 15 px de ambas as origens. Os limites relativos permitem tanto a direta de até 15,5 px quanto a cruzada a partir de 14,4 px. O empate impede o apoio. A mesa passa de uma visita de 0,3 s a três de 0,1 s. Sem troca, isso custa quatro ligações corretas. Com troca ou substituição, evita atribuir ao primeiro ocupante os últimos 0,1 s de outra pessoa.

Em x = 599,0001 px, a cruzada é mais curta e os IDs também se interrompem. Em x = 598,9999 px, a direta é mais curta e os IDs continuam. Nesse lado do limite, uma troca oculta ainda produz duas ligações falsas e duas trocas de ID. Uma substituição produz uma ligação falsa.

**Efeito sobre uma visita já confirmada.** A 8 Hz, repita a posição inicial em 0, 125 e 250 ms. Na leitura de 400 ou 401 ms, mova o primeiro ponto como acima e aumente a largura de 88 para 94 px. Em x = 599 ou 599,0001 px, a visita inicial na mesa dura até essa última leitura. Em x = 598,9999 px, a correspondência é inequívoca e a mudança de largura encerra a primeira visita aos 250 ms nos dois tempos.

**Empate abaixo de um pixel.** Em 1 000 × 500 px, os pés estavam em x = 642,935 e 643,065 px, ambos em y = 350 px. O ponto seguinte em x = 643 e y = 350,05 px ficou a cerca de 0,082006 px de cada origem. O empate nas posições normalizadas impede o apoio e o veto por tamanho. O mesmo ocorreu com caixas decodificadas de um tensor sintético em quadro de 3 840 × 2 160 px. Entre os testes de duplas, só os controles com tensores requerem NumPy.

A margem de tamanho é uma hipótese conservadora. Em caixas de 20 × 100 px, uma variação para 21 × 105 px passou no limite. Com 21,01 px de largura ou 105,01 px de altura, o ensaio interrompeu a disputa. A regra pode fragmentar trajetórias com ruído ou mudança de perspectiva. O contador de teste confere cada ocorrência pela ordem das caixas, mesmo se os pés coincidirem. Ele recusa contagens de identidade para caixas idênticas na mesma leitura.

### Custo local

Medianas de seis execuções por versão no Windows com Python 3.13.5 e `-B -S`, alternando a ordem após aquecimento. A seta mostra a mudança da base de pares únicos para a versão atual. O tempo inclui validação do mesmo JSONL de entrada, medição e gravação do diagnóstico. Exclui importações, síntese e inferência. São 3 600 amostras por série com duas pessoas paradas, altura de 100 px e pés em y = 350 px.

| X em px | Larguras em px | Frequência | Decorrido (s) | CPU do Python (s) | Saída (bytes) |
| --- | --- | ---: | ---: | ---: | ---: |
| 700 e 737 | 32 e 32 | 2 Hz | 1,601 → 1,658 | 1,000 → 1,086 | 8 697 635 → 8 697 635 |
| 700 e 737 | 32 e 32 | 10 Hz | 1,328 → 1,517 | 1,031 → 1,141 | 8 610 673 → 8 610 673 |
| 620 e 880 | 32 e 32 | 10 Hz | 0,799 → 0,782 | 0,594 → 0,625 | 2 378 745 → 2 378 745 |
| 700 e 737 | 24 e 36 | 10 Hz | 1,499 → 1,347 | 1,086 → 0,914 | 8 610 673 → 2 389 477 |

Com larguras distintas, reduzir a fragmentação diminuiu o número de registros e o tempo de CPU. Nas outras três séries, o tempo de CPU subiu. A resolução do relógio e a carga da máquina limitam a comparação de tempos curtos. A memória cresce com as posições dos rastros. Com limite de IoU abaixo de 1 e `n` caixas por amostra, a validação verifica até `n × (n − 1) / 2` pares.

Ao repetir 1 200 vezes as três leituras do empate de 15 px, a saída passou de 2 621 439 para 10 261 611 bytes frente à versão que aceitava esse empate. No ensaio equivalente com o empate abaixo de um pixel, corrigir a perda de precisão elevou a saída de 2 934 429 para 11 938 869 bytes. O tempo de CPU passou de 0,500 para 0,820 s e o decorrido de 0,501 para 0,851 s. Esses ensaios concentram o custo de gravar mais visitas. A frequência desses empates em câmera é desconhecida.

### Conferência futura em câmera

Confira localmente a calibração e o recorte antes de comparar com uma anotação humana independente, feita sem consultar a saída. Use a mesma origem de PTS. Marque por doca e zona as entradas, saídas, períodos encobertos, pessoas simultâneas e retornos com rótulos temporários. Compare limites e duração por visita, trocas de ID, fragmentação, visitas perdidas ou espúrias e a união da mesa. Separe falhas do detector, da posição no piso e da associação. Mantenha mídia, anotações e resultados individuais fora do repositório e de serviços externos.
