# Visão Doca

Esta versão verifica se a máquina consegue executar FFmpeg e FFprobe. A análise de atividade nas docas será implementada em outra etapa.

Consulte as [regras de revisão](docs/regras.md) e o [contrato JSON com exemplos sintéticos](docs/contrato-json.md) da futura análise local.

## Verificar o ambiente

O ambiente de referência usa Python 3.13 e uma distribuição do FFmpeg que inclui `ffmpeg` e `ffprobe`. Adicione a pasta dos dois executáveis ao `PATH`. A CLI e os testes usam a biblioteca padrão do Python e rodam em CPU.

Na raiz do repositório, execute

```console
python -m visao_doca --help
python -m visao_doca verificar
```

O diagnóstico consulta os dois programas e dá até cinco segundos para cada um informar sua versão. O código de saída é `0` quando ambos respondem com a versão. Se algum falhar, o comando mostra qual precisa de atenção, sugere uma ação e retorna `1`.

## Testes

```console
python -m unittest discover -s tests -v
```

Os testes de unidade simulam as falhas dos executáveis. A integração gera um vídeo sintético de um segundo em uma pasta temporária, confere as dimensões, a duração, a taxa e a contagem de quadros com FFprobe e remove o arquivo. Se faltar um executável, o `unittest` marca a integração como pulada (`skipped`).

## Privacidade

Mantenha mídia real, recortes, anotações individuais, documentos internos, links privados e segredos fora do repositório. Use dados sintéticos nos testes e exemplos. O `.gitignore` cobre arquivos locais como `.env` e pastas como `privado/`, `pesos/` e `saidas/`.
