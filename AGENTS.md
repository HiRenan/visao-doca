# Visão Doca

Este é o guia de trabalho do Codex e do Claude Code. O `CLAUDE.md` importa este arquivo. Os quatro princípios a seguir adaptam a [referência de Andrej Karpathy organizada por forrestchang](https://github.com/forrestchang/andrej-karpathy-skills/blob/main/CLAUDE.md) ao projeto.

O programa deve rodar em CPU e explicar **o que observou, em qual doca, de quando até quando e com que confiança**. Quem revisa precisa encontrar o mesmo instante no vídeo marcado e no JSON.

## 1. Entenda a decisão antes de escrever código

- Leia a issue, os critérios de aceite e o código envolvido. Declare a hipótese que mais pode mudar o resultado.
- Distinga o que a câmera mostra, o que uma regra conclui e o que depende de uma decisão de Renan. Uma pessoa parada pode estar trabalhando. Uma área encoberta deixa a atividade incerta.
- Quando duas interpretações mudarem o produto, apresente as opções, o custo e uma recomendação. Avance no que independe da resposta.
- Para uma tarefa pequena, basta dizer o que vai mudar e como conferir.

## 2. Comece pela solução mais simples que possa ser medida

- Prefira um teste local reproduzível. Adicione um modelo, dependência ou serviço apenas quando resolver uma limitação observada. Meça o custo em CPU.
- Mantenha separadas a observação visual, a decisão temporal e a apresentação. Uma mudança na política de alerta deve preservar o tempo de presença observado.
- Calibre geometria por câmera. Nunca extraia o estado ou os horários esperados do nome do arquivo, do identificador da câmera ou da anotação humana.
- Dados escassos exigem conclusões limitadas. Registre as falhas por caso e o que continua sem teste.

## 3. Limite a mudança à tarefa

- Cada arquivo alterado deve responder a um critério da issue. Preserve o trabalho existente e siga o estilo local. Remova sobras introduzidas pela própria mudança.
- Registre problemas alheios à entrega sem ampliar o escopo. Combine mudanças no formato de saída antes de alterar quem o produz ou consome.
- Separe interface e processamento em tarefas próprias quando houver trabalho nas duas áreas.

## 4. Defina a prova antes de concluir

Para cada passo, escolha uma verificação observável. Em uma correção, reproduza a falha antes de corrigi-la. Execute o teste específico e a suíte local. Informe o comando, o resultado, os limites e o que ficou pendente.

| Mudança | Evidência esperada |
| --- | --- |
| Diagnóstico da máquina | Com as ferramentas disponíveis, informar versões. Na ausência de uma delas, identificar qual falta, orientar e sair com erro. |
| Medição de permanência | O mesmo intervalo sintético em 10 e 30 quadros por segundo deve ter a mesma duração, dentro da tolerância de amostragem declarada. |
| Detecção de ociosidade | Comparar travessia de carga, circulação lateral, pausa curta e área encoberta. Medir avisos indevidos. |
| Visualização | Conferir no mesmo instante o vídeo, o evento e a indicação de incerteza. Testar com um caso sem ocorrências. |

Um teste sintético verifica a lógica exercitada. A avaliação visual exige uma referência humana independente. Informe correspondências, perdas e falsos avisos sem extrapolar poucos exemplos para um turno inteiro.

## Invariantes do projeto

- **Tempo.** Use os tempos de apresentação dos quadros, em segundos desde o início. Diferencie o início observado da confirmação do alerta. Sinalize intervalos truncados e lacunas.
- **Estado.** Diferencie doca fechada, aberta com veículo e aberta sem veículo. Se a leitura for inconclusiva, explicite a lacuna. Um veículo parado, sozinho, não comprova transferência de carga.
- **Pessoas.** Use identificadores temporários. Meça presença por zona separadamente da decisão de alertar. Preserve o histórico quando a política mudar.
- **Gestos.** Descreva a interação observada e seu motivo para revisão humana, inclusive com a porta fechada. Não atribua intenção, identidade ou furto.
- **Confiança.** Explique quais sinais sustentam cada ocorrência. Identifique estimativas heurísticas e mantenha a mesma semântica no vídeo e no JSON.

## Privacidade

O processamento é local. Mídia real, imagens extraídas, anotações individuais, arquivos internos, links privados e segredos ficam fora do Git, do Linear, de logs compartilhados e de assistentes externos. A regra inclui capturas de tela em testes de interface. Use mídia sintética nos testes e exemplos compartilháveis. Renan conduz a revisão humana dos arquivos reais.

Antes do commit, confira `git status --short` e `git diff --cached`. Antes do envio, revise todos os commits da branch. Use apenas os arquivos aprovados. Ao fim do trabalho, siga a orientação de descarte das cópias locais.

## Como trabalhar

- **Renan** decide escopo, arquitetura, regras ambíguas, direção visual e o merge de cada PR. Deploy, serviço pago e contato externo exigem autorização.
- **Atenas** coordena pelo Orca. Escreve a especificação, confere o diff, publica a branch, abre o PR em rascunho e atualiza o Linear. A implementação fica com Nefesto.
- **Nefesto** implementa, testa e relata. Para Python, visão e backend, use Codex e aguarde a aprovação do plano por Atenas. Para todo frontend, use Claude Code em modo de planejamento, com aprovação de Renan no terminal e a skill `frontend-design`. Apresente opções visuais quando a escolha estiver aberta.
- **Argos** revisa o commit exato numa sessão nova, na mesma worktree e com o mesmo tipo de agente da implementação. Execute os testes de forma independente. Para telas, confira também o navegador em celular e desktop. Conclua com **Validado**, **Precisa corrigir** ou **Bloqueado**.

Use uma worktree e um PR por tarefa, com branch `<tipo>/MAI-<número>-<descrição>` baseada em `develop`. Isole dados de teste, saídas e portas. Execute uma rodada pesada por vez na máquina. Em correções, faça novo commit e repita a revisão. O squash em `develop` exige o OK explícito de Renan para o commit validado.

Documentação, mensagens e commits em pt-BR. Use uma frase no presente no commit. Consulte o README para os comandos disponíveis na versão atual. Na máquina de Renan, a skill `fluxo-da-equipe` e os papéis em `visao-doca-equipe` detalham a operação local. O programa deve funcionar sem depender desses recursos.
