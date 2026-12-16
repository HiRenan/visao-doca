# Visão Doca

O Visão Doca verifica o ambiente e processa um MP4 local por vez em CPU. O comando `processar` gera uma cópia com relógio e um JSON 1.0 para conferir os tempos de cada doca. As listas vazias de presenças e ocorrências não permitem concluir que nada aconteceu.

Para experimentar a detecção de pessoas, use [calibração e observações locais](docs/observacoes.md). Os comandos opcionais `projetar` e `observar` gravam arquivos separados. O vídeo com relógio e o JSON 1.0 continuam sem análise visual.

O [ensaio de estados das docas em CPU](docs/estados.md) usa controles sintéticos para testar a leitura da porta e do veículo. O módulo experimental `visao_doca.estados` grava as medidas e os intervalos em outro arquivo local. A avaliação nas câmeras continua pendente.

O [ensaio de presença por zona](docs/presencas.md) lê o JSONL local de `observar` sem repetir a inferência. O módulo experimental `visao_doca.presencas` estima visitas por rastro temporário, deslocamento em pixels e tempo ocupado por zona, inclusive na mesa. Ainda depende de conferência nas câmeras.

O [ensaio de fluxo pelo vão](docs/fluxo.md) e as [regras de espera e permanência](docs/regras.md) permitem conferir as decisões em memória com dados sintéticos. Consulte o [contrato JSON com exemplos](docs/contrato-json.md) da futura análise local.

## Verificar o ambiente

O ambiente de referência usa Python 3.13 e FFmpeg e FFprobe 8.0.1. Adicione a pasta dos dois executáveis ao `PATH`. Para processar, use uma distribuição com decodificadores H.264 e HEVC, `libx264`, filtro `drawtext` com uma fonte disponível e filtro de fluxo de bits `setts`. As ajudas, `verificar` e `processar` usam apenas a biblioteca padrão do Python.

Na raiz do repositório, execute

```console
python -m visao_doca --help
python -m visao_doca verificar
python -m visao_doca processar --help
python -m visao_doca projetar --help
python -m visao_doca observar --help
```

O diagnóstico consulta os dois programas e dá até cinco segundos para cada um informar sua versão. O código de saída é `0` quando ambos respondem com a versão. Se algum falhar, o comando mostra qual precisa de atenção, sugere uma ação e retorna `1`.

## Processar um vídeo

```console
python -m visao_doca processar ENTRADA --camera ID --config ARQUIVO --saida PASTA
```

Use caminhos locais. A entrada deve ser um MP4 H.264 ou HEVC, com ou sem áudio. Escolha uma pasta de saída que ainda não exista, dentro de um diretório existente. O comando mantém o original e recusa destinos já ocupados, inclusive pastas vazias.

No arquivo de configuração JSON em UTF-8, associe a cada câmera uma lista de uma ou mais docas. Use identificadores de texto não vazios e sem repetição. A leitura recusa chaves repetidas em qualquer objeto, inclusive uma câmera declarada duas vezes. O comando usa só a câmera indicada em `--camera`.

```json
{"cameras": {"cam-1": ["d1", "d2"], "cam-2": ["d3"]}}
```

### Exemplo sintético em PowerShell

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

### O que conferir no resultado

- **`video.mp4`** contém a primeira faixa de vídeo que não seja capa, recodificada em H.264 com relógio e aviso de ausência de análise. A cópia de conferência é silenciosa. O áudio pode terminar em outro instante e fica apenas no original. A cópia também dispensa capítulos, legendas e os metadados descritivos da entrada.
- **`resultado.json`** segue o [contrato 1.0](docs/contrato-json.md). O estado e o fluxo de cada doca ficam inconclusivos por toda a duração. O sinal explica que não houve análise. Os parâmetros iniciais de 30 s, 20 s e pausa nula ficam registrados para a etapa de análise.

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
