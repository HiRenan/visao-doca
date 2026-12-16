# Visão Doca

O Visão Doca processa um MP4 local por vez em CPU. Com calibração e `--modelo`, o comando `processar` gera [vídeo anotado e JSON 1.0 sincronizados](#processar-com-análise-visual). Sem essa opção, gera uma cópia com relógio e indica a ausência de análise visual. Uma lista vazia de ocorrências não permite concluir que nada aconteceu.

Para conferir a [calibração e a detecção de pessoas](docs/observacoes.md), os comandos opcionais `projetar` e `observar` gravam arquivos separados.

O [ensaio de estados das docas em CPU](docs/estados.md) usa controles sintéticos para testar a leitura da porta e do veículo. O módulo experimental `visao_doca.estados` grava as medidas e os intervalos em outro arquivo local. A avaliação nas câmeras continua pendente.

O [ensaio de presença por zona](docs/presencas.md) lê o JSONL local de `observar` sem repetir a inferência. O módulo experimental `visao_doca.presencas` estima visitas por rastro temporário, deslocamento em pixels e tempo ocupado por zona, inclusive na mesa. Ainda depende de conferência nas câmeras.

O [ensaio de fluxo pelo vão](docs/fluxo.md) e as [regras de espera e permanência](docs/regras.md) permitem conferir as decisões em memória com dados sintéticos. Consulte o [contrato JSON com exemplos](docs/contrato-json.md).

## Verificar o ambiente

O ambiente de referência usa Python 3.13 e FFmpeg e FFprobe 8.0.1. Adicione a pasta dos dois executáveis ao `PATH`. Para processar, use uma distribuição com decodificadores H.264 e HEVC, `libx264`, filtro `drawtext` com uma fonte disponível e filtro de fluxo de bits `setts`. As ajudas, `verificar` e `processar` sem modelo usam apenas a biblioteca padrão do Python.

Na raiz do repositório, execute

```console
python -m visao_doca --help
python -m visao_doca verificar
python -m visao_doca processar --help
python -m visao_doca projetar --help
python -m visao_doca observar --help
```

O diagnóstico consulta os dois programas e dá até cinco segundos para cada um informar sua versão. O código de saída é `0` quando ambos respondem com a versão. Se algum falhar, o comando mostra qual precisa de atenção, sugere uma ação e retorna `1`.

## Processar com análise visual

```console
python -B -m visao_doca processar ENTRADA --camera ID --config CALIBRACAO.json --modelo PESO.onnx --saida PASTA
```

Use a [calibração da câmera e o YOLOX-S local](docs/observacoes.md), NumPy, ONNX Runtime para CPU e Pillow. O FFmpeg precisa também dos filtros da observação, de `overlay` e da opção de entrada `-display_rotation`. O programa verifica tamanho e SHA-256 do peso e não faz downloads. Escolha uma pasta nova em um diretório existente. Se a análise falhar, o comando retorna erro e descarta os arquivos parciais.

O resultado contém somente `video.mp4` e `resultado.json`. Confira o título do MP4 contra `video_id`. A cópia silenciosa preserva a cena no referencial da calibração, sem aplicar a rotação dos metadados. As marcas no alto de cada vão correspondem aos números do painel lateral. O painel mostra o instante, a doca, o estado, o fluxo, as visitas e os sinais. Localize um aviso pelo ID e pela confirmação. O marcador de fim localiza uma confirmação sem quadro disponível no restante do episódio. O resumo sob a cena cobre o vídeo inteiro, inclusive em gravações sem aviso.

Nos quadros amostrados, procure o ID temporário do rastro junto ao círculo. Confira o mesmo ID ao lado da visita no painel. Se faltar espaço junto ao ponto, siga o traço até a borda do círculo. A permanência destaca o rastro da visita indicada. A espera destaca só o vão.

Quando dois pontos coincidem na imagem, os círculos não permitem distinguir as pessoas. Se não for possível posicionar o ID junto ao círculo nem ligá-lo por um traço livre, ele fica apenas no painel. Entre amostras, o painel pode indicar uma visita em andamento sem mostrar uma posição na cena.

Confira o início e o fim ao lado do ID de cada visita, mesmo sem aviso. Uma borda do arquivo limita o que se pode afirmar fora da gravação. Uma lacuna da visita indica que se perdeu a evidência da transição daquele rastro. A perda de amostras de todas as pessoas aparece nos sinais da doca. O movimento pode ser incerto mesmo durante uma visita contínua.

A porta e o fluxo usam todos os quadros. Para pessoas, o detector recebe a área útil a 2 Hz, com escore mínimo de 0,3 e IoU de 0,45. Cada transição pode atrasar até o próximo PTS amostrado e uma visita breve pode se perder. Um passo maior que 0,75 s interrompe o vínculo e deixa uma lacuna nos sinais. O aviso de espera exige 30 s contínuos e o de permanência, 20 s. A confiança é heurística.

Para [revisar uma interação](docs/regras.md#interações), procure no painel a indicação de lateral ou base, inclusive com a porta fechada. Após uma aproximação, o programa procura uma extensão e um recuo nos pixels do vão em todos os quadros. A revisão acompanha o gesto desde o primeiro sinal localizado, sem tempo mínimo. Pode haver uma revisão inteira entre duas posições do rastro. Se faltar aproximação ou retorno visível, o gesto pode se perder.

### Reproduzir a espera sintética em PowerShell

Na raiz, com o modelo local conferido, execute

```powershell
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("analise doca " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
$peso = Join-Path $env:LOCALAPPDATA "VisaoDoca/modelos/object_detection_yolox_2022nov.onnx"
python -B -c "import sys; from pathlib import Path; sys.path.insert(0, 'tests'); from cenas_fluxo import espera; from test_video_anotado import sintetizar; p = Path(sys.argv[1]); sintetizar(p/'entrada.mp4', p/'vista.json', espera)" "$pasta"
python -B -m visao_doca processar "$pasta/entrada.mp4" --camera ensaio --config "$pasta/vista.json" --modelo "$peso" --saida "$pasta/par"
python -B -c "import sys,json; from visao_doca.resultado import picos; d=json.load(open(sys.argv[1], encoding='utf-8')); print(d['ocorrencias'], picos(d))" "$pasta/par/resultado.json"
ffprobe -v error -show_entries "format_tags=title:stream=duration,nb_frames" "$pasta/par/video.mp4"
```

Na doca A, confira 155 quadros em 31 s. A espera começa em 0 s. Em 29,8 s há somente a observação. Em 30 s aparece o aviso `o1`, ainda visível no último quadro de 30,8 s. O JSON registra o fim em 31 s, no limite do arquivo. O ensaio verifica a sincronização em uma cena artificial. A avaliação da acurácia em câmeras depende de referência humana independente.

Para repetir os testes de sincronização, defina `$env:VISAO_DOCA_YOLOX = $peso` e rode `python -B -m unittest discover -s tests -p "test_video_anotado.py" -v`. Os testes de apresentação fornecem intervalos ou caixas controladas. Os de `TestAnaliseCPU` executam a CLI sobre os desenhos em MP4. A análise faz uma inferência por amostra para todas as docas. O fluxo exige uma nova leitura do vídeo por doca. Durante o processamento, mantenha a entrada intacta e reserve espaço para a cópia e o JSONL temporário de pessoas.

## Processar sem análise visual

```console
python -m visao_doca processar ENTRADA --camera ID --config ARQUIVO --saida PASTA
```

Use caminhos locais. A entrada deve ser um MP4 H.264 ou HEVC, com ou sem áudio. Escolha uma pasta de saída que ainda não exista, dentro de um diretório existente. O comando mantém o original e recusa destinos já ocupados, inclusive pastas vazias.

No arquivo de configuração JSON em UTF-8, associe a cada câmera uma lista de uma ou mais docas. Use identificadores de texto não vazios e sem repetição. A leitura recusa chaves repetidas em qualquer objeto, inclusive uma câmera declarada duas vezes. O comando usa só a câmera indicada em `--camera`.

```json
{"cameras": {"cam-1": ["d1", "d2"], "cam-2": ["d3"]}}
```

### Exemplo sintético sem modelo em PowerShell

Na raiz do repositório, execute o bloco abaixo. Ele cria uma pasta temporária fora do projeto, com espaços no nome, e gera três segundos de vídeo. Cada execução usa uma pasta diferente.

```powershell
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("visao doca " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
$entrada = Join-Path $pasta "video sintetico.mp4"
$config = Join-Path $pasta "minhas cameras.json"
$saida = Join-Path $pasta "novo resultado"
'{"cameras":{"cam-1":["d1","d2"]}}' | Set-Content -LiteralPath $config -Encoding UTF8
ffmpeg -nostdin -v error -f lavfi -i "testsrc2=size=640x360:rate=10:duration=3" -c:v libx264 "$entrada"
python -m visao_doca processar "$entrada" --camera cam-1 --config "$config" --saida "$saida"
Get-Content -LiteralPath (Join-Path $saida "resultado.json") -Encoding UTF8
ffprobe -v error -show_entries "format_tags=title:stream=duration,nb_frames" (Join-Path $saida "video.mp4")
```

Confira se o título do MP4 é igual a `video_id` no JSON. O exemplo tem 30 quadros. O relógio vai de `00:00:00.000` até `00:00:02.900` e o último quadro permanece por 0,1 s. A duração no JSON é 3 s.

### O que conferir no resultado sem modelo

- **`video.mp4`** contém a primeira faixa de vídeo que não seja capa, recodificada em H.264 com relógio e aviso de ausência de análise. A cópia de conferência é silenciosa. O áudio pode terminar em outro instante e fica apenas no original. A cópia também dispensa capítulos, legendas e os metadados descritivos da entrada.
- **`resultado.json`** segue o [contrato 1.0](docs/contrato-json.md). O estado e o fluxo de cada doca ficam inconclusivos por toda a duração. O sinal explica que não houve análise. Os parâmetros iniciais de 30 s, 20 s e pausa nula ficam registrados para a etapa de análise.

## Tempos e publicação nos dois modos

O relógio usa o tempo de apresentação (PTS) de cada quadro menos o primeiro PTS. O vídeo preserva os intervalos irregulares. A duração inclui a exibição do último quadro. Com quadros reordenados, vale o fim da faixa de vídeo quando ele cobre o último PTS. Se faltar esse fim, usa-se a duração disponível do último quadro. Sem reordenação, a duração do último quadro e o fim informado pela faixa devem concordar dentro de um passo da base de tempo.

Antes de publicar a pasta, o comando compara a sequência completa de PTS na mesma base de tempo, exige início em zero e aceita diferença de até um passo no fim por arredondamento. Por exemplo, para a base `1/30000`, a tolerância é de 1/30000 s. O arredondamento do relógio para milissegundos serve apenas para exibição.

O código de saída é `0` após a gravação do par, `1` para falha de configuração, leitura, processamento ou escrita e `2` para uso inválido da CLI. Em caso de falha, confira a mensagem no terminal. Reserve espaço para a cópia completa no disco de destino.

## Testes

```console
python -m unittest discover -s tests -v
```

Os testes geram vídeos sintéticos em pastas temporárias. Conferem os tempos, o último quadro, os dados do JSON e a proteção dos arquivos em caso de falha. Se faltar FFmpeg ou FFprobe, o `unittest` marca as integrações como puladas (`skipped`). A geração do exemplo HEVC dos testes requer `libx265`.

Os testes das etapas visuais também indicam quando faltam os pacotes opcionais. Para incluir a execução real em CPU, defina `VISAO_DOCA_YOLOX` com o caminho do [modelo local conferido](docs/observacoes.md) antes de rodar a suíte.

## Privacidade

Mantenha mídia real, recortes, anotações individuais, documentos internos, links privados e segredos fora do repositório. Use dados sintéticos nos testes e exemplos. O `.gitignore` cobre arquivos locais como `.env` e pastas como `privado/`, `pesos/` e `saidas/`.
