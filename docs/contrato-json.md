# Resultado por vídeo · contrato JSON 1.0

O comando [`processar` com modelo](../README.md#processar-com-análise-visual) aplica as [regras de revisão](regras.md) de espera, permanência e interação em CPU. Sem modelo, estado e fluxo ficam inconclusivos por toda a duração. A interação no exemplo serve para conferir a apresentação de um gesto já descrito.

Comece pelos exemplos completos. Em [42 s com ocorrências](exemplos/com-ocorrencias.json), há dois avisos e uma interação para revisão. Em [38 s sem ocorrências](exemplos/sem-ocorrencias.json), a visita continua visível enquanto uma obstrução interrompe as contagens.

## Estrutura do arquivo

Cada vídeo tem um objeto JSON em UTF-8. Todos os campos descritos são obrigatórios. Use `null` somente nos casos indicados. Textos são cadeias de caracteres não vazias. Os identificadores são textos locais ao vídeo, únicos por categoria. Toda referência deve encontrar seu destino nesse mesmo resultado.

| Campo da raiz | Tipo e significado |
| --- | --- |
| `versao` | Texto `"1.0"` que identifica este contrato. |
| `video_id` | Texto que vincula o resultado e o vídeo marcado localmente, sem depender de um caminho ou nome de arquivo. |
| `duracao_s` | Número positivo. Duração de apresentação do vídeo, aqui denominada `T`. |
| `parametros` | Objeto com os valores efetivamente usados na análise. |
| `docas` | Lista de um ou mais objetos, cada um com `id` da doca, `linha_do_tempo` e `resumo`. |
| `presencas` | Lista de grupos de visitas. Use `[]` se não houver visitas observadas. |
| `ocorrencias` | Lista de avisos confirmados e interações para revisão, em ordem de início. Use `[]` se não houver nenhum. |

| Campo de `parametros` | Tipo e uso |
| --- | --- |
| `espera_doca_s` | Número positivo. Limiar de espera da doca, inicialmente 30. |
| `permanencia_s` | Número positivo. Limiar de permanência da pessoa, inicialmente 20. |
| `pausa_entre_visitas_s` | Número positivo ou `null`. Pausa máxima para agrupar visitas. Com `null`, não agrupar. Não há tolerância numérica inicial. |

## Tempo e evidência

- Os campos terminados em `_s` expressam segundos. Use números finitos e não negativos, inclusive frações. Em `estado_s`, a unidade vale para os valores do objeto.
- Use o tempo de apresentação de cada quadro (PTS) relativo ao início do arquivo. Não derive a duração da taxa nominal de quadros. Preserve as lacunas. Compare os tempos antes de arredondar para exibição.
- Todo intervalo tem `inicio_s` e `fim_s`, com `0 ≤ inicio_s < fim_s ≤ T`. Inclui o início e exclui o fim. Sua duração é a diferença entre os dois. Uma sequência que cobre um intervalo começa e termina nos mesmos limites, em ordem, sem lacunas nem sobreposição. Represente trechos desconhecidos explicitamente.
- Visitas e ocorrências têm ainda `limite_inicio` e `limite_fim`. Use `arquivo` na borda inicial 0 ou final `T`, respectivamente, quando só se conhece o recorte gravado. Use `lacuna` junto a uma perda de evidência que impediu determinar a transição e `observado` para uma transição visível. As duas bordas podem estar truncadas. Não deduza chegada ou saída fora da cobertura.
- Cada campo `sinais` é uma lista de um ou mais textos. Descreva a evidência visível e eventuais limitações. Mantenha a justificativa da decisão em `motivo`.

## Linha do tempo de cada doca

`linha_do_tempo` é uma lista de intervalos que cobre `[0, T)`, inclusive sem ocorrências. Abra outro intervalo quando mudar a porta, a situação do veículo ou o fluxo. Além dos tempos, cada objeto contém os campos abaixo.

| Campo | Tipo e valores |
| --- | --- |
| `porta` | Texto `aberta`, `fechada` ou `inconclusiva`. |
| `veiculo` | Com porta aberta, booleano `true` para veículo presente, `false` para ausência observada ou `null` para situação incerta. Nos demais estados, use `null`. |
| `fluxo` | Com porta aberta, texto `transferencia`, `sem_transferencia`, `ambiguo` ou `nao_observavel`. Com porta fechada, use `nao_se_aplica`. Com porta inconclusiva, use `nao_observavel`. |
| `sinais` | Evidências da abertura, do veículo e do fluxo, incluindo a causa de uma avaliação inconclusiva. |

Use `sem_transferencia` somente com o vão observável. Um fluxo `ambiguo` ou `nao_observavel` interrompe as duas contagens, mesmo com a porta aberta. Se apenas o veículo ficar incerto, interrompa a espera da doca. Ainda é possível avaliar a pessoa se os demais sinais estiverem disponíveis.

## Presenças e visitas

| Campo de uma presença | Tipo e significado |
| --- | --- |
| `doca_id` | Referência a `docas[].id`. |
| `rastro_id` | Identificador temporário do rastro. Pode reaparecer em outras zonas ou visitas com vínculo seguro. |
| `zona` | Texto `critica`, `mesa` ou `circulacao`, conforme a área calibrada na doca. |
| `visitas` | Lista de um ou mais episódios ordenados na mesma doca, zona e rastro. |
| `duracao_ativa_s` | Número positivo. Soma das durações das visitas do grupo. Mede presença, inclusive com pouco movimento ou operação ativa. |

Cada visita tem `id` único entre todas as visitas do vídeo, os dois tempos, os dois limites e uma lista `movimento` que cobre a visita inteira. Cada item de `movimento` tem os dois tempos, `sinais` e o texto `nivel` com valor `pouco`, `deslocamento` ou `inconclusivo`. A dúvida sobre o movimento interrompe a contagem para o aviso. Se deixar de ser possível observar a presença na zona, encerre a visita.

Para a mesma combinação de doca, zona e rastro, as visitas não se sobrepõem, mesmo entre grupos. A pausa entre visitas consecutivas é `início seguinte − fim anterior`. Agrupe as visitas quando houver vínculo seguro, saída e retorno observados e pausa positiva menor ou igual ao valor de `pausa_entre_visitas_s`. Uma pausa maior, uma lacuna na observação do rastro ou o parâmetro nulo separam os grupos. Mesmo agrupadas, as visitas conservam seus limites e contagens independentes. A pausa nunca entra em `duracao_ativa_s`.

### Das zonas físicas para o resultado

Na análise, `mesa` mantém toda a visita à mesa. A zona informativa `circulacao` corresponde a toda a área física `trabalho`, inclusive em repouso e nas sobreposições. A zona `critica` corresponde a `proximidade` fora da mesa da mesma doca e do mesmo rastro. A mesa inclui a borda. O recorte separa as visitas críticas e seus movimentos. Os [diagnósticos físicos](presencas.md) preservam as visitas originais. O tempo de uma visita continua a ser medido mesmo quando uma detecção incerta impede o aviso.

## Ocorrências

Registre uma ocorrência por trecho contínuo que satisfaz a regra, mesmo se estiver truncado. Uma mudança na linha do tempo que preserve todas as condições da regra não divide o trecho. Os trechos informativos ficam nas linhas do tempo e nas visitas.

| Campo | Tipo e significado |
| --- | --- |
| `id`, `doca_id` | Identificador da ocorrência e referência à doca. |
| `tipo`, `decisao` | Textos conforme a tabela de combinações abaixo. |
| `visita_id` | Referência a uma visita da mesma doca que contém todo o intervalo, ou `null` nos casos indicados abaixo. |
| `inicio_s`, `fim_s`, `limite_inicio`, `limite_fim` | Tempos e limites do trecho observado, inclusive a parte anterior à confirmação. |
| `confirmacao_s` | Número igual a `inicio_s + limiar` para avisos. Deve ser menor ou igual a `fim_s`. Use `null` na revisão direta. |
| `motivo` | Texto que explica por que o trecho merece atenção. |
| `sinais` | Evidências específicas que sustentam a ocorrência. |
| `confianca` | Objeto com os textos `nivel` e `justificativa`. A justificativa explicita a qualidade e as limitações dos sinais. |

| `tipo` | `decisao` | `visita_id` | Evidência durante o intervalo |
| --- | --- | --- | --- |
| `espera_doca` | `aviso` | `null` | Porta aberta, `veiculo` igual a `false` e fluxo `sem_transferencia` por pelo menos `espera_doca_s`. |
| `permanencia` | `aviso` | Obrigatório | Na mesma visita à zona `critica`, movimento `pouco`, porta aberta e fluxo `sem_transferencia` por pelo menos `permanencia_s`. |
| `interacao` | `revisao` | Use `null` se não houver vínculo seguro. | Gesto localizado junto à fresta ou à base da porta, mesmo fechada. Sem limiar de tempo. |

Para uma interação, `processar` indica a região em `sinais`. Entre visitas do mesmo rastro e da mesma doca que contêm todo o episódio, prefere `critica`, depois `mesa` e por fim `circulacao`. Um gesto sustentado fora dessas visitas ou que atravessa seus limites sem caber em nenhuma delas recebe `visita_id` nulo. A escolha do vínculo não altera a duração das visitas.

A confiança é **heurística**. Use `alta` para sinais claros e consistentes, `media` quando há uma limitação localizada e `baixa` quando os sinais necessários ainda são distinguíveis com pouca nitidez. A escala descreve a evidência e não expressa uma probabilidade calibrada. Se faltar um sinal necessário, interrompa a avaliação mesmo que outros sinais sejam fortes.

## Resumo por doca

Em `resumo.estado_s`, distribua cada segundo da doca em uma única categoria. Os quatro números devem somar `T`.

| Campo | Trechos incluídos |
| --- | --- |
| `fechada` | Porta fechada. |
| `aberta_com_veiculo` | Porta aberta e `veiculo` igual a `true`. |
| `aberta_sem_veiculo` | Porta aberta e `veiculo` igual a `false`. |
| `inconclusivo` | Porta inconclusiva ou porta aberta com `veiculo` igual a `null`. |

Os demais campos de `resumo` também são números. Some as durações dos trechos indicados, usando zero quando não houver nenhum.

| Campo | Trechos incluídos |
| --- | --- |
| `espera_s` | Aberta sem veículo e fluxo `sem_transferencia`, inclusive antes do limiar e em esperas curtas. |
| `pausa_com_veiculo_s` | Aberta com veículo e fluxo `sem_transferencia`. |
| `operacao_s` | Fluxo `transferencia`, excluindo pausas. |
| `fluxo_inconclusivo_s` | Fluxo `ambiguo` ou `nao_observavel`. |
| `ocupacao_s` | União das visitas de todas as zonas da doca, com pelo menos um rastro visível. |
| `ocupacao_simultanea_s` | Parte de `ocupacao_s` com pelo menos dois rastros distintos ao mesmo tempo. |

Estado, fluxo e ocupação medem aspectos diferentes. Não some esses totais entre si. No exemplo sem ocorrências, os mesmos 3 s são inconclusivos tanto para o estado quanto para o fluxo. Os 35 s de espera vêm de dois trechos separados. No exemplo com ocorrências, as visitas duram 34 s e 18 s, com 18 s em comum. A ocupação é `34 + 18 − 18 = 34 s`. Um mesmo rastro em duas zonas conta uma vez por instante na doca.

Para obter o pico por doca, use `visao_doca.resultado.picos(dados)` com o objeto JSON lido. Em cada instante de entrada ou saída, aplique todas as mudanças daquele instante e conte os IDs distintos com ao menos uma visita ativa na doca. O maior valor é o pico, zero sem visitas. Os exemplos de 42 e 38 s têm picos de 2 e 1. Para conferir a maior permanência por zona no resumo do vídeo, tome o maior `fim_s − inicio_s` das visitas naquela doca e zona, inclusive sem avisos.

## Conferência no vídeo marcado

Vincule o vídeo pelo mesmo `video_id` e mantenha a origem, a duração e os tempos de apresentação. Para um instante `t`, localize a doca e os intervalos com `inicio_s ≤ t < fim_s`. Mostre os mesmos identificadores, sinais, decisão, confiança e incertezas do JSON. Antes de `confirmacao_s`, mostre apenas a observação em andamento. A revisão direta acompanha o gesto desde o início.

No exemplo de 42 s, em 28 s só o aviso da pessoa está confirmado. Em 30 s os dois avisos estão confirmados. Em 32 s o carrinho já passa e a visita continua. Em 38 s é possível localizar a interação junto à porta fechada. No exemplo de 38 s, em 19 s a pessoa continua visível e a doca está inconclusiva, sem aviso.

Se a confirmação cair entre quadros, preserve o instante exato no JSON e indique o aviso a partir do primeiro quadro apresentado nesse instante ou depois dele, ainda dentro do trecho. Se não houver tal quadro, inclusive quando `confirmacao_s = fim_s`, localize o último quadro do trecho e indique o instante exato como **marcador de fim** na revisão. Por exemplo, em `[0, 30)` marque a confirmação em 30 s na borda final. Não antecipe o aviso para o quadro anterior, não o atribua ao trecho seguinte e não acrescente um quadro ao vídeo.
