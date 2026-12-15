# Calibração e observações locais em CPU

Use `projetar` para conferir o desenho sobre o primeiro quadro e `observar` para registrar possíveis pessoas em instantes escolhidos. A hipótese é que o recorte preserve mais detalhe de uma pessoa pequena ao reduzir a cena para a entrada do detector. Ele também pode cortar o corpo e ocultar contexto. Compare o mesmo trecho com a área útil e com um recorte menor, cada um em um arquivo novo.

São ensaios locais, sem identificação, rastreamento, classificação de postura, estado de porta ou alertas. As observações ficam separadas do vídeo e do [JSON 1.0](contrato-json.md) de `processar`. Guarde vídeos, calibrações particulares, PNGs, pesos e observações fora do repositório.

## Preparar o ambiente

Use o [ambiente do projeto](../README.md#verificar-o-ambiente) com o FFmpeg completo. Além de ler o MP4, as duas etapas usam os filtros `showinfo`, `select`, `crop`, `scale` e `format`, e a saída `rawvideo`. A conferência dos quadros foi testada com o formato de diagnóstico do FFmpeg 8.0.1. Se faltarem dados para conferir a decodificação, a etapa falha sem publicar o arquivo. No Python 3.13.5, estas foram as versões testadas. Instale apenas o que for usar, de preferência em um ambiente virtual.

| Etapa | Pacotes e finalidade | Comando de instalação |
| --- | --- | --- |
| `projetar` | Pillow para desenhar e gravar o PNG | `python -m pip install Pillow==11.3.0` |
| `observar` | NumPy para os tensores e ONNX Runtime para inferência em CPU | `python -m pip install numpy==2.2.1 onnxruntime==1.23.1` |

O peso aceito é o [YOLOX-S do OpenCV Zoo](https://huggingface.co/opencv/object_detection_yolox), revisão `78c368f74ce73ee28fc7a1be418a598c71b58b52`. O repositório do OpenCV informa a [licença Apache 2.0](https://huggingface.co/opencv/object_detection_yolox/blob/main/LICENSE). Para experimentar localmente, salve o [arquivo ONNX dessa revisão](https://huggingface.co/opencv/object_detection_yolox/resolve/78c368f74ce73ee28fc7a1be418a598c71b58b52/object_detection_yolox_2022nov.onnx) fora do projeto. Os comandos não baixam modelos nem instalam pacotes.

- Arquivo `object_detection_yolox_2022nov.onnx` com 35 858 002 bytes.
- SHA-256 `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`.

## Ensaio sintético em PowerShell

Na raiz do projeto, gere um MP4 temporário de três segundos a 10 quadros por segundo. A [calibração de exemplo](exemplos/calibracao.json) simula uma câmera com uma doca. As barras de teste permitem conferir os contornos e a execução do modelo. Não servem para medir a acurácia de detecção de pessoas.

```powershell
$pasta = Join-Path ([IO.Path]::GetTempPath()) ("visao doca " + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $pasta | Out-Null
$entrada = Join-Path $pasta "video sintetico.mp4"
$calibracao = "docs/exemplos/calibracao.json"
$png = Join-Path $pasta "contornos.png"
$zoom = Join-Path $pasta "recorte.png"
$observacoes = Join-Path $pasta "pessoas.jsonl"
ffmpeg -nostdin -v error -f lavfi -i "testsrc2=size=640x360:rate=10:duration=3" -c:v libx264 "$entrada"
python -m visao_doca projetar "$entrada" --camera cam-1 --config "$calibracao" --saida "$png"
python -m visao_doca projetar "$entrada" --camera cam-1 --config "$calibracao" --saida "$zoom" --recorte 0.2 0.15 0.8 0.85
```

Compare os PNGs em `$pasta`. No primeiro, a área útil ocupa 640 × 320 pixels. No segundo, o recorte de 384 × 252 pixels ocupa 640 × 420. A mesa começa exatamente onde o recorte termina, em x = 0,8. A espessura do contorno pode deixar um traço rosa na última coluna, embora a área da mesa fique fora do recorte. A seta permanece visível e nenhuma linha deve avançar sobre o preenchimento cinza.

Para observar, ajuste `$peso` ao arquivo que você salvou. Confira o hash antes da execução.

```powershell
$peso = Join-Path $env:LOCALAPPDATA "VisaoDoca/modelos/object_detection_yolox_2022nov.onnx"
Get-FileHash -LiteralPath $peso -Algorithm SHA256
python -m visao_doca observar "$entrada" --camera cam-1 --config "$calibracao" --modelo "$peso" --saida "$observacoes" --hz 2 --inicio 0.25 --fim 2.75 --recorte 0.2 0.15 0.8 0.85
Get-Content -LiteralPath $observacoes -Encoding UTF8
python -m visao_doca observar "$entrada" --camera cam-1 --config "$calibracao" --modelo "$peso" --saida "$observacoes" --hz 2 --inicio 0.25 --fim 2.75 --recorte 0.2 0.15 0.8 0.85 --reutilizar
```

Espere cinco registros de amostras, nos instantes 0,3, 0,8, 1,3, 1,8 e 2,3 s. O último comando valida o arquivo sem repetir a inferência. Para incluir o ensaio real do ONNX em vídeo sintético de PTS irregular na suíte, execute na mesma sessão

```powershell
$env:VISAO_DOCA_YOLOX = $peso
python -m unittest discover -s tests -v
```

## Como calibrar uma vista

Mantenha `cameras` com as listas de IDs usadas por `processar`. Em `calibracao`, use o ID da câmera como chave e inclua `area_util` e `docas`. Para a câmera escolhida, use os mesmos IDs de doca em ambos os objetos. Não repita chaves. As etapas visuais exigem calibração para a câmera selecionada.

Um ponto `[x, y]` usa frações **do quadro original inteiro**, inclusive as margens do gravador, antes do recorte e sem aplicar rotação dos metadados. Use a matriz de pixels decodificada, com `[0, 0]` no canto superior esquerdo e `[1, 1]` na borda inferior direita. X cresce para a direita e Y para baixo. Divida a coordenada horizontal pela largura e a vertical pela altura. Exclua a interface do gravador ao definir `area_util` como `[esquerda, topo, direita, base]`. Todos os pontos devem estar dentro dessa área.

| Campo por doca | Como marcar | Como conferir no PNG |
| --- | --- | --- |
| `vao` | Quatro cantos de um quadrilátero convexo, em ordem superior esquerdo, superior direito, inferior direito, inferior esquerdo | Centro amarelo, laterais laranja e base vermelha |
| `trabalho` | Polígono do piso onde a equipe trabalha | Ciano |
| `proximidade` | Polígono do piso próximo à doca | Verde |
| `mesa` | Polígono junto à mesa. Omita o campo quando não for visível | Rosa |
| `direcao_carga` | Dois pontos distintos em ordem de origem e destino de referência | Seta branca que indica o sentido calibrado |

Para distinguir os quatro cantos do vão, os dois superiores precisam ficar acima dos dois inferiores, e os dois da esquerda à esquerda dos dois da direita. Vistas tão inclinadas que essa ordem se perde precisam de outra calibração. Nos polígonos, percorra o contorno sem repetir o primeiro ponto no fim. Use pelo menos três vértices distintos, sem cruzamentos nem três vértices consecutivos alinhados. As zonas podem se sobrepor. A seta serve como referência geométrica e não comprova transferência.

A projeção interpola 20% em cada ponta das bordas superior e inferior do vão e liga os pontos correspondentes. Sobram 60% no centro. A faixa da base ocupa os últimos 15% de cada lateral e atravessa as três partes. Essas proporções de teste acompanham a perspectiva desenhada e não representam medidas físicas.

Por padrão usa-se a área útil inteira. `--recorte X0 Y0 X1 Y1` escolhe um retângulo dentro dela, no mesmo referencial original. As bordas são arredondadas ao pixel mais próximo. O lado maior passa a 640 pixels e o outro é truncado proporcionalmente, com pelo menos um pixel. A imagem fica no canto superior esquerdo, com valor 114 nos três canais do restante do quadrado. As duas etapas usam o mesmo redimensionamento bilinear. A transformação inversa usa a largura e a altura efetivas separadamente e soma o deslocamento do recorte.

## Como escolher e conferir os instantes

O primeiro PTS visível é o zero. `--inicio` inclui o instante e `--fim` o exclui, em segundos do arquivo. Por padrão usa-se o vídeo inteiro a `--hz 2`. Para cada alvo `início + k / Hz`, vale o primeiro quadro no alvo ou depois dele, dentro do intervalo. Se uma lacuna levar vários alvos ao mesmo PTS, observe esse quadro uma única vez. Um intervalo sem quadros gera erro.

A CLI lê os valores como números de ponto flutuante do Python. A seleção usa frações da representação decimal desses números. No vídeo de 10 quadros/s do exemplo, `--inicio 0.3 --hz 1` seleciona 0,3, 1,3 e 2,3 s. Já `--inicio 0.30000000000000004 --hz 1` seleciona 0,4, 1,4 e 2,4 s. Se a precisão do filtro não for suficiente, o FFmpeg envia os quadros entre a primeira e a última amostra e o Python seleciona os PTS exatos. O custo de conversão e transferência de imagens pode aumentar. Só as amostras selecionadas passam pelo detector.

O FFmpeg preserva os PTS da origem durante a decodificação. Na mesma passagem, o programa confere com `showinfo` a base de tempo e a sequência de PTS contra a lista do FFprobe, tanto antes da seleção como na saída RGB. O zero usado para o arquivo inteiro vem do primeiro PTS visível da faixa.

A calibração exige dimensões e formato de pixels constantes **desde o primeiro quadro até a última amostra**, inclusive antes de `--inicio` e nos intervalos entre amostras. Uma troca nessa parte impede publicar o JSONL. O comando `projetar` confere apenas o primeiro quadro. Nenhum dos dois comandos verifica a estabilidade da imagem depois do último quadro solicitado. Mesmo com dimensões constantes, uma mudança de enquadramento exige conferir a calibração novamente.

## Como interpretar as observações

- **Inferência.** O YOLOX-S recebe RGB entre 0 e 255 em `float32 [1,3,640,640]` no `CPUExecutionProvider`, com uma thread por operação. A saída `[1,8400,85]` contém predições nas grades de passos 8, 16 e 32. A posição do centro combina célula e deslocamento, e as dimensões usam a exponencial das duas saídas de tamanho, em unidades do passo.
- **Filtragem.** Exige-se pessoa (classe 0) como classe de maior escore. O produto `objeto × classe_pessoa` deve atingir `--confianca` (padrão 0,3). É um escore do detector, sem calibração como probabilidade. As caixas são limitadas à imagem útil do recorte e caixas sem área são descartadas. Por ordem decrescente do produto, cada caixa mantida suprime as que têm interseção dividida pela união (IoU) acima de `--iou` (padrão 0,45). Pessoas muito próximas podem se confundir.
- **Posição e altura.** `caixa` contém as quatro bordas na ordem do recorte, em frações do quadro **original**. `posicao` é o ponto médio inferior, uma aproximação dos pés. `altura` é a fração da altura original coberta pela caixa. Multiplique pela altura do quadro para obter pixels. `zonas` lista por doca todos os polígonos de piso que incluem essa posição, inclusive a borda. Uma caixa que toca o limite da imagem analisada recebe `cortada: true`. A posição e a altura podem representar só a parte visível.
- **Limites.** Uma pessoa pequena, sentada, encoberta ou pouco iluminada pode passar despercebida. Uma caixa mais baixa não prova mudança de postura. Uma lista vazia indica apenas que o detector não aceitou caixas naquele instante. Não extrapole presença nem ausência entre amostras.

## Arquivo local e reuso

**Se o JSONL indicar `transformacao.versao` igual a 1, gere um novo arquivo.** Essa versão podia associar imagens aos instantes errados após mudanças no vídeo. A versão 2 recusa o reuso de todos os arquivos anteriores, mesmo com hash válido. Escolha outro destino e execute `observar` sem `--reutilizar`. O contrato JSON 1.0 de `processar` permanece igual.

O JSONL em UTF-8 tem uma linha por objeto. A primeira traz `metadados` com câmera e calibração, hash do MP4, dimensões, base de tempo, origem e duração em passos, amostragem, transformação, detector, parâmetros e versões. Cada linha seguinte de amostra contém `pts` relativo, `tempo_s` e `pessoas`, inclusive `[]`. Divida `pts` por `video.escala_pts` para obter segundos desde o primeiro quadro. A última linha traz a contagem de amostras e o SHA-256 das linhas anteriores.

Use um arquivo novo em um diretório existente para cada medição. `--reutilizar` exige o arquivo existente em `--saida` e compara os metadados, cada PTS e tempo, a contagem e o hash. Qualquer divergência exige outra saída. A troca da entrada, calibração selecionada, recorte, peso, versões, limiares do detector ou amostragem invalida o reuso. Regras futuras podem ler as caixas e os tempos já conferidos. Mudar o tempo de alerta não exige nova inferência. Para testar outro limiar de detecção é preciso observar novamente, pois o arquivo guarda apenas as caixas aceitas.
