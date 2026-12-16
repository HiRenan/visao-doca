# Ensaio de fluxo pelo vão em CPU

O ensaio experimental `visao_doca.fluxo` procura o deslocamento de um volume aparente através da base do vão. Usa uma câmera fixa e a [calibração por câmera](observacoes.md#como-calibrar-uma-vista). Uma trajetória compatível com a passagem de carga ou equipamento é evidência heurística. A forma e a direção sozinhas não identificam o objeto.

As [regras de espera e permanência](regras.md) consomem os intervalos de fluxo, inclusive os inconclusivos. Tanto `ambiguo` quanto `nao_observavel` interrompem as duas contagens. Uma pausa com veículo é informativa para a doca. A presença continua durante a operação. O ensaio roda em memória e mantém a CLI e os arquivos de diagnóstico existentes.

## Reproduzir

Execute cada comando na raiz do projeto. O primeiro usa apenas a biblioteca padrão. O segundo usa NumPy e Pillow para os controles com desenhos. O último também requer FFmpeg e FFprobe para os MP4 sintéticos em pastas temporárias.

```console
python -B -S -m unittest discover -s tests -p "test_avisos*.py" -v
python -B -m unittest discover -s tests -p "test_fluxo.py" -v
python -B -m unittest discover -s tests -p "test_ensaio_fluxo.py" -v
```

Nos desenhos, a porta aberta é fornecida separadamente para isolar a avaliação do fluxo. Nos MP4, a função `ensaiar` em `tests/test_ensaio_fluxo.py` estima também os [estados](estados.md). A primeira leitura do vídeo fornece os estados por PTS. A segunda fornece a `fluxo.estimar` os pares de PTS relativo e quadro RGB do mesmo recorte. A sequência de PTS deve coincidir com a da faixa. `operacao.linha_do_tempo` intercala as mudanças de estado e de fluxo antes da medição dos avisos.

## O que sustenta cada trecho

- **Visibilidade.** O ensaio mede 96 colunas centrais da base, deixando 2% de margem de cada lado. São 16 linhas de cada lado da soleira. Cada célula corresponde a 1% da largura da base por 1% da menor altura lateral. A faixa precisa caber no recorte. Base e altura devem ter ao menos 100 pixels na imagem de análise. A componente da direção unitária perpendicular à base deve ter módulo de pelo menos 0,4.
- **Referência.** Uma coluna dá apoio quando a diferença entre a maior e a menor média RGB nas quatro linhas centrais atinge 20 níveis. Para iniciar, duas imagens consecutivas precisam ter ao menos 90% de apoio e nenhuma mudança relevante entre elas. A medição inclui a primeira. Apoio abaixo de 65%, mais de 20% de pontos extremos de luz ou mudança em mais de 35% da faixa impedem avaliar a passagem. A referência é descartada nesses casos, ao perder a abertura ou quando o passo de PTS excede 0,25 s.
- **Deslocamento.** A diferença para a referência precisa atingir 16 níveis. Só contam pontos que pertencem a um bloco de 2 × 2 células com mudança. Isso reduz o efeito de linhas isoladas na compressão, mas pode perder detalhes estreitos. A análise começa com seis pontos na faixa. Uma região de até 5 por 5 células que não alcança cinco células dos dois lados ou um movimento paralelo com a base exposta não interrompem a espera por si sós. O paralelo exige deslocamento lateral de pelo menos oito células entre as pontas e variação perpendicular de até quatro.
- **Movimentos simultâneos.** Duas colunas vazias consecutivas separam regiões. Com a quantidade estável, o ensaio acompanha cada uma pela ordem lateral e verifica se há pontos alterados em alguma das duas linhas junto à soleira. Se só uma região toca a base, avalia o percurso dela. Se mais de uma toca, há dúvida desde o início. Se nenhuma toca, só mantém a espera quando todos os percursos são paralelos ou pontuais com a base visível. Nas mesmas colunas, duas linhas vazias podem separar movimentos. Nesse caso, o centro conjunto em paralelo só sustenta a espera se a soleira ficar livre.
- **Entradas e saídas em instantes diferentes.** Quando a quantidade varia, a espera só continua com apoio de pelo menos 90% durante todo o trecho, sem contato com a soleira nem regiões fragmentadas. Entre imagens consecutivas, cada região admite no máximo uma antecessora e uma sucessora a até oito células na lateral. Uma ausência encerra o percurso. Cada percurso precisa permanecer do mesmo lado e satisfazer o critério de paralelo por conta própria. Em caso de dúvida, inclusive se houver uma possível fusão ou divisão, o trecho inteiro fica ambíguo.
- **Passagem.** A trajetória requer pelo menos quatro imagens e centros em lados opostos, a pelo menos cinco células da base nas duas pontas. A caixa deve ter largura de 9 a 35 células e pelo menos 45% de preenchimento, sem duas linhas ou colunas vazias consecutivas no interior. Em pelo menos uma leitura precisa tocar a base com altura de quatro células ou mais. O passo máximo é de oito células na lateral e nove na perpendicular, com recuo de até uma. Em pixels, a distância entre os extremos deve atingir 80% do percurso e o cosseno com a direção calibrada precisa atingir 0,9 em módulo. O sinal indica o sentido.
- **Pausas e dúvida.** Uma sequência compatível conta desde a primeira mudança até o primeiro PTS fora dela, sem a pausa entre passagens. Variação de até meia célula em cada eixo por pelo menos 0,25 s entre leituras indica parada. A espera continua se a parada ficar fora da soleira e o percurso completo mostrar movimento paralelo ou pontual com a base visível. Se a região parada ou o movimento paralelo encobrir a base, o fluxo fica não observável. Nos demais casos, a parada interrompe a contagem por dúvida.

## Controles e limites

Nos desenhos a 10 Hz, a primeira passagem foi de 0,3 a 1,4 s e a de volta foi de 1,7 a 2,8 s. Os 0,3 s de pausa ficaram fora da operação. Na segunda projeção, uma passagem entre 0,4 e 1,5 s ficou ambígua ao trocar a direção por outra incompatível. O movimento paralelo com o vão visível, o veículo parado, o gesto pequeno e o movimento externo não produziram transferências. A cobertura da base por uma região em movimento paralelo interrompeu a espera.

Nos três MP4 sintéticos H.264 a 640 × 360, o ensaio encontrou as duas passagens previstas e o único aviso esperado. Não houve aviso falso nesses três controles.

| Cena | Resultado local |
| --- | --- |
| Espera de 31 s, 155 quadros | Circulação paralela de 14,8 a 16,2 s sem encobrir as arestas laterais. Espera contínua e aviso em 30 s. |
| Obstrução em 2,6 s, 26 quadros | Porta aberta durante toda a cena. A perda de visão de 1 a 1,6 s separou duas esperas de 1 s. Nenhum aviso mesmo com limiar de 1,5 s. |
| Ida e volta em 5,7 s, 56 quadros | PTS irregulares, com origem em 1,2 s. Passagens de 1,3 a 2,4 s e de 2,9 a 4 s em relação ao início do arquivo. Espera de 2,7 s no total e porta fechada nos últimos 0,8 s. |

No primeiro ensaio do terceiro MP4, a volta ficou ambígua. Uma linha isolada de 15 pontos na imagem comprimida pareceu uma segunda região móvel. O apoio em 2 × 2 células recuperou a volta. Na versão atual, a leitura do fluxo, incluindo a segunda decodificação, levou 0,159 s, 0,079 s e 0,113 s na ordem da tabela. A CPU do Python, sem os subprocessos de vídeo, consumiu respectivamente 0,078 s, 0,016 s e 0,047 s. São medianas de três execuções locais por cena.

Em seis controles a 5 Hz, a porta permaneceu aberta sem veículo e uma visita independente durou 31 s. A carga cruzou a base de 14,4 a 16,6 s tanto sozinha quanto com dois movimentos laterais simultâneos. Nos dois casos, cada espera durou 14,4 s e nenhum aviso foi emitido. Os movimentos laterais sozinhos, a circulação paralela, a circulação com pausa e o gesto com pausa mantiveram os 31 s de espera. Nesses quatro controles, o ensaio confirmou a permanência aos 20 s e a espera aos 30 s. Antes da correção, a travessia simultânea gerava dois avisos indevidos e as pausas fora da soleira causavam a perda de quatro avisos.

Ao atrasar o segundo movimento paralelo em um ou três quadros ou antecipar sua saída em um quadro, a espera passou de 28,8 s em dois trechos para 31 s contínuos. Os dois avisos voltaram em cada caso. Quando uma carga cruzou a soleira durante a entrada ou saída do outro movimento, o trecho de 14,4 a 16,6 s continuou ambíguo, sem avisos.

A ordem e a proximidade lateral são hipóteses. Duas regiões que trocam de posição entre imagens podem confundir a associação. Quando as colunas se juntaram no controle de aproximação, o ensaio se absteve de confirmar a passagem.

**Erros possíveis.** Uma caixa da mesma cor do piso de um lado do vão perdeu a travessia. Só o outro lado apresentou movimento suficiente e o fluxo ficou ambíguo. Outra travessia com uma parada de 1,2 s na soleira ficou dividida em duas aproximações ambíguas e uma obstrução. O ensaio não sabe se o mesmo volume reapareceu. Uma pessoa, uma sombra ou um reflexo com a mesma forma e o mesmo percurso de uma carga podem simular uma transferência. Uma obstrução estável com uma borda no lugar da soleira pode simular uma referência livre. O recorte, a frequência de imagens, a compressão e o contraste afetam os resultados.

Para conferir outras câmeras, compare localmente com uma referência humana independente. Marque por doca o tempo da porta aberta, a visibilidade do vão, o começo e o fim de cada passagem, as pausas e as obstruções. Compare erros de tempo, passagens perdidas ou espúrias, abstenções e avisos falsos. Separe os erros de estado, fluxo, presença e decisão temporal.
