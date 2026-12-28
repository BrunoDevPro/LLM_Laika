# Laika no Android

App de conversa com a Laika rodando **inteira no celular**, sem internet: o mesmo modelo do
`finetuned.pt`, o tokenizer, a busca nos textos (RAG) com citação `*Título` e a memória do usuário.
Pela tela **Treinar**, o app também liga as células do treino no Google Colab, sem você deixar o Colab
aberto, e traz o modelo novo de volta para o celular.

## Instalar

1. Copie o `Laika.apk` para o celular e abra o arquivo.
2. O Android vai pedir para permitir "instalar apps desta fonte" (o app não vem da Play Store). Permita.
3. Abra a Laika. Ela carrega em poucos segundos e já responde.

Requer Android 8.0 ou mais novo. O APK tem ~36 MB. A conversa não usa a internet; só a tela Treinar usa.

## O índice completo do RAG (opcional, recomendado)

O app já vem com um índice pequeno (textos de `data/modern` e um livro). Para a Laika buscar na
Wikipédia e nos 495 livros, importe o `laika_rag.db` (~640 MB):

1. No celular, abra o Google Drive e baixe `Meu Drive/LLM_Laika/rag/laika_rag.db`.
2. Na Laika: botão de versões (no topo) → **Escolher arquivos** → escolha o arquivo.
3. O app copia o índice para a pasta dele (precisa de ~1,3 GB livres durante a cópia) e guarda a
   versão anterior como backup. Depois, pode apagar o arquivo baixado.

## Atualizar depois de um treino no Colab

**Pela tela Treinar (mais fácil):** depois que a célula 6 rodar pelo app, o modelo aparece em
**Modelos prontos**: toque em **Baixar e usar**.

**Pelo Google Drive:** no Colab, rode a célula *6) EXPORTAR PARA O CELULAR*; ela grava
`Meu Drive/LLM_Laika/laika_pacote.zip`. No celular, baixe o arquivo pelo app do Drive e, na Laika:
botão de versões (no topo) → **Escolher arquivos** → o zip.

O zip pode ter o modelo (`finetuned.pt`, `pretrain_best.pt`, `tokenizer.json`), o índice
(`laika_rag.db`, se marcar `INDICE`) e/ou os livros e artigos (se marcar `TEXTOS`: o celular monta o
índice do RAG com eles, junto com os textos próprios que já vêm no app). Também dá para escolher os
arquivos soltos de `Meu Drive/LLM_Laika/checkpoints` de uma vez. O app converte os `.pt` sozinho,
confere se combinam e guarda a versão anterior como backup. Importações longas continuam com a tela
apagada (fica uma notificação com o progresso e o botão Cancelar).

## Versões e backups

Cada versão guarda tudo: modelos, tokenizer, índice do RAG, memória e conversa. O botão do topo (o nome
da versão) abre um painel com todos os modelos do celular: um toque troca de modelo. Em **Versões e
backups**: fazer backup (com nome editável), usar um backup, renomear, exportar como `.zip` (para guardar no
Drive) e importar de volta. Os backups compartilham os arquivos iguais, então guardar várias versões
não repete os 640 MB do índice.

## Colab pelo app (treinar na nuvem)

Menu ⋮ → **Treinar**. O app pede ao GitHub Actions do repositório para ligar uma
máquina do Colab (com o [Colab CLI](https://github.com/googlecolab/google-colab-cli)), rodar as células
escolhidas com os parâmetros da tela (os mesmos campos do `colab.ipynb`: `MODO`, `EPOCAS`...) e
desligar a máquina no fim. Tudo continua sendo salvo no seu Google Drive, como no navegador.

Uma vez só:

1. No GitHub, junte este branch ao `main` (o workflow `.github/workflows/colab.yml` precisa estar no
   branch principal).
2. Crie um token em <https://github.com/settings/personal-access-tokens/new> ("fine-grained"), só
   para o repositório LLM_Laika, com as permissões **Actions** (leitura e escrita), **Secrets**
   (leitura e escrita) e **Contents** (leitura).
3. No Colab (navegador), rode a célula **0** do `colab.ipynb`: ela faz o login do Google com as
   permissões do Colab CLI e guarda essa permissão no GitHub (segredo `COLAB_ADC`), usando o token.
4. No app, tela Treinar: cole o repositório e o token.

Depois: marque as células (a 1 sempre roda antes; há atalhos como "Só fine-tuning", "1 milhão de artigos"
e "Modelo de 50M"), escolha a GPU e toque em **Rodar no Colab**. A tela mostra cada célula (✓, ⏳, ✗)
e as últimas linhas da saída; dá para cancelar. Pode fechar o app: ele avisa por notificação quando o
Colab terminar e quando precisar de você. Na primeira vez, o Colab pode pedir **autorização para usar o
Google Drive**: toque em **Autorizar**, permita o acesso e depois em **Já autorizei**.

Cuidados: o repositório é público, então os registros do GitHub Actions e o zip do modelo (guardado
por 14 dias como artefato) também ficam visíveis para quem entrar no repositório. O app tira e-mails
e tokens do que publica. A máquina do Colab gasta unidades de computação enquanto está ligada (uma
execução para sozinha no fim ou em até 6 horas). A ponte pelo Colab CLI foi testada só com um Colab
de mentira (`colab/teste_laika_colab.py`); na primeira vez, acompanhe pela tela Treinar.

## O que tem no app

- Conversa em bolhas, com pontinhos enquanto a Laika pensa, a resposta aparecendo palavra por palavra e
  um botão para parar. Se você rolar para cima, a tela não puxa para baixo; o botão ↓ volta para o fim.
- O teclado só abre quando você toca no campo de mensagem.
- Toque ou segure uma mensagem: aparece uma barra flutuante com ícones, logo acima da bolha. Nas respostas:
  **Copiar**, **Trecho lido** (o contexto do RAG) e **Gerar outra**. Nas suas mensagens: **Copiar** e
  **Editar** (para enviar de novo).
- RAG igual ao `chat.py`: mesmas regras (`wants_rag`, limite de confiança, busca pelo nome próprio, até
  6 trechos conforme a janela) e a fonte no fim (`*Título`). Na 1.7, a busca foi corrigida: perguntas sobre
  a cadela Laika voltaram a usar o RAG, "Você sabe..." não conta mais como pergunta pessoal, o radical das
  palavras não junta mais "capital" com "capítulo" e os textos próprios precisam da nota mínima.
- Na 1.8, "Faça uma frase com o meu nome" põe o nome guardado no Contexto (e "o seu nome", o da Laika), e
  perguntas curtas como "Mas em que mês foi?" ou "Quem era o líder?" usam a conversa anterior, sem buscar no RAG.
- Na 1.10: **chats** como nos assistentes de conversa (botão ☰ no canto de cima): cada chat tem a sua conversa e
  a sua memória, a IA dá o título (dá para renomear), e dá para arquivar e apagar. Trocar de modelo não pergunta
  mais nada. Cada modelo pode ter um **apelido** (segure o modelo no seletor, ou "Apelido" em Versões e backups).
  O botão **+** do campo de mensagem tem resposta longa, completar texto e memória de IA (e não abre nem fecha o
  teclado). O painel de chats fecha arrastando para a esquerda. Num chat em que outro modelo respondeu, aparece
  "*modelo X usado" (com o apelido) depois das respostas dele.
- Na 1.12: contas simples ("Quanto é 7 + 5?", "Calcule 6 x 7") são calculadas pelo app, sem o modelo;
  cumprimentos e despedidas ("Bom dia!", "Tchau!") não buscam mais no RAG; a busca prefere o artigo cujo título
  começa pelo assunto ("Pantanal" antes de "TV Pantanal"); nos pedidos de resumo, a geração evita copiar
  sequências do texto; e nenhuma sequência de 6 tokens se repete dentro da resposta (as respostas longas
  entravam em ciclo). O app também ficou mais rápido para ler o prompt com o modelo de 100M (os pesos em
  float16 não são mais convertidos de novo a cada token, e usa até 8 núcleos), e "Respostas rápidas" (Opções) usa
  no máximo 2 trechos do RAG. O título do chat evita copiar a mensagem. Entre homônimos ("Java"), a busca prefere
  o artigo mais antigo da Wikipédia, salvo se a pergunta der uma pista ("a ilha de Java").
- Na 1.13: em Treinar → Modelos prontos, além de "Baixar e usar", **Salvar zip** (baixa o zip com tudo da
  versão para uma pasta do celular, sem trocar o modelo) e **Publicar no GitHub** (cria um release no repositório com
  o zip; o arquivo vai do artefato para o release no próprio GitHub, sem passar pelo celular).
- Na alpha 0.13.1 (a numeração do app recomeçou como alpha): **Publicar** também em Versões e backups, para a
  versão em uso e cada backup (o app monta o zip e o envia ao release; o token precisa de Contents: leitura e escrita).
  O nome do release é o da versão e a descrição sai sozinha: parâmetros, dimensões, camadas, contexto, val loss,
  passos e tokens do pré-treino e datas.
- Na alpha 0.14.0: publicar, exportar e salvar zip rodam numa segunda fila e **não travam o chat** (dá para
  conversar enquanto isso; pedir outra tarefa igual mostra "Espere terminar"); trocar de modelo reaproveita o
  tokenizer e o índice quando são os mesmos (e guarda a contagem de trechos, que levava segundos no índice grande),
  e abrir o seletor de modelos já lê os modelos dos backups para a troca ser mais rápida. Todos os diálogos têm o
  visual do app (cantos arredondados, cores do tema, modo escuro), a barra de rolagem ficou fina e arredondada, e a
  gaveta de chats abre arrastando para a direita de qualquer ponto da conversa (e fecha arrastando para a esquerda de
  qualquer ponto). As mensagens não mostram mais tokens/s; o nome do modelo aparece **em cima** da resposta, só
  quando muda. **Gerar outra** guarda as respostas anteriores: setas ‹ 2/3 › embaixo da bolha. Menu ⋮ → **Testar
  respostas**: escreva uma pergunta, escolha quantas respostas (1 a 20), temperatura, tamanho, RAG, memória e resposta
  longa; avalie cada resposta (acertou, em parte, errou e nota de 0 a 5, com comentário); o relatório soma tudo e
  exporta em .md ou .csv. Em **Treinar**, o saldo de **unidades de computação** do Colab (workflow `unidades.yml`,
  que roda `colab usage` sem ligar máquina; ~1 min, sozinho a cada 2 h ou em "Atualizar").
- Na alpha 0.14.1: em Testar respostas, o modelo em uso aparece no topo com **Trocar**, há a opção **Respostas
  rápidas**, os botões não aparecem mais cortados e o relatório começa reduzido (toque para estender; lá ficam
  Exportar, Renomear e Excluir).
- Na alpha 0.24.0: **PQ-Bench** em Testar respostas (nota de 0 a 100 para modelos pequenos, no próprio celular)
  e a busca (RAG) não é mais usada em conversa e em pedidos de criação ou de ajuste.
- Na alpha 0.24.0 **todos os atalhos da tela Treinar foram retirados** (marque as células e escolha a GPU à mão);
  os atalhos citados abaixo e nos guias não existem mais.
- Na alpha 0.14.2: atalho **Estender o 100M** em Treinar: escolha o total de GigaVerbo (4 a 10 bilhões de tokens),
  veja a conta (passos, horas de A100, unidades e quantas execuções) e prepare o passo 1 (baixar os dados, sem GPU)
  ou o passo 2 (célula 3 com MODO "continuar", PASSOS calculado, COMPILAR e A100). Se uma execução parar no limite de
  ~6 h, o passo 2 de novo continua do último passo salvo.
- Na alpha 0.15.0: **Modelo compacto (int8)** (menu ⋮ → Opções, ligado por padrão): nos modelos de 20M+ parâmetros,
  os pesos viram int8 ao carregar (uma escala por linha) e a conta é feita com inteiros. Metade da memória do float16
  (o de 100M: ~105 MB em vez de ~210 MB) e cada token ~1,5× mais rápido (no PC, num modelo do tamanho do de 100M com
  4 núcleos: 54,6 → 34,8 ms por token; a leitura do prompt melhora ~10%). O arquivo do modelo não muda; desligar a
  opção volta ao float16 na próxima resposta. Com pesos sorteados, o token mais provável não mudou e os logits
  ficaram a ~2% do float32; compare as respostas em Testar respostas, com a opção ligada e desligada.
- **Memória de IA:** as últimas 5 trocas da conversa entram no prompt (as que couberem na janela), então
  dá para perguntar "E da Itália?" depois de "Qual é a capital da França?". Só nas mensagens que dependem
  da conversa ("E...", "Por quê?", "isso", "ele"...): numa pergunta nova, o histórico fica de fora para o
  modelo não repetir a resposta anterior. Limpar a conversa zera.
- Memória do usuário igual ao `memory.py` ("meu nome é…", "lembre que…", "o que você lembra de mim?"),
  salva no celular no mesmo formato do `memoria.json`.
- Menu ⋮: **Opções** (um grupo que abre e fecha com as caixinhas: mostrar fontes, buscar nos textos,
  memória do usuário, memória de IA, **respostas longas** e **modo completar texto**, o `--base` com o
  `pretrain_best.pt`),
  barrinhas de **temperatura** (de 0,10 a 1,50, de 0,01 em 0,01) e de **tamanho das
  respostas** (16 a 120 tokens com os modelos de janela 256; 200 com 512; 400 com o de 100M, que tem 2048;
  quanto maior, mais a Laika tenta escrever), o que a Laika lembra de você, versões e backups, **Treinar** e
  limpar a conversa.
- **Modelo de 100M** (RoPE, contexto 2048): o app guarda as matrizes em float16 (~210 MB de memória) e o
  cache de atenção cresce conforme a conversa. Funciona, mas é bem mais lento que o de 7M. Na tela Treinar,
  os atalhos **Dados para 100M** e **Modelo de 100M** preparam as células (ver `docs/TREINO_100M.md`).
- Cada resposta mostra o tempo, a velocidade (tokens por segundo), os tokens da resposta e o total com o
  prompt; cada pergunta mostra quantos tokens tem.
- **Respostas longas**: com a opção ligada, toda pergunta ganha " Resposta longa." no fim e o tamanho vai ao
  máximo. Sem a opção, escrever "Explique melhor." ou "Resposta longa." na pergunta faz o mesmo.
- Se a versão em uso não abrir, o app oferece voltar para o backup mais recente.
- Modelos grandes (como o de 50M, ~260 MB de memória): o app mantém um carregado por vez. Ao trocar entre
  conversar e completar texto, ele libera o outro; se faltar memória, avisa em vez de fechar.
- Os comandos do `chat.py` também funcionam: `/fontes`, `/rag`, `/memoria`.

## Como funciona

O PyTorch não roda no Android, então o transformer foi reescrito em Java (`core/`):

| Arquivo | Equivale a |
|---|---|
| `Modelo.java` | `model.py` (posições aprendidas ou RoPE), com **cache de atenção (KV cache)**, pesos em float16 nos modelos grandes e as contas divididas entre os núcleos |
| `Tokenizador.java` | o `tokenizer.json` (BPE byte-level da biblioteca tokenizers) |
| `Laika.java` | `build_prompt` e `generate` do `chat.py` (top-k, top-p, penalidade de repetição) |
| `IndiceRag.java` | `RagIndex` do `rag.py` (SQLite FTS5, mesma pontuação) |
| `Memoria.java` | `memory.py` |
| `Texto.java` | as funções de RAG do `data_utils.py` |

Os pesos vão no APK em float16 (13,7 MB por modelo); a conta é feita em float32.

**Conversa no processador:** para responder, um token por vez, o modelo de ~7 milhões de parâmetros é
mais rápido no processador (com o cache de atenção, poucos milissegundos por token). O treino fica no
Colab (tela Treinar).

### Conferido contra o Python

`core/referencias.py` gera as respostas do código original e `gradle :core:test` compara:
666 textos tokenizados iguais, logits com diferença máxima de ~1e-5 para o PyTorch,
geração gulosa idêntica (com cache e passando da janela de 256), busca do RAG (nome próprio e vários
trechos, quando usar o histórico; também com um índice de artigos reais, `LAIKA_RAG_DB=<índice>` com o mesmo
índice no `referencias.py --rag-db`), memória, prompt (com histórico, janelas de 256 e 512) e a penalidade do
fim iguais. O modelo com RoPE (`RopeTest`, um checkpoint `tiny_rope`) dá os mesmos logits do PyTorch
(diferença ~7e-6), também com os pesos em float16, e o `.bin` convertido no celular é igual ao do exportador.
Também: o índice montado no celular igual ao do `rag.py build`, o zip do Colab virando uma versão nova,
o leitor do `colab.ipynb` igual ao do `colab/laika_colab.py` e o cliente do GitHub contra um servidor falso.

## Gerar o APK de novo (depois de um novo treino)

Precisa de JDK 17+ e do Android SDK (ou do Android Studio).

```bash
# 1) Converte os checkpoints (finetuned.pt, pretrain_best.pt, tokenizer.json) para o app
python android/exportar_modelo.py --checkpoints checkpoints --livros data/books
#    (--livros entra no índice pequeno que vai dentro do APK; use uma pasta com poucos livros)

# 2) Opcional: confere o Java contra o Python
python android/core/referencias.py --checkpoints checkpoints
cd android && LAIKA_CHECKPOINTS=../checkpoints LAIKA_LIVROS=<pasta com um livro e titulos.tsv> ./gradlew :core:test

# 3) Monta o APK
./gradlew :app:assembleRelease
#    -> android/app/build/outputs/apk/release/app-release.apk
```

Os arquivos gerados no passo 1 (`app/src/main/assets/`) não vão para o Git, como os checkpoints. Sem os checkpoints,
use o modelo de fábrica do release "Laika Tiny": `chat.bin` → `laika_chat.bin`, `base.bin` → `laika_base.bin`,
`tokenizer.txt`, e o índice pequeno com `exportar_modelo.export_mini_rag`.

**Assinatura:** desde a 0.19.0 o APK é sempre assinado com `android/laika.keystore` (no repositório, senha `laika-app`,
apelido `laika`), configurado no `app/build.gradle`. Nunca troque essa chave: um APK com outra chave não instala por
cima. Até a 0.18.1 o app (`com.brunodevpro.laika`) era assinado com a chave de depuração da máquina que montava o APK,
e essa chave se perdeu; por isso a 0.19.0 é um app novo, **Laika 2** (`com.brunodevpro.laika2`), instalado ao lado
do antigo. Os modelos passam pelo Versões e backups (exportar no antigo, importar no novo); os chats ficam no antigo.
- Na alpha 0.15.1: em **Treinar**, os botões **Laika** e **HP 50g** escolhem o notebook. Com HP 50g, a tela mostra as
  células do `hp50g/hp50g.ipynb` (dados, varreduras, professor, treino final, exportar) e atalhos com a GPU de cada
  etapa (dados e exportar sem GPU; varredura e treino final na L4). Roda do mesmo jeito que a Laika (GitHub Actions,
  Colab CLI, autorização do Drive pelo app); os resultados ficam no Drive em `LLM_Laika/hp50g`.
- Na alpha 0.16.0: em Treinar → **HP 50g**, os atalhos seguem a Laika MoE para a HP 50g:
  1. Dados do MoE (sem GPU);
  2. Varredura (A100);
  3. Denso de comparação (A100);
  4. Treino do MoE (A100);
  5. Exportar (sem GPU), com `hplm.bin` v2, `vetores_teste.json` e a comparação com o denso.

  O treino e a exportação estão em `hp50g/` (ver `hp50g/LEIA-ME.md`).
- Na alpha 0.17.0: acima do campo de mensagem, a barrinha **Contexto: N de J tokens (%)** mostra quanto da janela do
  modelo a conversa ocupa (o prompt da última resposta, com Contexto do RAG e histórico, mais a resposta); verde até
  60%, amarela até 85%, vermelha acima. Tocar explica que as mensagens mais antigas saem quando não cabem mais. Com
  janela de 1024 ou mais (modelos de 100M), as últimas 8 trocas entram em toda mensagem, com 500 tokens guardados
  para elas antes dos trechos do RAG; com janela menor, só nas mensagens de seguimento, como antes. A penalidade do
  fim da resposta só vale com "Respostas longas" ou o gatilho ("Resposta longa.", "Explique melhor.").
- Na alpha 0.17.1: em Treinar, a célula 3 aceita o `PRESET` **colab_200m** (~201M, contexto 2048; pede ~4 bilhões de
  tokens: `GIGAVERBO` de 4 bilhões na célula 2, `PROJETO` novo na célula 1 e `MODO = "do_zero"` com A100).
- Na alpha 0.18.0: em Treinar, a linha da Laika de 30M (especialista em conversa, `docs/TREINO_30M.md`): **Dados para 30M**
  (célula 2 sem GPU, junta as conversas para o pré-treino), **Modelo de 30M** (células 3, 4, 6 e 7 na A100, no PROJETO
  `laika30m`, com o fine-tuning de conversa) e **Continuar o 30M** (se parar no limite de 6 h).
- Na alpha 0.18.1: "Continuar o 30M" ganhou uma linha própria (na 0.18.0, o terceiro botão da linha não cabia e era
  espremido numa coluna fina). Os atalhos do 30M mantêm um PROJETO que já tenha "30" no nome (senão usam `laika30m`) e
  sempre esvaziam o PARTIR_DE: o 30M não parte do pré-treino de outro modelo.
