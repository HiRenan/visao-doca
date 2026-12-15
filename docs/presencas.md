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

O ensaio mede a presença independentemente da porta, inclusive quando fechada. A correspondência com as categorias de negócio `critica` e `circulacao` segue em aberto. Não há classificação de postura, autorização, operação ou alerta.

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
2. A dupla é separável em dois passos consecutivos, cada um de até 0,15 s pelos PTS. Em cada passo, o ponto inferior de cada caixa se desloca até 5% da menor altura do respectivo par de caixas. As duas alternativas cruzadas e a distância entre as pessoas em cada instante atingem pelo menos 30% da menor altura em cada comparação.
3. A ordem das larguras e a das alturas se mantêm. Uma inversão em qualquer dimensão veta os dois vínculos. Um empate, inclusive por arredondamento, preserva a última ordem conhecida daquela dimensão enquanto a mesma dupla continuar ligada. Tamanho nunca determina a quem atribuir um ID.

No começo da sequência, a próxima amostra já lida pode sustentar o primeiro passo. Depois, o passo anterior confirmado serve de apoio. Duas observações isoladas são insuficientes. Perda de uma das posições, caixa cortada, mudança de parceiro, retomada ou lacuna interrompem esse histórico. As regras usam o intervalo observado, mesmo quando difere da frequência nominal. A 2 Hz regulares, as disputas continuam abrindo novos IDs. Os limiares são hipóteses do ensaio.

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

Para repetir os controles, execute `python -S -m unittest discover -s tests -p "test_presencas_duplas.py" -v`. Os rótulos das pessoas ficam no teste. O consumidor recebe apenas as caixas, inclusive em ordem invertida. Cada célula de resultado traz **ligações corretas / quebras / ligações falsas / trocas de ID**. Uma quebra inicia outro ID para uma pessoa já vista. Uma ligação falsa reutiliza o ID de outra pessoa. Conta também como troca quando a pessoa que o recebeu já tinha outro ID.

| Série sintética | Apenas pares únicos | Com a exceção para duplas |
| --- | ---: | ---: |
| Paradas ou caminhando lado a lado a 10 px/s por 2,5 s, 2 Hz, por série | 0 / 8 / 0 / 0 | 0 / 8 / 0 / 0 |
| Mesmas trajetórias a 10 Hz, por série | 0 / 48 / 0 / 0 | 48 / 0 / 0 / 0 |
| Caminhada diagonal a 10 Hz com alturas de 140 e 160 px | 0 / 14 / 0 / 0 | 14 / 0 / 0 / 0 |
| Aproximação e cruzamento em quatro amostras, 2 ou 10 Hz | 0 / 6 / 0 / 0 | 0 / 6 / 0 / 0 |
| Duas pessoas disputam uma única caixa e voltam a aparecer, 2 ou 10 Hz | 0 / 3 / 0 / 0 | 0 / 3 / 0 / 0 |
| Troca próxima entre só duas leituras, 2 ou 10 Hz | 0 / 2 / 0 / 0 | 0 / 2 / 0 / 0 |
| Troca na terceira leitura a 10 Hz, larguras distintas de 32 e 33 px | 0 / 4 / 0 / 0 | 0 / 4 / 0 / 0 |
| Troca na terceira leitura a 10 Hz, caixas iguais às de duas pessoas paradas | 0 / 4 / 0 / 0 | 2 / 0 / 2 / 2 |
| Troca oculta durante empate, inversão de tamanho visível só na quarta leitura | 0 / 6 / 0 / 0 | 2 / 2 / 2 / 2 |
| Troca distante em meio segundo, separação de 260 px | 0 / 0 / 2 / 2 | 0 / 0 / 2 / 2 |

Nas quatro séries de 2,5 s, as caixas medem 32 × 100 px e começam separadas por 37 px. A mesa teve 2,5 s de ocupação e 5 s individuais em todas. A 10 Hz, os 50 rastros passaram a dois. A 2 Hz, permaneceram dez.

**Tempos corretos podem coexistir com trocas de ID.** Uma troca inteira entre leituras pode reproduzir exatamente a geometria da imobilidade, mesmo com três observações a 10 Hz. Na troca próxima em meio segundo, a caixa na mesma posição tem IoU de 1 com a anterior, embora pertença à outra pessoa. Se a inversão só surgir mais tarde, a quebra nesse instante não corrige as ligações passadas.

O veto por tamanho também fragmenta visitas. Em cinco amostras a 10 Hz, alternar larguras de 32 e 33 px entre duas pessoas paradas causou oito quebras. Desativar apenas o veto nesse ensaio recuperou as oito ligações, mas também produziu duas ligações falsas no controle de troca com essas larguras.

### Custo local

Medianas de 11 execuções por versão no Windows com Python 3.13.5 e `-S`, alternando as versões após aquecimento. A seta indica a mudança da base de pares únicos para o ensaio com duplas. O tempo inclui validação do mesmo JSONL de entrada, medição e gravação do diagnóstico. Exclui importações, síntese e inferência. São 3 600 amostras por série com duas pessoas paradas, caixas de 32 × 100 px e pés em y = 350 px.

| Posições horizontais | Amostragem | Tempo decorrido (s) | CPU do Python (s) | Saída (bytes) |
| --- | ---: | ---: | ---: | ---: |
| 700 e 737 px | 2 Hz | 0,580 → 0,600 | 0,563 → 0,609 | 8 697 635 → 8 697 635 |
| 700 e 737 px | 10 Hz | 0,578 → 0,389 | 0,578 → 0,391 | 8 610 673 → 2 389 477 |
| 620 e 880 px | 10 Hz | 0,341 → 0,358 | 0,328 → 0,359 | 2 378 745 → 2 378 745 |

Na dupla próxima a 10 Hz, reduzir a fragmentação diminuiu a quantidade de registros gravados. Nos outros dois controles, a CPU aumentou de 8% a 10%. A resolução do relógio de CPU limita a comparação de tempos curtos. A memória cresce com as posições dos rastros. Com limite de IoU abaixo de 1 e `n` caixas por amostra, a validação verifica até `n × (n − 1) / 2` pares.

### Conferência futura em câmera

Confira localmente a calibração e o recorte antes de comparar com uma anotação humana independente, feita sem consultar a saída. Use a mesma origem de PTS. Marque por doca e zona as entradas, saídas, períodos encobertos, pessoas simultâneas e retornos com rótulos temporários. Compare limites e duração por visita, trocas de ID, fragmentação, visitas perdidas ou espúrias e a união da mesa. Separe falhas do detector, da posição no piso e da associação. Mantenha mídia, anotações e resultados individuais fora do repositório e de serviços externos.
