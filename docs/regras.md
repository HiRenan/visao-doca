# Regras de revisão de docas e presenças

O módulo `visao_doca.avisos` aplica as duas regras de duração a trechos já observados. O comando [`processar` com modelo](../README.md#processar-com-análise-visual) reúne essas decisões e as revisões de `visao_doca.gestos` no vídeo marcado e no [JSON](contrato-json.md). Sem o modelo, a cópia tem relógio e indica ausência de análise visual.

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

Para a permanência, a **área crítica** é a zona `proximidade` fora da `mesa` da mesma doca. A mesa inclui as bordas. Entrar nela interrompe a contagem desse rastro, mesmo que continue dentro de `proximidade`. Ao voltar, a contagem recomeça do zero. Estar apenas na zona `trabalho` não basta. As visitas físicas e as ocupações por zona permanecem inteiras. A mesa de outra doca ou a presença de outra pessoa à mesa não cortam a contagem. A espera da doca independe da ocupação da mesa.

Use um identificador temporário por rastro no vídeo. Registre uma visita desde a primeira posição observada na zona até a saída, a perda de observação ou o fim do arquivo. Meça também passagens breves e visitas à mesa. Diferencie pouco deslocamento, deslocamento claro e movimento inconclusivo conforme a posição do corpo na geometria calibrada. Se só o movimento ficar incerto, preserve a presença ainda visível.

Cada retorno abre outra visita. Uma pausa máxima configurada pode agrupar visitas do mesmo rastro na mesma doca e zona quando a saída e o retorno forem observados com vínculo seguro. Sem valor configurado, mantenha cada visita separada. A duração ativa de presença soma apenas os trechos na zona, inclusive durante transferências. Exclua a pausa e recomece a contagem de permanência a cada visita. Se o vínculo for incerto, use outro rastro sem presumir que seja a mesma pessoa.

### Interações

Confira em que região houve movimento, como ele começou e quando recuou. O programa mede posições de caixas e diferenças entre imagens. Esses sinais não identificam uma mão, contato, conteúdo ou transferência. Nunca atribua identidade, intenção ou crime.

O detector de pessoas continua a 2 Hz. Para localizar um gesto entre amostras, a análise reutiliza a leitura de todos os quadros do fluxo e projeta as [laterais e a base calibradas](observacoes.md#como-calibrar-uma-vista) no recorte. A avaliação independe de abertura, veículo, operação ou mesa. Uma base de porta fechada pode estar visível mesmo quando a avaliação de transferência não se aplica.

1. A posição inferior da caixa deve se aproximar da região móvel em pelo menos 12% da altura de uma caixa anterior do mesmo rastro nos últimos 2 s. A janela busca evidência anterior. Não há espera para confirmar um gesto.
2. A referência usa dois quadros locais estáveis. A diferença de pelo menos 24 níveis na média dos canais RGB deve formar blocos vizinhos de 2 × 2. Uma mesma região conexa deve chegar à faixa e à vizinhança de um único corpo. O ponto de referência do corpo fica no eixo da caixa, 70% da altura acima do ponto inferior. Meça as distâncias a partir desse ponto. A região deve passar a uma distância de até 18% da altura da caixa e alcançar a faixa a uma distância de pelo menos 20%.
3. Em quadros consecutivos, a região móvel precisa conservar pelo menos quatro blocos de 2 × 2 nas mesmas posições da grade do vão. Para escolher a ponta mais distante na faixa e medir seu movimento, use a posição e a altura da caixa do início do gesto. A ponta precisa avançar pelo menos 8% dessa altura e recuar pelo menos 6% a partir do maior alcance. Um salto superior a 30% da altura entre imagens quebra a sequência.

A revisão cobre do primeiro sinal localizado ao primeiro PTS de retorno à referência. O canto pode citar lateral e base no mesmo episódio. Um novo alcance após o retorno pode produzir outra revisão na mesma visita. Se duas docas explicarem simultaneamente o gesto do mesmo rastro, a análise se abstém. Confira os [critérios de vínculo com a visita](contrato-json.md#ocorrências).

A aquisição da referência pode recomeçar durante a aproximação sem apagar as posições observadas. Já uma lacuna de imagens acima de 0,25 s, perda do rastro ou perda de visibilidade exige uma nova aproximação. A análise verifica a visibilidade em cada quadro, inclusive entre duas amostras de pessoa. O descarte de evidência afeta só a revisão do gesto e preserva a medição independente das visitas.

- **Rastro.** A janela central tem largura de 20% e altura de 80% da altura estimada da pessoa. Pode incluir a parte abaixo do vão. A cada dois pixels nos dois eixos, a análise mede a média dos canais RGB e descarta 5% dos valores em cada extremo para reduzir o efeito do ruído. Se a amplitude restante ficar abaixo de 24 níveis, interrompe o alcance e descarta as posições anteriores daquele rastro na doca. O mesmo acontece se mais de 80% dos pontos variarem pelo menos 24 níveis entre janelas consecutivas de mesmas dimensões, mesmo que a cobertura tenha contraste. A próxima posição visível inicia outra série.
- **Vão.** A análise descarta as posições de todos os rastros da doca se a diferença entre o tom máximo e o mínimo no vão ficar abaixo de 24 níveis, se mais de 20% dos pontos estiverem nos extremos de luz (até 4 ou a partir de 251) ou se mais de 8% mudarem em relação à referência.
- **Mudança distante.** Abaixo desses limites globais, uma mudança separada pode coexistir com outro gesto. A análise ignora um componente se ele permanecer fora da faixa de 18% da altura para cada lado do eixo de todos os corpos visíveis, do topo aos pés, e não ocupar nenhum bloco do último alcance de um gesto em curso. Uma mudança sobre a ponta pode impedir a confirmação do retorno.
- **Recuperação local.** Quando uma pessoa aparece ou volta a ficar visível, a análise atualiza a referência nos blocos da mudança junto a ela. Assim, outra pessoa pode iniciar ou continuar um alcance em uma região separada. Se a mesma mudança atingir a vizinhança de outro corpo ou ocupar blocos do último alcance em curso, a análise interrompe a sequência sem confirmar recuo. A pessoa que reapareceu ainda precisa de uma nova aproximação observada.
- **Retorno encoberto.** Quando o sinal de um rastro desaparece, a análise verifica se algum bloco do último alcance ainda está ocupado por um sinal atribuído a outro rastro. Nesse caso, descarta o gesto encoberto e interrompe o alcance que compartilha o bloco. A mudança é ambígua e não sustenta um novo alcance naquele quadro. Os gestos em regiões separadas continuam. Enquanto os dois sinais permanecem visíveis, cada gesto segue os critérios de continuidade do próprio rastro.

Essas proporções são hipóteses técnicas. Uma roupa uniforme ou um deslocamento rápido para fora da janela pode interromper a aproximação. Uma cobertura parcial ou gradual com textura pode passar despercebida. O método pode perder um gesto já em curso no início da gravação, sem retorno ou com pouco contraste. Uma sombra ou um objeto com o mesmo percurso junto ao corpo pode gerar uma revisão indevida. A confiança média descreve a limitação de amostrar o corpo e estimar a extensão por contraste.

#### Conferir os controles sintéticos

Na raiz, com os opcionais do README e o peso local em `VISAO_DOCA_YOLOX`, execute em PowerShell

```powershell
python -B -m unittest discover -s tests -p "test_gestos*.py" -v
python -B -c "import sys; sys.path.insert(0, 'tests'); from ensaio_gestos import comparar, custo; comparar(); custo()"
```

Na matriz de 18 cenas com caixas controladas a 2 Hz, o controle de proximidade mede a distância do ponto inferior à faixa mais próxima. Propõe um trecho enquanto essa distância não exceder 45% da altura da caixa. Cada referência pode corresponder a uma única previsão na mesma doca, visita e região com sobreposição de tempo. O canto admite uma das duas faixas. Um acerto assim pode ter limites imprecisos. Por visita, conte se houve alguma revisão, mesmo que dois gestos caibam nela.

| Método | Episódios encontrados de 11 | Perdidos | Falsos | Duplicatas | Visitas encontradas de 10 | Visitas com falso aviso |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Proximidade | 10 | 1 | 7 | 0 | 10 | 7 |
| Aproximação, extensão e recuo | 9 | 2 | 0 | 0 | 8 | 0 |

A proximidade agrupou dois gestos e sinalizou até a passagem paralela. A sequência separou o gesto de 1,1 a 1,4 s do gesto de 1,5 a 1,8 s. Perdeu o gesto sem aproximação e o gesto sem retorno. Em MP4 com YOLOX real, a silhueta desenhada gerou uma revisão e a mesma silhueta parada após se aproximar não gerou nenhuma. Outra figura, mais simples, passou despercebida pelo detector. Os desenhos permitem reproduzir o comportamento e medir o custo local. A acurácia em câmera depende de uma referência humana independente.

Fora da matriz, a perda de imagem antes do gesto, a alternância de duas manchas separadas e a variação da altura da caixa sobre uma forma estática deixaram de gerar revisões. Uma nova aproximação visível após a perda e um recuo visível durante a mudança de altura continuaram a gerar revisões. Um retângulo que desceu e voltou junto ao tronco ainda gerou um falso aviso, tanto com caixas fornecidas quanto com o detector local.

Em 36 variações a 10 e 30 Hz com caixas fornecidas, uma cobertura pequena entre amostras deixou de gerar 18 atribuições indevidas. Os 36 episódios esperados foram preservados, inclusive os da outra pessoa visível e os precedidos de nova aproximação. As visitas permaneceram iguais às dos controles com as mesmas caixas.

Em outro ensaio com duas pessoas, a retirada da cobertura podia coincidir com uma amostra do detector, antes ou durante o gesto da outra pessoa. Em 180 variações a 10 e 30 Hz com caixas fornecidas, a recuperação local preservou os 240 episódios esperados, sem revisões extras. Antes da correção, 36 se perdiam. Na CLI com YOLOX-S e duas silhuetas desenhadas, o JSON e o vídeo mantiveram a revisão de 1,1 a 1,4 s e, com o gesto antecipado, de 0,9 a 1,2 s.

Em 48 variações com duas figuras, uma faixa podia cobrir a ponta no instante do retorno e chegar até a segunda figura. Com imagens a 10 e 30 quadros por segundo e caixas fornecidas a 2 Hz, a análise preservou os 16 retornos visíveis e se absteve nos 32 encobertos. Antes, 16 dos retornos encobertos geravam revisões indevidas.

Em 1.000 quadros RGB de 640 × 360 a 10 Hz com uma doca e um rastro, a mediana de CPU do Python passou de 0,172 s para 0,539 s ao acrescentar a revisão ao fluxo. O custo adicional foi de cerca de 0,37 ms por quadro. O ensaio alternou seis execuções de cada versão depois do aquecimento. A medição em memória exclui inferência, decodificação e gravação do MP4.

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
| Um rastro por 31 s em proximidade, com pouco movimento, na mesa de 12 a 19 s, porta aberta sem veículo nem operação | A mesa separa dois trechos de 12 s. A ocupação continua em 31 s. Só a doca gera aviso, aos 30 s. |
| Gesto na base da porta fechada ou mão encoberta durante todo o suposto gesto | Revise apenas o primeiro caso, desde que o movimento esteja localizado. |
| [Exemplo com ocorrências](exemplos/com-ocorrencias.json) | Aviso de permanência aos 28 s e de espera aos 30 s. O carrinho encerra os dois avisos aos 32 s. A visita continua e há um gesto em `[38, 40)`. |
| [Exemplo sem ocorrências](exemplos/sem-ocorrencias.json) | A visita de 38 s alcança as duas bordas do arquivo. A obstrução em `[18, 21)` separa 18 s e 17 s de espera. Nenhum trecho confirma aviso. |

Esses casos verificam a interpretação das regras. A acurácia visual em novas cenas exigirá avaliação local com referência humana independente.

### Reproduzir as decisões sem vídeo

Na raiz do projeto, execute com a biblioteca padrão do Python.

```console
python -B -S -m unittest discover -s tests -p "test_avisos*.py" -v
```

Nos dois exemplos, os testes passam a `avisos.medir` apenas a doca, a duração, a linha do tempo e as visitas com movimento. A zona `critica` já vem delimitada. Cada visita individual das [presenças por zona](presencas.md) traz a zona física em seu lugar. Se houver PTS, informe `escala_pts` e a duração exata em segundos como `Fraction(duracao_pts, escala_pts)`. A cobertura precisa explicitar os trechos inconclusivos. O ensaio devolve o resumo por doca e os trechos elegíveis, inclusive curtos, em frações de segundo.

Use `avisos.decidir(medidas, espera_doca_s=30, permanencia_s=20)` para variar só os limiares. A confiança média é uma ressalva heurística sobre o vínculo e a visibilidade. Cada aviso reúne os sinais dos intervalos que o sustentam. A saída fica na memória, sem gerar identificadores finais ou avaliar gestos.

No controle da mesa, mantenha os mesmos 45 s de proximidade e acrescente a visita do mesmo rastro à mesa em `[12, 23)`. A confirmação da pessoa passa de 20 s para 43 s. A espera da doca continua confirmada em 30 s. Ao testar um limiar de permanência de 12 s, os dois trechos confirmam avisos separados em 12 e 35 s. A presença e a ocupação da doca continuam com os mesmos 45 s.

### Cruzar as medições locais

Para uma mesma faixa e doca, `operacao.linha_do_tempo(faixa, estados, fluxos)` intercala os limites em PTS dos intervalos de `intervalos.resumir` e do fluxo. As duas séries devem cobrir todo o arquivo. Uma porta inconclusiva impede avaliar a transferência. O inverso não vale. Uma obstrução do vão pode interromper as duas contagens e preservar o estado da porta.

Use `visitas, incertas = operacao.presencas(rastros.medir(observacoes))` e passe as visitas e `deteccoes_incertas=incertas` a `avisos.medir`. A segunda coleção indica por ID de visita quando posição, altura e escore do detector se repetiram exatamente em todas as amostras de um vínculo contínuo, com pelo menos duas leituras. Uma retomada inicia outra comparação. O ensaio preserva as visitas, o movimento e a ocupação, mas se abstém de emitir o aviso de pessoa quando a detecção é incerta.

No controle de 32 s, essa cautela evita um aviso falso sobre um objeto fixo. Se uma pessoa produzir as mesmas leituras, perde-se um aviso válido. Qualquer variação do escore, altura ou posição pode também deixar passar um falso positivo. O controle de posição imóvel com altura variável confirma a permanência em 20 s a 10 e 30 Hz. No ensaio com saída da mesa aos 22 s, o último passo de 42 a 42,1 s ainda conta como presença e o movimento fica inconclusivo. O aviso se confirma exatamente em 42 s.

## Decisões de negócio em aberto

| Pergunta | Conduta até a resposta |
| --- | --- |
| Qual é o prazo de entrega? | Manter a especificação sem prometer data. |
| Quem tem autorização para permanecer à mesa? | Medir a presença como informação, sem classificar autorização nem emitir aviso pela mesa. |
| Quais pausas são normais na operação? | Testar os dois tempos configuráveis. Evitar concluir que toda espera acima do limiar é indevida. |
| Por qual canal entregar os resultados? | Manter o uso local, sem contatar pessoas, enviar ou publicar material. |
