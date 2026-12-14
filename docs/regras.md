# Regras de revisão de docas e presenças

Esta especificação orienta a futura análise local em CPU. O comando `processar` gera uma cópia com relógio e um JSON sem análise visual. As [observações experimentais](observacoes.md) ficam em arquivo separado e ainda não aplicam estas regras. O [contrato JSON](contrato-json.md) mostra como conferir os mesmos intervalos no resultado e no vídeo marcado.

| O que revisar | Quando sinalizar |
| --- | --- |
| Espera da doca | **30 s contínuos** com a porta aberta, sem veículo e sem transferência visível pelo vão observável. |
| Permanência de uma pessoa | **20 s contínuos** de pouca movimentação na área crítica visível, com porta aberta e ausência observável de operação, com ou sem veículo. |
| Interação junto à porta | Gesto visível e localizado na fresta ou na base, inclusive com a porta fechada. Revisão sem tempo mínimo. |

Os dois tempos são hipóteses configuráveis. Medem quanto foi possível observar. Uma pessoa quase imóvel pode estar trabalhando e uma espera longa pode fazer parte da rotina.

## O que observar

Calibre por câmera a abertura, a faixa onde o veículo encosta e as zonas de presença. Use a posição e a trajetória visíveis. Nome do arquivo, identificador da câmera, horário esperado e anotações humanas não determinam o resultado.

### Porta, veículo e fluxo

Registre o estado de cada doca desde a primeira observação. Uma mudança visível encerra o trecho anterior e abre outro. Distinga **fechada**, **aberta com veículo** e **aberta sem veículo**. Reserve o tempo **inconclusivo** para quando faltar evidência da posição da porta ou, com ela aberta, da presença ou ausência do veículo. Preserve as observações que continuarem possíveis.

Avalie o fluxo pelo vão separadamente do estado da porta.

| Observação | Como delimitar o trecho |
| --- | --- |
| Operação ativa | Confirme a transferência quando a trajetória visível de um volume ou equipamento cruzar o vão de forma coerente. Marque a passagem desde o início observado desse deslocamento no vão até o fim da travessia. Exclua as pausas entre passagens. |
| Sem transferência visível | O vão está aberto e observável, sem passagem de carga ou equipamento. Meça desde o primeiro instante em que isso for visível até a situação mudar. |
| Fluxo ambíguo | Há movimento, mas a trajetória não permite decidir se houve cruzamento. Interrompa a contagem desde o início da dúvida. |
| Sem visibilidade | Uma obstrução ou falta de imagens impede avaliar a passagem. Marque a lacuna até recuperar a visão. A porta e o veículo podem continuar identificáveis. |
| Porta fechada | A avaliação de transferência pelo vão deixa de se aplicar. A base da porta ainda pode estar visível. |

Um veículo parado, pessoas andando em paralelo ao vão, movimento junto à mesa e um gesto isolado não comprovam transferência. Se o vão continuar livre para observação, esses movimentos por si só não interrompem a espera. Se puderem esconder uma passagem, registre a incerteza.

### Pessoas e visitas

Use um identificador temporário por rastro no vídeo. Registre uma visita desde a primeira posição observada na zona até a saída, a perda de observação ou o fim do arquivo. Meça também passagens breves e visitas à mesa. Diferencie pouco deslocamento, deslocamento claro e movimento inconclusivo conforme a posição do corpo na geometria calibrada. Se só o movimento ficar incerto, preserve a presença ainda visível.

Cada retorno abre outra visita. Uma pausa máxima configurada pode agrupar visitas do mesmo rastro na mesma doca e zona quando a saída e o retorno forem observados com vínculo seguro. Sem valor configurado, mantenha cada visita separada. A duração ativa de presença soma apenas os trechos na zona, inclusive durante transferências. Exclua a pausa e recomece a contagem de permanência a cada visita. Se o vínculo for incerto, use outro rastro sem presumir que seja a mesma pessoa.

### Interações

Descreva o que se moveu, onde e o que ficou encoberto. Por exemplo, uma mão desce até a fresta inferior, a borda encobre os dedos e a mão se afasta. A trajetória visível justifica rever o trecho. O contato pode ser incerto. A simples presença perto da porta ou um movimento sem localização suficiente não justificam a revisão. Nunca atribua identidade, intenção ou crime.

## Como decidir

Use os tempos de apresentação dos quadros em segundos desde o início do arquivo. Cada trecho `[início, fim)` inclui o início e exclui o fim. O primeiro instante em que a condição deixa de valer encerra o trecho. A duração é `fim − início`. Marque os limites cortados pelo início ou fim da gravação e os limites causados por perda de observação. Não extrapole além do trecho visível.

| Ocorrência | Início observado | Confirmação ou revisão | Fim observado ou interrupção |
| --- | --- | --- | --- |
| Espera da doca | Primeiro instante com porta aberta, veículo ausente e vão observável sem transferência. | Um aviso ao completar o tempo de espera. | Transferência, chegada de veículo ou fechamento. Interrompa se perder certeza de qualquer condição. |
| Permanência | Primeiro instante da mesma visita com pouco movimento na área crítica, porta aberta e vão observável sem operação. | Um aviso ao completar o tempo de permanência. | Deslocamento, saída, transferência ou fechamento. Interrompa se faltar evidência da zona, do rastro, do movimento, da abertura ou do fluxo. |
| Interação | Primeiro sinal localizado na fresta ou na base. | Encaminhe diretamente para revisão. Não há confirmação por duração. | Fim do gesto, afastamento ou perda da evidência localizada. |

- **Antes do limiar**, a observação fica na linha do tempo ou na visita. **Ao atingir o limiar**, registre uma única ocorrência desde o início observado, com confirmação em `início + limiar`. Vale a igualdade, mesmo quando a confirmação coincide com o fim. Se a condição continuar, estenda apenas o fim.
- **Com veículo**, a pausa é informativa para a doca. A presença continua sujeita à regra própria. Uma mudança de veículo por si só não reinicia o tempo da pessoa se a abertura e o fluxo permanecerem observáveis.
- **Durante a operação**, encerre as duas contagens. Mantenha as visitas e a medição do movimento. Ao terminar o trabalho visível, inicie novas contagens se todos os requisitos voltarem a valer.
- **Em uma lacuna**, interrompa apenas as contagens que dependem do sinal perdido. Preserve avisos já confirmados até a borda da lacuna. Ao recuperar a evidência, comece do zero. Nunca some as durações dos dois lados para confirmar um aviso.

Alterar um limiar muda as decisões. Os intervalos medidos de presença, movimento, estado e fluxo permanecem iguais.

## Cenários sintéticos para conferência

Considere os tempos iniciais e condições observáveis durante todo o trecho, salvo indicação em contrário.

| Caso | Resultado esperado |
| --- | --- |
| Doca aberta sem veículo nem transferência por 29,99 s ou por 30 s | Com 29,99 s, só espera medida. Com 30 s, aviso no limite final, inclusive se o arquivo acabar ali. |
| Pouco movimento em área crítica, doca aberta sem operação por 19,99 s ou por 20 s | Ambas as visitas ficam registradas. Só a segunda gera aviso, aos 20 s. |
| Carga cruza o vão entre duas esperas de 12 s e 19 s sem veículo | Operação durante a passagem. Nenhum aviso de doca. |
| Pessoas caminham em paralelo ao vão durante 31 s de espera com porta aberta, sem veículo e com visão livre | A circulação não comprova transferência. Aviso de doca aos 30 s. |
| Veículo parado por 35 s, vão aberto sem operação, pessoa quase imóvel na área crítica pelos primeiros 22 s | Pausa informativa da doca. Aviso de permanência aos 20 s. |
| Passagem de 4 s na área crítica ou 45 s à mesa | Ambas informativas para a pessoa. A doca segue sua própria regra. |
| Fluxo ambíguo após 31 s de espera elegível, com a porta ainda visível | Aviso confirmado em 30 s e interrompido em 31 s. Mantenha o estado observado da porta. |
| Duas visitas de 12 s à mesma zona, com saída e retorno observados | Com vínculo seguro, 24 s de presença ativa e nenhum aviso de permanência, mesmo se agrupadas. Se o vínculo for incerto, separe os rastros. |
| Gesto na base da porta fechada ou mão encoberta durante todo o suposto gesto | Revise apenas o primeiro caso, desde que o movimento esteja localizado. |
| [Exemplo com ocorrências](exemplos/com-ocorrencias.json) | Aviso de permanência aos 28 s e de espera aos 30 s. O carrinho encerra os dois avisos aos 32 s. A visita continua e há um gesto em `[38, 40)`. |
| [Exemplo sem ocorrências](exemplos/sem-ocorrencias.json) | A visita de 38 s alcança as duas bordas do arquivo. A obstrução em `[18, 21)` separa 18 s e 17 s de espera. Nenhum trecho confirma aviso. |

Esses casos verificam a interpretação das regras. A acurácia visual em novas cenas exigirá avaliação local com referência humana independente.

## Decisões de negócio em aberto

| Pergunta | Conduta até a resposta |
| --- | --- |
| Qual é o prazo de entrega? | Manter a especificação sem prometer data. |
| Quem tem autorização para permanecer à mesa? | Medir a presença como informação, sem classificar autorização nem emitir aviso pela mesa. |
| Quais pausas são normais na operação? | Testar os dois tempos configuráveis. Evitar concluir que toda espera acima do limiar é indevida. |
| Por qual canal entregar os resultados? | Manter o uso local, sem contatar pessoas, enviar ou publicar material. |
