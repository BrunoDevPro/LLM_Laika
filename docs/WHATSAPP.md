# Sugestões de mensagem no WhatsApp (teste fechado)

Ideia: um modelo pequeno (o de 50M) treinado com conversas exportadas do WhatsApp, com autorização de quem participa,
que sugere a continuação da mensagem que o usuário está digitando, a partir do contato ou grupo e das mensagens
anteriores. Combinado em 03/12/2026. Feito até agora: **passos 1, 2 e 3** (conversor, avaliação offline, a célula 8 do Colab e a aba WhatsApp do app).

## Passo 1 — conversor e avaliação offline (feito)

- `tools/whatsapp.py`: lê as exportações (.txt ou .zip; Android ou iPhone; português ou inglês) e grava os exemplos.
  - Cada mensagem de texto vira um exemplo. O prompt tem a conversa, as mensagens anteriores (até 15, das últimas 12 h,
    cortadas para caber na janela do modelo) e "Próxima mensagem: <pessoa>"; a resposta é a mensagem dela.
  - **Todas as pessoas viram alvo:** o modelo aprende como a conversa funciona e o jeito de cada uma. No app, a próxima é
    sempre a do usuário, e a geração para no fim da mensagem: o modelo não "responde pelos outros". `--so` restringe os
    alvos a algumas pessoas, se isso atrapalhar.
  - Formato do prompt: `data_utils.whatsapp_prompt` (um app precisa montar exatamente o mesmo texto).
  - O fim de cada conversa (10%) fica para teste, separado por tempo, não sorteado.
- **Conversas anonimizadas, sem data** (04/12): as exportações passam antes por outra sessão, que troca os nomes, tira
  data e hora, põe cada resposta logo depois da mensagem que ela responde e tira as mídias (e as mensagens sobre elas
  sem contexto seguro). O arquivo fica com `Nome: mensagem` por linha e uma linha em branco quando o papo muda. O
  conversor reconhece esse formato sozinho (`analisar_sem_data`, quando quase nenhuma linha tem data) e dá a cada
  mensagem um horário inventado (1 minuto depois da anterior; 1 dia depois de uma linha em branco), para o `--horas`
  continuar separando os papos. Remetente = nome com maiúscula que começa pelo menos duas linhas, fora "Obs:" e afins
  (`NAO_PESSOA`); confira as pessoas no `relatorio.txt`.
- `tools/avaliar_whatsapp.py`: no teste, mede se a próxima palavra, as próximas 3 e o resto da mensagem batem com o que a
  pessoa escreveu, com 0, 1 e 3 palavras já digitadas. `--eu "Nome"` mede também só as mensagens do usuário (o que o app
  vai sugerir). `--base` avalia o pré-treino, para comparar.
- `tools/teste_whatsapp.py`: testes do conversor com conversas inventadas.

```bash
python tools/whatsapp.py <pasta com as exportações> --saida data/whatsapp --checkpoints checkpoints
python finetune.py --qa data/whatsapp/treino --no-rag --history-share 0 --sft-max 0 --conhecimento 0 \
    --wiki-leitura 0 --wiki-mb 0 --wiki-qa 0 --synthetic 2000
python tools/avaliar_whatsapp.py --checkpoints checkpoints --teste data/whatsapp/teste --eu "Seu nome"
```

Conferido em CPU (03/12) com exportações inventadas nos três formatos e um modelo `tiny`: o conversor separa, limpa e
mascara; o fine-tuning roda com o `finetune.py` de sempre; a avaliação mede certo (um "oráculo" que devolve a mensagem
certa dá 100% em tudo). Os números do `tiny` não dizem nada sobre o 50M.

**Decodificação:** no primeiro token de uma sugestão, nem o `<|end|>` nem o espaço sozinho (`Ġ`). Depois do
`<|assistant|>`, o espaço solto é o token mais provável (no treino ele vem antes do `<|end|>`), e a escolha gulosa
terminava em seguida, com a sugestão vazia. O app precisa da mesma regra.

## Privacidade

- Telefones, e-mails, CPFs e links viram `<telefone>`, `<email>`, `<cpf>` e `<link>`; mensagens apagadas e avisos do
  sistema saem; mídias viram `<mídia>` no contexto e nunca são alvo. Os nomes ficam (o modelo precisa saber quem fala).
- `data/whatsapp/` está no `.gitignore`: as conversas não vão para o Git (o repositório é público).
- **Na tela, só números.** No Colab pelo app, o que uma célula imprime vai para o registro do GitHub Actions, que é
  público. Os nomes ficam em `relatorio.txt` (conversor) e os exemplos em `checkpoints/avaliacao/whatsapp_*.json`
  (avaliação), no Drive.
- **Nunca publique o modelo treinado** (Versões e backups → Publicar, ou Modelos prontos → Publicar no GitHub): ele pode
  repetir trechos das conversas.

## Passo 2 — fine-tuning do 50M no Colab (feito em 04/12, falta rodar)

Célula **8) WHATSAPP** do `colab.ipynb` (aparece sozinha na tela Treinar do app). Na célula 1, um PROJETO só dela
(ex.: `laika whatsapp`) com `PARTIR_DE` = `Laika Breeze` (o 50M só existe como release do app no GitHub: a célula 1
baixa o zip e converte o pré-treino de volta com `tools/recuperar_do_app.py`). A célula 8:
- lê as conversas anonimizadas de `Meu Drive/LLM_Laika/whatsapp/` e roda o conversor (`data/whatsapp`, na máquina);
- faz o fine-tuning com `--qa data/whatsapp/treino --no-rag --history-share 0 --sft-max 0 --conhecimento 0
  --wiki-leitura 0 --wiki-mb 0 --wiki-qa 0 --synthetic 2000 --sem-amostras` (`EPOCAS`, padrão 2);
- avalia o pré-treino (`COMPARAR_COM_PRE_TREINO`) e o fine-tuning com `--eu` = `EU` (o nome do usuário nas
  conversas anonimizadas).
Para nada das conversas ir ao registro público: `finetune.py --sem-amostras` não mostra as respostas de teste. E a
célula grava `checkpoints/NAO_PUBLICAR` na pasta do projeto: a célula 6 se recusa a exportar esse projeto (o zip
viraria um artefato público no GitHub). Conferido em CPU com um `tiny` e uma conversa inventada (04/12).
Primeira conversa real: 26.705 mensagens de 8 pessoas → 23.993 exemplos de treino e 2.668 de teste.

## Passo 3 — app: aba WhatsApp (feito em 07/12, app 0.20.0-alpha, Laika 2)

Primeiro resultado (06/12, 50M Breeze, 2 épocas na T4): val conversa 3,26 → 3,18; próxima palavra certa de primeira em
~14% com 1 ou 3 palavras digitadas (2% sem nenhuma), 3 palavras seguidas < 1%.

Escolhas do usuário (07/12): uma **aba própria** com a conversa **digitada no app** (não a acessibilidade por cima do
WhatsApp, que fica para depois), os **nomes como forem digitados** (sem associar nome real ↔ nome do treino) e o modelo
indo para o celular **pelo app, como os outros** (artefato do GitHub Actions; o repositório é público, então o artefato
pode ser baixado por quem tiver conta no GitHub durante os 14 dias dele: decisão do usuário).

- Célula 8: `TREINAR` (desmarcado = só exporta o modelo que já está no projeto) e, no fim, `tools/exportar_whatsapp.py`
  grava `/content/laika_pacote.zip` (o orquestrador baixa o zip quando a célula 6 **ou a 8** rodam) e uma cópia em
  `Drive/LLM_Laika/laika_whatsapp_<projeto>.zip`. O zip: `laika_whatsapp.json` **primeiro** (nome, data, `eu`, conversas
  com o nome, se é grupo e as pessoas, de `data/whatsapp/conversas.json`, que o conversor agora grava; janela; val loss),
  `modelo.bin` (formato do app) e `tokenizer.txt`. A célula 6 continua recusando o projeto (`NAO_PUBLICAR`) e o
  `publicar.yml` recusa um zip com `laika_whatsapp.json`.
- App: `Pacote.tipo` reconhece o zip pela primeira entrada (`Pacote.WHATSAPP`); o `Motor.importarFontes` instala em
  `files/whatsapp/modelo` (`Whatsapp.instalar`: confere e só então troca o anterior), fora das versões e dos backups (não
  aparece no seletor nem em Publicar). Menu ⋮ → **WhatsApp** (`WhatsappActivity`): a conversa (nome e grupo editáveis,
  começando pela primeira do treino), quem está escrevendo (você = `eu` do zip, as pessoas do treino ou outro nome), as
  bolhas (as suas à direita; segurar copia ou apaga), três palavras sugeridas (tocar acrescenta) e a mensagem inteira
  (tocar põe no campo). Fica em `files/whatsapp/conversa.json`. Também importa o zip por arquivo.
- Núcleo: `core/Whatsapp` monta o prompt igual ao `data_utils.whatsapp_prompt` (até 15 mensagens que caibam na janela
  com 26 tokens livres), e sugere como o `avaliar_whatsapp.completar` (guloso; o primeiro token não pode ser o fim nem o
  espaço solto; sem repetir trechos de 6 tokens; para em "\n[", o começo da mensagem de outra pessoa). Palavras: os 3
  tokens mais prováveis (palavra nova, ou no meio de uma palavra: completar ou a próxima), cada um completado até o fim
  da palavra. O cache de atenção fica guardado entre as letras digitadas (só o que mudou passa pelo modelo).
  `WhatsappTest` compara com uma referência em PyTorch (mesmo algoritmo, sem cache; casos rodados nas duas ordens) e
  confere a instalação do zip. A tela não foi testada aqui (sem emulador; o Maven Central bloqueou o download do
  Robolectric por limite de IP).

**Teclado unificado (07/12, app 0.20.1):** a pedido do usuário, o modelo não recebe mais quem vai escrever: o prompt
termina com "Próxima mensagem:" sozinho e o modelo prevê a próxima mensagem da conversa, de quem for, com base em tudo o
que viu (as mensagens anteriores continuam com os nomes). `tools/whatsapp.py --com-nome` volta ao formato antigo. O
conversor grava `formato.json`; a célula 8 passa o formato ao `finetune.py --meta nome_no_prompt=...`, que o guarda
dentro do `finetuned.pt` a cada época salva (vale mesmo se o treino parar no limite de tempo), e o
`exportar_whatsapp.py` põe `nome_no_prompt` no zip (sem a chave: `finetuned.pt` gravado antes de 07/12 01:50 UTC = com nome). O app só manda o nome
quando o zip diz `nome_no_prompt: true`. Os exemplos de teste levam quem escreveu à parte (`[[prompt, msg], {"falante":
...}]`), para o `--eu` continuar funcionando. A avaliação mede também **entre as 3** (a próxima palavra está entre as 3
sugeridas, como os botões do app e de um teclado; `tres_palavras`, igual ao `core/Whatsapp`).

Para depois: a acessibilidade (ler a conversa aberta no WhatsApp e sugerir por cima), acerto entre as 3 sugestões na
avaliação (como o teclado), mais épocas.
