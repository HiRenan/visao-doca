# Ensaio de estados das docas em CPU

O módulo experimental `visao_doca.estados` mede a estrutura visível no vão de cada doca em todos os quadros de um MP4 local. O resultado é um diagnóstico em JSONL para conferir os sinais, a persistência e as lacunas. Os controles sintéticos mostraram uma limitação importante. **Em uma das vistas, o baú e um corredor com degrau deram a mesma leitura de porta aberta com veículo incerto.** A avaliação em câmeras depende de calibração conferida e referência humana independente.

O ensaio não avalia transferência, pessoas ou alertas. Um compartimento visível pode estar parado. O vídeo com relógio e o JSON 1.0 de `processar` e o JSONL de pessoas de `observar` permanecem independentes.

## Reproduzir os dois exemplos

Use o [ambiente do projeto](../README.md#verificar-o-ambiente), o FFmpeg com os filtros descritos em [observações locais](observacoes.md) e NumPy. Pillow só é necessário aqui para desenhar os exemplos. O ensaio dispensa modelos e ONNX Runtime. As versões usadas foram Python 3.13.5, FFmpeg e FFprobe 8.0.1, NumPy 2.2.1 e Pillow 11.3.0. A ajuda funciona só com a biblioteca padrão.

Na raiz do projeto, rode em PowerShell. Cada execução cria uma pasta temporária nova fora do repositório.

```powershell
python -m visao_doca.estados --help
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("ensaio docas " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
python -c "import sys; sys.path.insert(0, 'tests'); from pathlib import Path; from cenas_docas import duas_docas; from reserva_docas import reserva; p = Path(sys.argv[1]); duas_docas(p/'duas.mp4', p/'duas.json'); reserva(p/'reserva.mp4', p/'reserva.json')" "$pasta"
python -m visao_doca.estados "$pasta/duas.mp4" --camera ensaio --config "$pasta/duas.json" --saida "$pasta/duas.jsonl"
python -m visao_doca.estados "$pasta/reserva.mp4" --camera vista --config "$pasta/reserva.json" --saida "$pasta/reserva.jsonl"
$linhas = Get-Content -LiteralPath "$pasta/duas.jsonl" -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json }
$linhas[-2].intervalos | Format-Table inicio_s, fim_s, porta, veiculo, confirmacao_porta_s, confirmacao_veiculo_s
$linhas[-1].estado_pts | Format-List
($linhas | Where-Object { $_.tempo_s -eq 2.6 }).docas.A | ConvertTo-Json -Depth 8
Get-Content -LiteralPath "$pasta/reserva.jsonl" -Tail 1 -Encoding UTF8 | ConvertFrom-Json | Select-Object -ExpandProperty estado_s | Format-List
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

As nove cenas duram 1 s cada e usam outra projeção, espaçamento, cores e resolução. Ficaram separadas dos ajustes. Na execução local, o painel e o pátio livre ocuparam 1 s cada. Nos 7 s inconclusivos, ainda se observou abertura no baú, no baú com a lateral coberta, no piso sem contexto e no corredor com degrau. A porta ficou inconclusiva no painel obstruído, na moldura sem profundidade e no reflexo. O baú completo foi uma perda. O apoio da segunda borda da soleira atingiu apenas 12,8% no primeiro quadro desse trecho. Esses controles não medem desempenho em gravações reais.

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
| Estrutura | Diferenças entre vizinhos opostos de pelo menos 10 ou 18% do contraste, valendo o maior. Mais de 50% de pontos de borda no bloco superior ou no das oblíquas deixam a estrutura incerta. |
| Painel | Pelo menos três juntas entre as linhas 8 e 83, separadas por 7 ou mais, distribuídas nas duas metades com extensão de pelo menos 35. Cada uma e o fechamento na base precisam de apoio de 75% em cada lateral e 85% no centro. |
| Abertura | Duas arestas de piso que convergem para o fundo, entre as linhas 56 e 82, com inclinação absoluta de 0,25 a 1,1, apoio ≥ 80% e separação de pelo menos 40 na linha 82. Juntas de painel simultâneas tornam a porta inconclusiva. |
| Compartimento | Contorno interno de largura ≥ 55 com quatro cantos, duas laterais e duas travessas com apoio ≥ 80%. As oblíquas devem chegar a até 8 células dos cantos inferiores. A soleira requer uma segunda borda oposta a 2–10 células, apoio ≥ 80% e contraste ≥ 10 no centro da base. |
| Piso livre | Apoio ≥ 75% na extensão das duas arestas até a base e ≥ 4% de detalhe em cada terço do fundo. Duas laterais, ou uma lateral com travessa, impedem concluir ausência de veículo. |

A busca tolera até duas células de desvio nas oblíquas e uma nas juntas e lados do contorno. Neste último, pelo menos metade do segmento precisa ter apoio na posição exata. Padrões de pintura, sombras, reflexos, corredores e oclusões podem imitar contornos. Portas lisas, pisos sem linhas e veículos com soleira pouco contrastada podem passar despercebidos.

## Custo local

Medianas de três execuções por exemplo em Windows, com leitura, medição e gravação. O tempo decorrido inclui os subprocessos de vídeo. O tempo de CPU do Python exclui esses subprocessos. A geração dos vídeos ficou fora das duas medições.

| Exemplo | Resolução e volume | Tempo decorrido | CPU do Python | JSONL |
| --- | --- | ---: | ---: | ---: |
| Duas docas, 4,9 s | 640 × 240, 43 quadros | 0,88 s | 0,34 s | 115 060 bytes |
| Reserva, 9 s | 960 × 540, 108 quadros, uma doca | 0,97 s | 0,47 s | 152 962 bytes |

São vídeos curtos. O custo por arquivo inclui a inicialização. O volume do diagnóstico cresce com o número de quadros e de docas.
