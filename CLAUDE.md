# LLM Laika — guia do projeto para o Claude Code

Este arquivo é lido automaticamente pelo Claude Code. Ele resume o que o projeto é, como está
organizado, por que as decisões foram tomadas, os números medidos e os próximos passos planejados.
Escrito em 22/10/2026; atualizado em 23/10/2026 (app 1.2: Colab pelo app, zip único, sem treino no celular;
app 1.3: preset de 50M, Wikipédia com até 1 milhão de artigos, +3.300 perguntas genéricas;
app 1.4: memória de IA (histórico no prompt), RAG com vários trechos e busca pelo nome próprio, ~20 mil perguntas
da Wikipédia com contexto, taxa de aprendizado automática, menu novo no app; em 24/10/2026, app 1.5: memória de
IA só em mensagens de seguimento, preset de 100M com RoPE e contexto 2048, cache de atenção no Python, Corpus
Carolina e GigaVerbo, +2.040 perguntas com respostas longas, "por quê" e sim ou não; app 1.6: gatilho de resposta
longa ("Explique melhor.", "Resposta longa.", opção "Respostas longas" no app), tokens por mensagem, +5.313 perguntas
de pessoas, datas por extenso, séculos em algarismos romanos e conceitos; app 1.7: busca do RAG corrigida
(a cadela Laika, radical novo, textos com nota mínima), até 6 trechos com janela 2048, fine-tuning como fonte de
conhecimento, GigaVerbo-v2-SFT e `avaliar.py`; em 25/10/2026, app 1.8: leitura de datas de acontecimentos, respostas
sem datas por extenso, +1.048 perguntas de quem fez, por quê, líder, mês e duas perguntas em uma, seguimentos como
"Mas em que mês foi?", nome do usuário e da Laika no Contexto em "Faça uma frase com o meu nome"; app 1.9: PROJETO
no Colab (cada modelo com as suas pastas e o zip indo direto para os backups do app com o nome), salvar por cima e
limpar backups no app, "Temperatura" no menu, identidade reforçada contra os personagens do SFT; em 26/10/2026, app
1.10: chats com memória própria e título dado pela IA, apelido dos modelos, botão + no campo de mensagem; 1.11: resumos de verdade, com 1.008 resumos escritos à mão, sem os resumos extrativos e com o `summarization` do SFT; em 27/10/2026, app 1.12: contas calculadas fora do modelo, cumprimentos fora do RAG, busca que prefere o título que começa pelo assunto, geração sem copiar nos resumos e sem repetir trechos, homônimos fora do conhecimento, resumos com peso 3 e "Sim"/"Não" equilibrados; também 7.350 perguntas sobre fatos de pessoas com Contexto, perguntas duplas, ~1 mil títulos de chat novos, homônimos do RAG pelo artigo mais antigo e o app mais rápido para ler o prompt; em 30/10/2026, app 0.14.0-alpha: tarefas sem travar o chat, diálogos com o visual do app, gaveta de chats arrastável de qualquer ponto, "Gerar outra" com setas, modelo em cima da resposta, tela Testar respostas e unidades do Colab em Treinar).

## 1. O que é

A **Laika** é um modelo de linguagem pequeno (transformer estilo GPT), **treinado do zero em PyTorch,
em português**, com:
- pré-treino em livros do Project Gutenberg, artigos da Wikipédia em português e textos escritos para o projeto;
- fine-tuning de perguntas e respostas (formato de chat);
- **RAG** (busca em artigos e livros com SQLite FTS5) que coloca um trecho como "Contexto:" no prompt e
  cita a fonte no fim da resposta (`... *Nome do artigo`);
- **memória do usuário** (nome, cidade, gostos, "lembre que...") fora do modelo, em JSON;
- **memória de IA**: as últimas trocas da conversa (até 5) entram no prompt, quantas couberem na janela, só quando a
  mensagem depende da anterior (`follows_up`);
- treino no **Google Colab** (arquivos no Google Drive) e um **pacote para rodar no Windows** (CPU).

Repositório: `github.com/BrunoDevPro/LLM_Laika` (público, branch `main`).
O nome é uma homenagem à cadela Laika (Sputnik 2, 1957). A interface e os comentários do código são em português.

## 2. Estado atual (números medidos)

| Item | Valor |
|---|---|
| Modelo em uso (preset `colab`) | ~7M parâmetros: 256 dim, 6 camadas, 8 cabeças, contexto 256, vocabulário BPE 8000 |
| Pré-treino | 10.000 steps (lote 64 × 256); melhor `val loss` **3,62** no step 9.500 (ainda melhorava) |
| Fine-tuning | `val loss` **2,12** (média de "livros" e "escritos à mão") |
| Dados no Drive | 495 livros (~17 M palavras) + ~99 mil artigos aproveitados de 100 mil (~31 M palavras, ~314 palavras/artigo) ≈ **80 M tokens** |
| Índice RAG | `laika_rag.db` 636 MB, **1,09 milhão de trechos** (678 mil wiki, 413 mil livros, 124 textos) |
| Velocidade de treino medida | T4: ~95 mil tokens/s com o modelo de 14M (≈ 9 TFLOPS efetivos) |
| Exemplos de fine-tuning escritos | `pergeresp.txt` 18509 + `identidade.txt` 274 + `leitura.txt` 512 + `biografias.txt` 7350 = **26645** (3333 genéricas de `tools/genericas_*.py`; 627 respostas longas, 438 "por quê" e 1094 sim ou não de `tools/longas*.py`, `porque*.py`, `simnao*.py`; 5313 de pessoas, datas, séculos, conceitos e gatilho de `tools/pessoas*.py`, `eventos.py`, `conceitos*.py`; 1048 de quem fez, por quê, líder, mês e nomes de `tools/eventos2.py` e `nomes_sections`; 164 de identidade de `tools/identidade4.py`; 1693 títulos de chat de `titulos_sections` e `tools/titulos.py`; 1008 resumos de `tools/resumos*.py`) + `conversas.jsonl` com **2299** conversas de 2 a 3 trocas + `data/qa/dados_*.jsonl` (25/12: 30127 mensagens e 10914 conversas de 2 a 5 trocas escritas com IA, a meta de 40 mil completa; validador ok, conteúdo só conferido por amostra) |
| Preset de 100M (`colab_100m`) | 103,5M parâmetros, RoPE, contexto 2048, vocabulário 24 mil, 8 mil passos de 262 mil tokens (~2,1 bilhões); **ainda não treinado**. Configuração completa em `docs/TREINO_100M.md`; guia antigo do README em `docs/GUIA.md` |
| Textos próprios (`data/modern/`) | 130 (20 maiores + 110 simples) |

Os checkpoints atuais (`pretrain_best.pt`, `finetuned.pt`, `tokenizer.json`) ficam no Drive em
`Meu Drive/LLM_Laika/checkpoints/` e **não estão no Git**.

**Limitação de ambiente:** o ambiente em que este código foi escrito não tinha acesso ao PyPI, então
**o PyTorch nunca foi executado aqui**. Tudo que depende de torch foi testado só no Colab pelo usuário;
o resto (gerador de dados, RAG, memória, montagem do prompt) foi testado com um torch falso. Se o
Claude Code tiver PyTorch disponível, vale rodar um teste ponta a ponta com `--preset tiny`.
(Em 23/10/2026 o Claude Code rodou com PyTorch 2.14 em CPU: `train → rag build → finetune → chat` com
`--preset tiny` funcionou, e os checkpoints reais foram comparados com o app Android.)

## 3. Estrutura

| Arquivo | Função |
|---|---|
| `model.py` | `TinyLLM`: atenção causal (`F.scaled_dot_product_attention`, `is_causal=True`), pré-LayerNorm, GELU, pesos compartilhados entre embedding e saída, **posições aprendidas** (`pos_emb`, tamanho = `block_size`) ou **RoPE** (`rope=True` no config: gira as metades de q e k, tabelas `rope_cos/sin` fora do state_dict, sem `pos_emb`). `forward(idx)` treina; `forward_cached(idx, past)` gera com cache de atenção (mesma saída, conferida). `build_model(config)` cria a partir do dict salvo no checkpoint. |
| `config.py` | Presets: `tiny` (CPU, ~1,3M), `tiny_rope` (o tiny com RoPE e contexto 256, para testes), `colab` (~7M, o atual), `colab_big` (~14M), `colab_50m` (~52M: 512 dim, 14 camadas, 8 cabeças, contexto 512, vocabulário 16 mil, lote 32 × acumulação 2) `colab_30m` (~31M especialista em conversa: 384 dim, 14 camadas, 6 cabeças, RoPE, contexto 1024, vocabulário 16 mil, lote 64 × 1024 × acumulação 4, lr 1,5e-3, 24 mil passos = ~6,3 bilhões de tokens, `conversas_repeat=2`; ver `docs/TREINO_30M.md`; ainda não treinado), `colab_200m` (~201M: 1024 dim, 14 camadas, 16 cabeças, RoPE, contexto 2048, vocabulário 24 mil, lote 8 × 2048 × acumulação 16, lr 3e-4, 16 mil passos = ~4,2 bilhões de tokens; ainda não treinado) e `colab_100m` (~104M: 768 dim, 12 camadas, 12 cabeças, RoPE, contexto 2048, vocabulário 24 mil, dropout 0, lote 16 × 2048 × acumulação 8, lr 5e-4, 8 mil passos, `tokenizer_mb=1500`). Os dois maiores pedem MODO `do_zero` e muitos dados. `accum`, `rope` e `tokenizer_mb` são opcionais no preset. |
| `train.py` | Pré-treino. Lê `data/books`, `data/wiki`, `data/modern` (esta 3×), `data/carolina` e `data/gigaverbo` (as que existirem) e, só nos presets com `conversas_repeat` (o `colab_30m`), `data/conversas` (conversas no formato do chat, N×; nos outros presets a pasta compartilhada do Drive fica de fora, para não mudar os dados de um treino em andamento). Treina o tokenizer BPE (byte-level) se não for `--resume`; com `tokenizer_mb`/`--tokenizer-mb`, numa amostra dividida igualmente entre as pastas (sem os `<|endoftext|>`). Arquivos grandes são tokenizados em pedaços de ~1 MB, em grupos de ~32 milhões de caracteres (a RAM não estoura com 8 GB de texto); `--tokens-backup` guarda/traz uma cópia dos tokens (célula 3: `Drive/LLM_Laika/tokens`). `--accum`, `--compile` (torch.compile; salva os pesos do modelo original). Validação = últimos 5% de **cada** arquivo. Os tokens vão para `data/tokens/` (uint16, lidos com `np.memmap`, reaproveitados enquanto os textos e o tokenizer não mudam), então a RAM não limita o tamanho dos dados. Acumulação de gradiente (`accum`), bf16 na A100/L4 (fp16 + GradScaler na T4), TF32, early stopping, cosine com warmup. Salva o melhor em `checkpoints/pretrain_best.pt` (`model`, `config`, `step`, `val_loss`) e, a cada validação, `pretrain_last.pt` (pesos, otimizador, scaler, step, geradores aleatórios): `--resume` continua dele do ponto exato (ex.: depois do limite de 6 h do GitHub Actions); se o treino já tinha acabado, parte do melhor com um agendamento novo. O `last` é apagado no fim. |
| `finetune.py` | Parte do `pretrain_best.pt` e grava `checkpoints/finetuned.pt` (**sobrescreve** a cada melhora, sem backup). Loss só nos tokens da **última** resposta. Guarda o `finetuned.pt` anterior em `checkpoints/backups/` (os 3 últimos; `--no-backup`). A identidade tem peso extra (`--identity-boost 2`) e, desde a 1.9, pelo menos `--identity-share 0.005` dos exemplos da época (até 16 repetições), senão some no meio do SFT e do conhecimento. bf16 na A100/L4; replay em trechos de até 512 tokens. Taxa de aprendizado automática (`--lr`): 5e-5 até 20M de parâmetros, 1e-4 acima. Lê todos os `data/qa/*.jsonl` menos `--conversas-fora` (padrão `conversas_coerentes.jsonl`, as conversas por molde que a Laika 200M decorou). Memória de IA: as conversas de `data/qa/conversas.jsonl` e ~30% dos outros exemplos (`--history-share`) ganham de 1 a 4 trocas curtas anteriores (só se couber no bloco). Leitura da Wikipédia: `--wiki-leitura 20000` perguntas tiradas dos trechos (`--wiki-mb 40` de artigos no mínimo, e 1,6 MB por mil perguntas pedidas, desde 26/12: 40 mil = 64 MB; "Onde X nasceu?", "Quando X foi fundada?", "O que X inventou?", "Quantos habitantes tem X?", e na 1.8 "Quando aconteceu X?", "Em que mês foi X?", "Quem liderou X?"; na 1.12 idiomas, estudos, casamento, filhos, prêmios, times, instrumentos e pais, e ~10% de perguntas duplas, `compound_question`) com o trecho como Contexto; 10% com o trecho de outro artigo e resposta "não sei"; com janela ≥ 512, metade ganha um segundo trecho do mesmo artigo. Mistura em cada lote: exemplos escritos (`data/qa/`, pelo menos ~25%; com os 7,6 mil atuais cada um aparece 1× por época, ~37%; identidade com peso extra), sintéticos (`--synthetic 10000`: continue/complete/frase com palavra + "O que é X?" da Wikipédia em `data/qa_auto/`; o resumo extrativo dos livros, que copiava uma frase do trecho, está desligado desde a 1.11: `--resumos-extrativos 0`, antes 0,2) e replay de texto puro. Com o índice RAG, ~70% das perguntas que pedem informação ganham "Contexto:" (`--rag-share 0.7`, buscado com `rag.contexts`, igual ao chat). **Conhecimento** (`--conhecimento`, 1.7): os N artigos "mais importantes" da Wikipédia (`select_articles`: os mais longos, com peso a mais para os primeiros arquivos; automático = 5 mil até 20M de parâmetros, 20 mil acima; fora `--conhecimento-excluir "Madeira,Areia"`) viram perguntas **sem** Contexto (`knowledge_examples`: cada fato de `_reading_pairs` em `--conhecimento-formas 4` formas, mais "Fale sobre X." com o começo do artigo), repetidas `--conhecimento-repetir 2` vezes por época, fora do RAG e do histórico; desde a 1.12 sem homônimos (`homonym_article`: "Santos Dumont (cruzador)" ensinava "Quem foi Santos Dumont?" → "um cruzador"). **Resumos** (1.12): os pedidos de resumo escritos à mão saem do pergeresp e entram `--resumo-boost 3` vezes o peso dele. **SFT** (1.7): as conversas de `data/sft/*.jsonl` (`--sft-max 300000`), também fora do RAG e do histórico; o que passa do bloco é descartado. As buscas do RAG rodam em paralelo (`find_contexts`, um processo por núcleo, até 16) com cache em `data/rag/contextos_cache.json` (vale enquanto o índice e `rag.RAG_VERSAO` não mudam; gravado a cada 5 mil buscas); o SFT é lido de `data/sft/sft_todas.jsonl` (`prepare_data.ler_sft`, que junta os arquivos dos grupos em paralelo quando ele falta); a tokenização é em lotes. **Lotes agrupados por tamanho** (`make_batches`): até `--batch-size` exemplos e até `--tokens-por-lote` (padrão batch-size × min(janela, 512)) tokens com o enchimento, ordenados por tamanho dentro de blocos sorteados de 8192; o progresso da época aparece a cada 2 min (lotes, loss, tokens/s, tempo restante); a validação usa até `--val-max 2000` exemplos de cada tipo. A validação mostra também `val conhecimento` e `val SFT` (o critério de parada continua livros + escritos). **2 épocas** por padrão. Mostra 8 respostas de teste por época. Desde 26/12, **retomada**: a cada `--ponto-cada 15` min grava `finetuned_last.pt` (pesos, otimizador, scaler, época, lote, sorteios); rodar de novo com as mesmas opções e o mesmo pré-treino continua dele (pesos idênticos no teste em CPU com `kill -9`), e o arquivo é apagado no fim. Acima de 300M (`model.RECALCULAR_ACIMA`), treino e fine-tuning recalculam as camadas na volta (gradient checkpointing; na TPU do fine-tuning, sem dropout) e o ponto de retomada é lido com mmap (no Drive, o grande é antes copiado para o disco local) e carregado mantendo as opções do otimizador da máquina atual (`acelerador.carregar_otimizador`: um ponto de GPU continuado na TPU levava `fused=True` junto); no pré-treino a falta de memória na GPU reduz o micro-lote quantas vezes for preciso. Faltou memória na GPU num lote: ele é feito em partes (`passo_do_lote`, mesma média) e o treino segue; `expandable_segments` reduz a fragmentação. |
| `chat.py` | Conversa. `build_prompt(question, tokenizer, block, rag, memory, max_new, history)` (usado também pelo finetune) junta memória + RAG (`rag.contexts`, `rag_chunks(block)` trechos: 1 com 256, 2 com 512, 3 com 768+) e corta o contexto para caber na janela; depois põe antes as trocas do histórico, da mais nova para a mais antiga, enquanto couberem (até `MAX_HISTORY = 5`). A busca do RAG usa `rag_queries()`: em "Faça um texto sobre planárias", procura só "planárias"; senão, a pergunta e, se ela não achar nada com confiança, o nome próprio ("Santos Dumont"). Com `max_new_tokens` > 60, o `<|end|>` é penalizado no começo (`min_answer_tokens`, `end_penalty`), para respostas mais longas. **Gatilho de resposta longa** (`LONG_TRIGGER = "Resposta longa."`, `wants_long`, `without_trigger`; também "Explique melhor", "Responda com detalhes"): fica na pergunta, mas sai da busca do RAG, da memória e do `follows_up`; com ele, o tamanho máximo sobe para `block // 4`; `/longa` acrescenta o gatilho a toda pergunta. Depois de cada resposta mostra `(N tokens na resposta, T no total)`. O histórico só entra se `follows_up(pergunta)` (com janela ≥ 1024, sempre: até 8 trocas e 500 tokens reservados antes do RAG, `history_always`). A penalidade do `<|end|>` só vale com o gatilho de resposta longa (`long_answer`). `/limpar` esquece o histórico; `--no-history` desliga. `generate()` com top-k, top-p, penalidade de repetição (só nos tokens gerados), **sem repetir** nenhuma sequência de `NO_REPEAT_N = 6` tokens dentro da resposta (1.12), `avoid_copy` nos pedidos de resumo (`wants_summary`: o token que continuaria uma cópia de `COPY_N = 4` tokens do prompt perde `COPY_PENALTY = 4`) e **cache de atenção** (`forward_cached`; passou da janela, recalcula a janela inteira como antes; saída gulosa idêntica à versão sem cache). `with_citation()` adiciona ` *Título`. Contas simples ("Quanto é 7 + 5?") são respondidas por `direct_math`, sem o modelo (1.12; também no `avaliar.py` e no app). Comandos: `/fontes`, `/rag`, `/memoria`, `sair`. `--base` = completar texto com o pré-treino. |
| `rag.py` | `python rag.py build` monta o índice FTS5 (`title, text, kind, pos`; tokenizer `unicode61 remove_diacritics 2`) a partir de wiki/textos/livros, no disco local e depois copia; `RagIndex.best()` só devolve contexto com confiança (nota ≥ 1,8, ou fonte `texto` com alguma palavra da pergunta no título); `RagIndex.contexts(pergunta, k)` tenta cada consulta de `rag_queries` e devolve até k trechos (os extras do mesmo artigo, ordenados por quantas palavras da pergunta têm). Busca (1.7): título contendo todas as palavras, ou todas as do nome próprio, + OR de palavras/radicais, 200 candidatos; `_stem` tira só plural e terminações de verbo (antes eram 5 letras: "capital" = "capítulo"); o texto `data/modern/laika.txt` (a IA se apresentando) fica fora; 1.12: também os títulos que **começam** pelas palavras (`title: ^"..."`, senão, com muitos artigos, o principal ficava fora dos 15 candidatos e "TV Pantanal" ganhava; `RAG_VERSAO = "1.12"`), penalidade de 0,5 × fração de palavras a mais no título; pontuação por cobertura, título igual (+0,6) ou título contido na pergunta com o resto no trecho (+0,4, "a cadela Laika"), penalidade de parênteses/palavras extras/acentos diferentes ("Pele" × "Pelé"), proximidade, primeiro trecho do artigo. `python rag.py search "pergunta"` para testar. No Colab, copia o índice do Drive para o disco local antes de abrir. |
| `memory.py` | Memória por expressões regulares; salva em `checkpoints/memoria.json`. Com "meu nome" (sem "é" depois) o Contexto ganha "O nome do usuário é N." e com "seu/teu nome", "O nome da assistente é Laika." (1.8; sem nome guardado, pede o nome). Desde a 1.9, o da Laika só
quando o pedido usa o nome (`NAME_USE`: frase, poema, letras, escreva, use...), não em "Qual é o seu nome?". Responde direto "qual é o meu nome", "o que você lembra de mim", "esqueça tudo" e frases incompletas ("Meu nome é", "Eu moro em", "Lembre que" → pede o resto, sem gravar nada); anotações relacionadas entram no Contexto. Não muda o prompt de perguntas normais. |
| `data_utils.py` | Tokens especiais, limpeza do Gutenberg, leitura dos arquivos de QA, exemplos sintéticos, resumo extrativo, limpeza da Wikipédia e geração de "O que é X?", as perguntas de leitura da Wikipédia (`reading_examples`), o formato de conversa (`chat_turn`, `split_conversation`, `MAX_HISTORY`, `follows_up`: a mensagem começa com "e/mas/então/também", tem "isso/ele/ela/o mesmo/continue...", uma frase como "explique melhor" ou "não entendi", ou tem até 2 palavras sem assunto e não é cumprimento, ou até 6 palavras só com palavras genéricas como mês, ano, líder, motivo, governava: `generic_follow_up`, que também desliga o RAG, senão "Mas em que mês foi?" achava o artigo "Mês") o conhecimento sem contexto (`knowledge_examples`, `KNOWLEDGE_WRAPS`, `KNOWLEDGE_ABOUT`) `social_message` (cumprimentos e despedidas, fora do RAG), `wants_summary`, `direct_math` (contas com dois números, `Decimal`, divisão com 4 casas), `homonym_article` (títulos com parêntese ou artigos de obra, navio, clube... ficam fora do conhecimento sem Contexto) e as funções do RAG: `content_words`, `personal_words` (pronomes e "laika", menos quando o assunto é a cadela, `_LAIKA_CADELA`, e sem o começo educado "Você sabe...", `_POLITE`), `wants_rag`, `request_topic` (assunto depois de "sobre", "a respeito de", "acerca de"), `question_name` (nome próprio mais longo), `rag_queries` (o assunto ou a pergunta e, depois, o nome próprio), `rag_chunks` (1 com 256, 2 com 512, 4 com 1024, 6 com 2048), `rag_question`, `fit_context`, `split_example`. 0.23.0: `about_previous` (Java: `Texto.sobreAResposta`): pergunta curta sobre o que a Laika acabou de dizer ("Está com saudades de quem?") não vai para o RAG. 0.24.0: também ficam fora pedidos de criação ("Conte uma história sobre um dragão"), de ajuste ("Pode encurtar?", "Agora deixe o final mais feliz") e frases em primeira pessoa sem pergunta ("Estou triste hoje"); Python e Java iguais em 4.253 frases. |
| `prepare_data.py` | `--carolina [taxonomias]` (Corpus Carolina v2, XML TEI de `carolina-c4ai/corpus-carolina`; padrão `dat,pub,soc,uni,wik`, sem `jud`/`leg`; pula os `wikis/pt/*`, que são a Wikipédia, e páginas de bastidores; um `carolina_*.txt` por arquivo) e `--gigaverbo N` (N tokens do `Polygl0t/gigaverbo-v2` `edu_high`, toxicidade ≤ 2, lido por grupos de linhas do parquet via HTTP com `fsspec`+`pyarrow`, um grupo de cada um dos 56 arquivos por rodada; `gigaverbo_AA_GG.txt`). Os dois separam documentos com `<|endoftext|>`, continuam de onde pararam (`.pronto`) e não entram no RAG. `--conversas-pretreino` (17/11): junta o SFT baixado e `data/qa` (.txt e .jsonl, menos `conversas_coerentes.jsonl`) em `data/conversas/conversas_NN.txt`, uma conversa por documento separada por `<|endoftext|>`, embaralhada com semente fixa. `--sft N` (1.7): N conversas do `Polygl0t/gigaverbo-v2-sft` (Apache 2.0; gerado pelo Qwen2.5 e filtrado por qualidade) para o fine-tuning, `--sft-subconjuntos "general:0.6,retrieval:0.3,summarization:0.1"` (o `summarization` desde a 1.11), nota ≥ 4, ≤ 1500 tokens, sem sistema, código, `<think>`, LaTeX, tabelas e menções a outras IAs (`converter_sft`); o `<context>` do retrieval vira `Contexto: ... Pergunta: ...`; um pedaço de cada grupo de linhas de todos os arquivos (`data/sft/sft_SUB_AA_GGG.jsonl`, como o `conversas.jsonl`), continuando de onde parou. Baixa livros pt do catálogo CSV do Gutenberg (`--max-books 500`, grava `data/books/titulos.tsv`) e artigos da Wikipédia via Hugging Face `wikimedia/wikipedia` `20231101.pt` em streaming (`--wiki 100000`; `--wiki 1000000` ou `--wiki -1` = todos, ~1,1 milhão). O download continua de onde parou: cada `wiki_NNN.txt` completo fica registrado num `.pronto` (JSON), e aumentar o número só baixa o que falta. Mostra velocidade e tempo estimado. |
| `colab.ipynb` | Célula 1 com **`NOME`** (1.9.1: só o nome do modelo no app; o zip da célula 6 leva `laika_nome.txt` com `NOME` ou, sem ele, o `PROJETO`) e **`PROJETO`** (1.9, só para um modelo novo; pasta nova sem pré-treino: a célula 1 avisa e o `finetune.py` para com uma mensagem clara) e **`PARTIR_DE`** (1.9.2: num PROJETO sem `pretrain_best.pt`, copia o pré-treino e o tokenizer de `checkpoints` com "padrão" ou de outro projeto; desde 06/12, se a pasta não existir, procura um modelo publicado pelo app no GitHub com esse nome (release, ex.: "Laika Breeze"), baixa o zip e converte o `base.bin` de volta com `tools/recuperar_do_app.py`; a célula 1 também renomeia cópias feitas à mão no Drive, "Cópia de pretrain_best.pt", "Copy of …", "pretrain_best (1).pt", e lista a pasta): vazio = `checkpoints` e `Drive/tokens` de sempre; com um nome, `checkpoints_<nome>` e `tokens_<nome>` (variáveis `CHECKPOINTS`, `TOKENS`, `SUFIXO`; o atalho `checkpoints` é refeito se o projeto mudar na mesma máquina), dados, índice e SFT compartilhados; a célula 6 grava `laika_nome.txt` no fim do zip e o copia como `laika_pacote_<nome>.zip`. 10 células: (0) ligar o app ao Colab (**só no navegador**, uma vez: login `gcloud` com os escopos do Colab CLI e grava o segredo `COLAB_ADC` no GitHub), (1) preparar/Drive (define `rodar()`, que para a célula se o comando falhar; atalhos também para `data/carolina` e `data/gigaverbo`), (2) dados + índice RAG (`ARTIGOS`: 10 mil a 1 milhão ou todos; `CAROLINA`; `GIGAVERBO` de 500 milhões a 2 bilhões de tokens; `SFT` de 100 a 500 mil conversas), (3) pré-treino (`MODO = "pular" / "continuar" / "do_zero"`, `PRESET` até `colab_100m`, `COMPILAR`; "continuar" retoma o `pretrain_last.pt`; sempre com `--tokens-backup {DRIVE}/tokens`), (4) fine-tuning (`PERGUNTAS_WIKIPEDIA` 40000, `RAG_FRACAO` 0,7, `CONHECIMENTO`, `USAR_SFT`), (5) conversar (**só no navegador**), (6) exportar para o celular (`laika_pacote.zip`: modelo e, opcionalmente, índice e textos), (7) avaliar (`avaliar.py`, `COMPARAR_COM_BACKUP`, `USAR_RAG`), (8) WhatsApp (`docs/WHATSAPP.md`: conversas anonimizadas de `Drive/LLM_Laika/whatsapp/`, `EU`, `TREINAR`, `EPOCAS`; só num PROJETO próprio; no fim manda o modelo para a aba WhatsApp do app). Os campos são formulários do Colab (`#@param`), que o app preenche. A primeira linha de cada célula é `# N) TÍTULO` (e `[só no navegador]` quando for o caso): o app e o `laika_colab.py` dependem disso. |
| `colab/laika_colab.py` | Orquestrador do **Colab CLI** (`google-colab-cli`), rodado pelo GitHub Actions: lê as células do notebook, aplica os parâmetros, liga a máquina (`colab new --gpu`, ou `--tpu v6e1/v5e1` com `V6E1`/`V5E1`; "Service Unavailable" vira "o Colab está sem X livre agora"; desde 07/12, Colab CLI 0.8.1 com `COLAB_CLI_REQUEST_TIMEOUT=420` e `COLAB_CLI_ASSIGN_RETRIES=1` no `colab.yml`, tempo esgotado vira "o Colab não respondeu ao pedido da TPU V6E1 em N minutos", e depois dele `desligar_orfas` procura por 4 min, com `colab sessions`, uma máquina nova do acelerador pedido que o Google tenha ligado mesmo assim e a desliga, sem tocar nas que já estavam ligadas antes do pedido), monta o Drive (repassando ao app o link de autorização, se vier), roda cada célula com `colab exec` (marca de fim + arquivo de estado na máquina, para sobreviver à queda da conexão; desde 26/12, sem GPU livre insiste por `ESPERAR_GPU` minutos (célula 1, padrão 30) e, se o CLI mostra "Connection was lost" e trava, é encerrado após 90 s de silêncio e, se a célula nem começou, ela é pedida de novo, até 3 vezes), baixa o zip da célula 6 e desliga a máquina. Publica o andamento na verificação "Laika no Colab" (check run) que o app lê. Só biblioteca padrão. `python colab/laika_colab.py celulas` mostra as células em JSON. |
| `colab/teste_laika_colab.py` | Testes do orquestrador com um `colab` falso (kernel Python persistente de verdade, queda de conexão, kernel que reinicia, autorização do Drive, GPU recusada, cancelamento) e uma API do GitHub falsa. `python colab/teste_laika_colab.py`. |
| `.github/workflows/publicar.yml` | (1.13) Publica um modelo pronto como release: o app (Modelos prontos → "Publicar no GitHub") dispara com o id do artefato; o runner baixa o artefato, tira o nome do `laika_nome.txt` e a descrição do `laika_info.json` que a célula 6 grava no zip (parâmetros, arquitetura, passos e tokens do pré-treino, val loss, data, projeto) e roda `gh release create` (tag `laika-<data>`, limite de 2 GB por arquivo). Em **Versões e backups → Publicar** (0.13.1), o próprio app exporta a versão (sem o índice completo), cria o release pela API (`GitHub.criarRelease`, `enviarArquivo` para uploads.github.com; apaga o release se o envio falhar) com o nome da versão e a descrição de `Motor.notasDaVersao`; o token precisa de Contents: leitura e escrita. Desde a 0.13.1 o app usa a numeração alpha (`versionName "0.13.1-alpha"`, versionCode 17). |
| `.github/workflows/unidades.yml` | (0.14.0) Consulta o saldo de unidades de computação do Colab (`colab --auth=adc usage`, sem ligar máquina) e escreve `LAIKA_UNIDADES saldo=X taxa=Y` (ou `erro=...`) no registro, montado em duas partes para não casar com o script que o GitHub mostra. O app (Treinar) dispara, espera e lê com `GitHub.pedirUnidades`/`acharUnidades`/`lerUnidades`; consulta sozinho a cada 2 h. |
| `.github/workflows/colab.yml` | Workflow disparado pelo app (`workflow_dispatch`: `celulas`, `gpu`, `parametros` em JSON, `pedido`). Uma execução por vez (`concurrency`), limite de 355 min, guarda o zip como artefato `laika_pacote` (14 dias) e sempre roda `colab stop` no fim. `sinal.yml`: o app avisa "Drive autorizado" disparando-o com `run-name = drive-ok-<id>`. |
| `acelerador.py` | (06/12) Escolhe `cuda`, `tpu` ou `cpu` para o `train.py` e o `finetune.py`. **TPU v6e-1/v5e-1** pelo **TorchTPU** (`torch_tpu`, o substituto do PyTorch/XLA: registra o dispositivo "tpu" no próprio torch, modo eager, bf16 nativo, sem GradScaler); a célula 1 instala o pacote quando a máquina é TPU e para se a TPU não aparecer. Checkpoints salvos com os tensores no processador (`salvar`), abertos no processador (`map_location`). Na TPU: sem `--compile`; o `finetune.py` arredonda os lotes (comprimento em múltiplos de 128, linhas em múltiplos de 4, enchimento com -100) para não compilar um formato novo a cada lote, e as respostas de teste saem de uma cópia do modelo no processador (a geração token a token mudaria o formato a cada passo). `avaliar.py` e `tools/avaliar_whatsapp.py` continuam em GPU ou processador. **Não testado numa TPU de verdade** (o TorchTPU documenta só VMs de TPU do Google Cloud, não o Colab). No app, "TPU v6e-1" e "TPU v5e-1" na escolha da GPU (0.18.2); o campo TPU que a célula 1 teve entre a 0.18.2 e a 0.22.0 foi retirado (25/12): a TPU se escolhe no mesmo lugar da GPU. |
| `avaliar.py` | Avaliação fixa (1.7): perplexidade em `data/avaliacao/textos.txt` (nunca entra no treino), 125 perguntas de `data/avaliacao/perguntas.jsonl` por categoria (identidade, conversa, acontecimentos, nomes, fatos sem e com RAG, leitura, "não sei", seguimento, resposta longa, contas, sim ou não, datas, generalização, pedidos) com as palavras esperadas (`esperado`: grupos de alternativas, todos precisam aparecer; `proibido`, `min_palavras`, `contexto`, `historico`, `rag`), geração sem sorteio (`top_k=1`), e a busca do RAG (`data/avaliacao/rag.jsonl`: pergunta → título esperado ou `null`; acerto, sem contexto, errado). `--comparar backup` compara com o backup mais recente e lista as perguntas que mudaram. Grava `checkpoints/avaliacao/avaliacao_<data>.json`. |
| `kaggle/`, `docs/KAGGLE.md` | (12/12) **Treino no Kaggle**, porque o Colab só liga a T4 (lição 48): `dados.ipynb` (sem acelerador: `prepare_data.py` + `train.py --so-tokenizar`, ~6,5 bilhões de tokens em `/kaggle/working/dados_500m`) e `treino_tpu.ipynb` (TPU v5e-8 com os 8 chips via `torchrun` + TorchTPU, ou 2× T4; `MODO` teste/do_zero/continuar, `HORAS`, `MICRO_LOTE`; o ponto de retomada vem do Output da versão anterior adicionado como Input). Opções na primeira célula (o Kaggle não mostra `#@param`). `train.py`: `--so-tokenizar`, `--tokens-prontos`, `--horas` e vários processos (`DistributedDataParallel`: `tpu_dist`/`nccl`/`gloo`, acumulação dividida entre os processos, só o processo 0 grava, validação e parada pela média). Preset `colab_500m` (1280 dim, 24 camadas, 20 cabeças, RoPE, 2048, vocabulário 24 mil, 502,9M; lote de 512 mil tokens, 12.400 passos ≈ 6,5 bilhões). Testado em CPU com 2 processos; **não testado numa TPU nem em GPUs**. Desde 29/12 (a 1ª execução na TPU falhou em 3 min depois de 55 h de fila: o `torch_tpu` 0.3.0 não importa com o PyTorch 2.16), o notebook só baixa o repositório e roda `kaggle/rodar_tpu.py` (correções valem para execuções na fila): fixa `torch==2.15.*`, confere a TPU, teste rápido com um modelo pequeno (salvar, parar, continuar), depois o treino, com nova tentativa de lote menor, vigia de 90 min sem saída, ponto de retomada também a cada hora e `MODO=auto`. No `train.py`, **todos** os processos trazem os pesos da TPU antes de o 0 gravar (um só lendo trava a malha) e só o 0 confere/copia o tokenizer (corrida achada com 8 processos). |
| `docs/SUGESTOES.md` | Ideias de melhoria da LLM que **não** estão no plano da seção 9 (arquitetura, dados, fine-tuning, celular, processo). |
| `docs/TREINO_100M.md` | Todas as configurações do treino de 100M (dados, células, lote, passos, lr, tempo, unidades, espaço no Drive, ordem). |
| `tools/whatsapp.py`, `tools/avaliar_whatsapp.py` | (03/12/2026) **Sugestões de mensagem no WhatsApp**, passo 1 de `docs/WHATSAPP.md`: o conversor lê exportações do WhatsApp (.txt/.zip, Android/iPhone, pt/en, ou já anonimizadas sem data: `Nome: mensagem`, linha em branco entre papos, `analisar_sem_data`), mascara telefones, e-mails, CPFs e links, tira apagadas e avisos do sistema e grava exemplos `[[prompt, mensagem]]` (prompt de `data_utils.whatsapp_prompt`: conversa, mensagens anteriores, "Próxima mensagem: <pessoa>"; todas as pessoas viram alvo); o fim de cada conversa fica para teste. A avaliação mede próxima palavra, 3 palavras e resto da mensagem com 0/1/3 palavras digitadas. **Na tela, só números** (o registro do Colab pelo app é público); nomes e exemplos ficam em arquivos no Drive; `data/whatsapp/` no `.gitignore`. `tools/teste_whatsapp.py`. Passo 2 (04/12): célula **8) WHATSAPP** do `colab.ipynb` (PROJETO próprio com `PARTIR_DE` = o 50M; conversor + `finetune.py --sem-amostras` + avaliação; grava `checkpoints/NAO_PUBLICAR`, e a célula 6 se recusa a exportar). **Passo 3 (07/12, app 0.20.0-alpha): aba WhatsApp** (menu ⋮ → WhatsApp, `WhatsappActivity` + `core/Whatsapp`): conversa digitada no app, quem escreve, 3 palavras e a mensagem inteira sugeridas; o modelo vem da célula 8 (`TREINAR` desmarcado só exporta; `tools/exportar_whatsapp.py`, zip com `laika_whatsapp.json` primeiro) pelo Modelos prontos e fica em `files/whatsapp/modelo`, fora das versões; o `publicar.yml` recusa esse zip. **Teclado unificado (07/12, 0.20.1)**: o prompt termina em "Próxima mensagem:" sem o nome (o modelo prevê a próxima mensagem da conversa, de quem for; `--com-nome` volta ao antigo; `nome_no_prompt` no zip diz ao app qual formato usar) e a avaliação mede também "entre as 3". Detalhes em `docs/WHATSAPP.md`. |
| `tools/benchmark.py`, `tools/contaminacao.py` | (26/12) Célula **9**: **CALAME-PT**, **LAMBADA-PT**, **ARC-PT** e **HellaSwag-PT** com os critérios dos scripts do Tucano (os das tabelas do Tucano e do TeenyTinyLlama): última palavra = primeira palavra gerada (10 tokens), sem . , ? !, com maiúsculas; ARC 25-shot no teste, HellaSwag na validação com 0 e 10 exemplos (a tabela diz 10, o código deles usa 0), acc_norm, semente 42. PROJETOS = PROJETO do Drive ou nome de release. `contaminacao.py` procura trechos dos testes nos dados de treino do Drive. Testado em CPU. |
| `tools/recuperar_do_app.py` | (06/12) Caminho de volta do `android/exportar_modelo.py`: de um backup do app (.zip de Versões e backups ou de um release) tira o `base.bin` (ou `--modelo chat`) e o `tokenizer.txt` e grava `pretrain_best.pt` (float16 → float32; `dropout` do preset com as mesmas medidas) e `tokenizer.json` (mesmos tokens que o original, conferido ida e volta). Usado pela célula 1 (`PARTIR_DE` = nome do release). |
| `tools/gerar_pergeresp.py` | **Gera** `data/qa/pergeresp.txt`, `identidade.txt`, `leitura.txt`, `conversas.jsonl` (`conversas()`: capitais e temas em sequência, "E X?", "Do que estávamos falando?", nome lembrado, "Pode repetir?") e `data/modern/simples_*.txt` a partir das tabelas em `tools/dados_extra*.py`, `tools/leitura.py`, `tools/textos_simples*.py` e `tools/genericas_*.py`. |
| `tools/longas1..7.py`, `porque1..4.py`, `simnao*.py` | **Respostas longas** (176 textos de 2 parágrafos, ~100–150 palavras, até 252 tokens com o tokenizer de 8 mil: explicações, passo a passo, comparações e histórias; `(assunto ou None, pergunta, texto)`, com 2–3 formas de pedir), **"por quê"** (~250, com outra forma de perguntar cada) e **sim ou não** (~300 à mão + `ANIMAIS`, `PLANETAS` e as tabelas de capitais, estados, línguas e livros, com uma pergunta certa e uma errada; primos, pares, tabuada, contas). `gerar_pergeresp.longas_sections` e `contas_explicadas` (150 contas com o passo a passo). |
| `tools/pessoas1..3.py`, `eventos.py`, `conceitos1..2.py` | **Pessoas** (138: `(nome, "m"/"f"/"p", nascimento, morte, quem foi, o que fez)`; Brasil, ciência, exploração, história, artes), **acontecimentos** (102: `(nome, dia, mês, ano, o que aconteceu, mais)`) e **conceitos** (87: `(assunto, curta, longa)`: pedra, rocha, água, minerais, vida, física, espaço; de propósito **sem madeira e areia**, que o usuário quer perguntar depois para ver se a Laika generaliza). `gerar_pergeresp.pessoas_sections`, `datas_sections` (datas em algarismos e por extenso com `ano_extenso`/`data_extenso`, séculos com `romano`, anos e algarismos romanos), `conceitos_sections`, `gatilho_sections` (o gatilho nos temas e nas respostas longas) e `novas_conversas` ("Quem foi X?" → "E o que ele fez?", "O que é X?" → "Explique melhor."). |
| `tools/eventos2.py` | (1.8) Para 96 acontecimentos de `eventos.py`: `(quem fez, por que aconteceu, pergunta do líder ou None, resposta)`. `gerar_pergeresp.detalhes_sections` ("Quem liderou X?", "Por que aconteceu X?", "Quem era o rei de Portugal quando...", "O que foi X e por que aconteceu?", "O que aconteceu na X, quando?", "Em que mês foi X?", "X foi em que mês?") e `detalhes_conversas` (→ "Mas quando?", "Mas quem fez isso?", "Mas em que mês foi?" → "E o dia?", "Quem governava na época?"). `nomes_sections`/`nomes_conversas`: pedidos com o nome do usuário no Contexto, o nome da Laika e "Faça uma frase com o nome dele" depois de "Quem foi X?" ou "Meu irmão se chama Pedro". |
| `tools/identidade4.py` | (1.9) Mais identidade: ~30 formas de perguntar o nome, ~30 de "quem é você", ~55 negações de personagem ("Você é o rei do Reino Unido?", "Você é Napoleão?"), "Você tem um reino?", quem a fez, do zero, o nome; `DEPOIS_DO_ASSUNTO` vira conversas depois de perguntas sobre reis e pessoas (`gerar_pergeresp.identidade_conversas`). |
| `tools/resumos1..7.py` | (1.11) **Resumos escritos à mão**: `resumos1..3` resumem os 176 textos de `longas*.py` (pergunta → uma frase, duas frases, três tópicos); `resumos4..7` têm 160 textos novos de 80 a 140 palavras (notícias de bairro, cartas, avisos, e-mails, relatos, opiniões, resenhas, fábulas, histórias, explicações), com os mesmos três resumos. Os resumos dizem a ideia com outras palavras (mediana de 7% das sequências de 4 palavras iguais ao texto). `gerar_pergeresp.resumos_sections` monta 1008 exemplos com `PEDIDOS_RESUMO_UMA`, `_CURTO` e `_TOPICOS` ("Resuma em uma frase:", "Resuma o texto:", "Resuma em tópicos:", "Qual é a ideia principal...", texto antes do pedido...). |
| `tools/biografias.py`, `tools/titulos.py` | (1.12) **Biografias inventadas** (1.200 pessoas: onde e quando nasceu, profissão, idiomas, estudos, casamento, filhos, prêmios, obras, times, instrumentos, onde mora; vivas no presente, mortas no passado) como Contexto e ~6 perguntas por pessoa com a resposta completa ("X falava quatro idiomas: português, inglês, francês e alemão."), uma pergunta dupla e, a cada 8, uma "não sei": `data/qa/biografias.txt` (7.350). Inventadas de propósito: sem Contexto não viram "conhecimento". **Títulos de chat**: `TITULOS` (167 pedidos do dia a dia, mensagens longas, perguntas duplas e sobre pessoas) e `TEMAS_RESUMOS` (o assunto de cada texto de `resumos4..7`, para "Resuma: <texto>" → "Resumo: <assunto>"); `titulos_sections` junta também os textos longos, 400 perguntas de biografias ("Idiomas de X") e pessoas. |
| `tools/genericas_*.py` | Perguntas **genéricas** (3333 exemplos). `genericas_temas1..5`: ~460 assuntos `(assunto com artigo, resposta curta, parágrafo)`, de onde saem "O que é X?", "Faça um texto sobre X." (e outras 11 formas), texto curto, "E X?", "Você sabe algo sobre X?", "Resuma em uma frase: <parágrafo>" e leitura com Contexto. `genericas_perguntas1..3` e `genericas_extra`: por quê, como fazer, o que fazer, diferenças, para que serve, como funciona, verdade ou mito, listas, pessoas, datas, opiniões (neutras em política e religião), conversa livre, curiosidades. `genericas_conversa`: mensagens incompletas, pedidos que dependem da mensagem anterior ("Por quê?", "Continue.": a Laika vê uma mensagem por vez e pergunta o assunto), identidade (vai para `identidade.txt`), limites, apoio (CVV 188, SAMU 192, 180, Disque 100) e escrita (poemas, histórias, mensagens). O gerador pula perguntas que já existem (mesmo texto, sem pontuação) e cria variações ("Me ensine a...", "Verdade ou mito:"...). |
| `android/` | **App Android** (APK) que roda a Laika no celular, sem PyTorch: o transformer com KV cache, o tokenizer, o RAG e a memória reescritos em Java (`android/core`), conferidos contra o Python por `core/referencias.py` + `gradle :core:test`. Também liga as células do Colab pela tela **Treinar** (`ColabActivity`, seção 6c) e importa o `laika_pacote.zip`. `exportar_modelo.py` converte os checkpoints (pesos em float16) para `app/src/main/assets/` (fora do Git). Ver seção 6b e `android/LEIA-ME.md`. |
| `hp50g/` | (06/11/2026) Projeto separado: **mini-LLM para a HP 50g** (~1,2M de parâmetros, int4/int8, diálogos curtos, C/HPGCC no ARM). `configs.py`, `modelo.py` (RMSNorm, RoPE, multi-query, SwiGLU/ReLU², QAT com STE), `preparar.py` (diálogos da Laika + SFT curto + frases simples, BPE de bytes 1024), `treino.py` (WSD, QAT na queda, retomada exata, destilação), `simulador.py` (ponto fixo só com inteiros, `hplm.bin`, `vocab.bin`, relatório), `hp50g.ipynb` e `teste_hp50g.py`. Ver `hp50g/LEIA-ME.md`. Não usa nada da Laika além dos dados. **16/11: Laika MoE** (variante `MoE`: 9,7M no total, 2,5M ativos, 8 especialistas top-1 + 1 compartilhado, roteador int8; `hplm.bin` versão 2 com os especialistas no fim; `vetores_teste.json` para conferir o C; perguntas normalizadas como no teclado da 50g; perda só nas respostas na queda; `denso_2.5M` de comparação; dados em `hp50g/dados_moe` com o tokenizador antigo). |
| `windows/` | Scripts do pacote para Windows (`instalar.bat`, `conversar.bat`, `completar_texto.bat`, `instalar_indice.bat`, `rodar.py`, `LEIA-ME.txt`). Ver seção 6. |

**Títulos de chat (26/12)**: o título diz o assunto **e** o que a pessoa quer, em 2 a 5 palavras ("Localização do
Ceará", "Pedido de aumento"; cumprimento = "Saudação"). Além de `titulos_sections`, há 3.832 exemplos em
`data/qa/titulos_novos.jsonl`. O `finetune.py` separa os títulos (e os `data/qa/titulos*.jsonl`): sem Contexto do RAG
e sem histórico, como o app pede.

## 4. Formatos

- Tokens especiais: `[PAD] [UNK] <|user|> <|assistant|> <|end|> <|endoftext|>`.
- Pesos do app: `LAIKA001` (posições aprendidas) ou `LAIKA002` (RoPE: sem `pos_emb`, cabeçalho com o theta em float32);
  o `exportar_modelo.py` e o `ConversorPt` geram os mesmos bytes.
- `data/carolina/*.txt` e `data/gigaverbo/*.txt`: documentos separados por uma linha `<|endoftext|>` (o tokenizer lê
  como o token de fim de texto).
- Exemplo de chat: `<|user|> pergunta <|assistant|> resposta <|end|>`. Nos arquivos `.txt`:
  `<|user|> pergunta` (quebra de linha) `<|assistant|> resposta <|end|>`, linha em branco entre exemplos;
  linhas com `#` antes do `<|user|>` são comentários. A resposta pode ter quebras de linha (poemas, diálogos);
  o que separa os exemplos é o `<|end|>`.
- Com contexto (RAG e `leitura.txt`): a pergunta vira `Contexto: <trecho>\nPergunta: <pergunta>`
  (`data_utils.rag_question`); com vários trechos, eles vão juntos (separados por espaço) no mesmo Contexto.
  Chat e fine-tuning precisam usar exatamente o mesmo formato.
- Conversa com histórico (memória de IA): as trocas anteriores vêm antes, separadas por espaço:
  `<|user|> q1 <|assistant|> r1 <|end|> <|user|> q2 <|assistant|>`. O contexto do RAG e a memória só entram na
  última pergunta. `data/qa/conversas.jsonl`: uma conversa por linha, lista de `[pergunta, resposta]`.
- Arquivos da Wikipédia (`data/wiki/wiki_NNN.txt`): blocos separados por linha em branco; um bloco curto
  sem pontuação final é o título do artigo, os seguintes são parágrafos.
- `data/modern/*.txt`: primeira linha = título, depois parágrafos.
- **Não edite `data/qa/pergeresp.txt` à mão**: ele é sobrescrito pelo gerador. Edite as tabelas em
  `tools/` e rode `python tools/gerar_pergeresp.py`, ou crie outro `.txt` em `data/qa/`.

## 5. Comandos

```bash
# Local (CPU), teste rápido
pip install torch "tokenizers<1" numpy
python prepare_data.py --max-books 20 --wiki 2000
python train.py --preset tiny
python rag.py build
python finetune.py --epochs 1
python chat.py

# Regenerar exemplos escritos
python tools/gerar_pergeresp.py

# Modelo de 100M (A100): ver docs/TREINO_100M.md
python prepare_data.py --max-books 500 --wiki -1 --carolina --gigaverbo 1.5e9
python train.py --preset colab_100m --compile --tokens-backup /content/drive/MyDrive/LLM_Laika/tokens

# Modelo de 50M (Colab): muitos dados e tokenizer novo
python prepare_data.py --wiki 1000000        # ou --wiki -1 (todos); se cair, rode de novo que continua
python train.py --preset colab_50m           # parou no limite de tempo? repita com --resume

# Orquestrador do Colab CLI (usado pelo GitHub Actions; os testes usam um CLI falso)
python colab/laika_colab.py celulas
python colab/teste_laika_colab.py
```

Opções úteis: `finetune.py --epochs 4 --max-qa-repeat 3 --patience 3 --qa-share 0.25 --rag-share 0.5 --no-rag`;
`train.py --preset colab --resume --max-steps N`; `chat.py --no-rag --no-memory --temperature 0.7`.

No Colab, as pastas `data/books`, `data/wiki`, `data/qa_auto`, `data/rag` e `checkpoints` são **atalhos
para o Drive** (`/content/drive/MyDrive/LLM_Laika/...`), criados pela célula 1.

## 6. Pacote para Windows (`LaikaLocal`)

Montagem: pasta com `chat.py model.py data_utils.py rag.py memory.py` + tudo de `windows/` na raiz +
`checkpoints/{finetuned.pt, pretrain_best.pt, tokenizer.json}` + `data/modern/*.txt` + opcionalmente
`data/rag/laika_rag.db`. O `instalar.bat` cria `.venv` e instala o torch de CPU
(`--index-url https://download.pytorch.org/whl/cpu`), `tokenizers` e `numpy`. O `rodar.py` confere os
arquivos, verifica se o SQLite tem FTS5, procura o índice (em `data/rag`, na raiz ou em `Downloads`,
aceitando `laika_rag (1).db`) e, se não achar, monta um índice pequeno com `data/modern`.
Os `.bat` são ASCII com CRLF. Nada disso foi testado num Windows real.

## 6b. App Android (`android/`)

- `core/` (Java puro, roda no Android e no PC): `Modelo` (TinyLLM + KV cache + threads), `Tokenizador`
  (BPE byte-level), `Laika` (`build_prompt`/`generate`), `IndiceRag` (FTS5, mesma pontuação do `rag.py`),
  `Memoria` (mesmo `memoria.json`), `Texto` (`content_words`, `wants_rag`, `fit_context`; na 1.12 `mensagemSocial`, `querResumo`, `contaDireta`, e `Laika.Opcoes.evitarCopia`/`SEM_REPETIR_N` iguais ao `generate`, conferidos por `geracao.jsonl`). Os testes aceitam `LAIKA_ASSETS=<pasta>` para não sobrescrever os assets do APK.
  **Qualquer mudança no formato do prompt, no `rag.py`, no `memory.py` ou no `model.py` precisa ser
  repetida aqui**; rode `python android/core/referencias.py --checkpoints checkpoints` e `./gradlew :core:test`.
- `app/`: telas de chat, versões e Colab (Views, sem Compose), `Motor` com uma thread de fundo. SQLite próprio
  (`androidx.sqlite:sqlite-bundled`, tem FTS5). O índice pequeno (`laika_rag_mini.db`) vai no APK; o
  `laika_rag.db` completo é importado pelo menu (não cabe no APK). minSdk 26, targetSdk 35.
- `Modelo` lê `LAIKA001` e `LAIKA002` (RoPE: tabelas cos/sin em float32 como o `rope_tables`); acima de 60M de
  parâmetros (`LIMITE_COMPACTO`) guarda as matrizes em float16 (`short[]` + tabela de 65536 floats, mesma soma, logits
  idênticos) e o `Cache` cresce dobrando até o `block` (2048 × 12 camadas reservado de uma vez seriam ~150 MB).
  `RopeTest` confere com um checkpoint `tiny_rope` (`referencias.py --rope <pt>`). O limite da barrinha de tamanho
  depende da janela (`Motor.tamanhoMaximo`: 120 / 200 / 400).
- Conversa no processador (com 7M parâmetros é mais rápido, ~5 ms/token no PC). O de 50M foi conferido no PC
  (logits iguais ao PyTorch, diferença 1,6e-6; ~35–40 ms/token; ~260 MB de memória com pesos em float32). O `Motor`
  mantém um modelo grande por vez (`grande()`: > 20 M de parâmetros nas camadas): ao trocar entre conversar e
  completar texto, libera o outro, e avisa se faltar memória. A importação pede espaço livre de ~1,3× o zip.
- **Versões e backups** (`core/Armazem`): versão = modelos + tokenizer + índice + memória + conversa; arquivos
  grandes em `blobs/`, compartilhados entre backups. `ConversorPt` lê os `.pt` (pickle mínimo) no celular, com
  saída idêntica ao `exportar_modelo.py` (que agora grava um rodapé `INFO` com val loss, step e se é de chat).
- **Chats (1.10)** (`core/Chats`, `ListaChats`): como nos assistentes de conversa, cada chat tem a sua conversa e a sua
  memória (`laika/chats/<id>/chat.json`, `conversa.json`, `memoria.json`; `atual.txt` = o aberto), sem depender do
  modelo. Painel pela esquerda (botão ☰): "Novo chat", a lista e os arquivados; segurar renomeia, arquiva ou apaga.
  Depois da primeira resposta, a IA dá o título (`Texto.PEDIDO_TITULO` + a 1ª mensagem, guloso, até 16 tokens;
  `Texto.limparTitulo` usa o começo da mensagem se vier vazio ou estranho; o fine-tuning tem exemplos com a mesma
  frase, `gerar_pergeresp.titulos_sections`); renomear fixa o título (`tituloManual`). Na primeira vez, a conversa
  e a memória de cada versão viram um chat ("Conversa de <modelo>", sem repetir as iguais; `chats/migrado`).
  Trocar de modelo não pergunta mais nada: se o modelo em uso não está em nenhum backup (mesmos arquivos,
  `Armazem.backupComMesmosArquivos`), ele é guardado antes. O seletor mostra o modelo em uso uma vez só (sem o backup
  igual), pelo **apelido** (`Versao.apelido`, `Armazem.apelidar`, vale para as versões com os mesmos arquivos; segurar
  o cartão ou "Apelido" em Versões e backups) com o nome oficial menor embaixo, sem os detalhes (que ficam em
  Versões e backups). O botão **+** do campo (`MaisOpcoes`) tem resposta longa, completar texto e memória de IA (fica
  azul com resposta longa ou completar ligados); o menu ⋮ deixou "Opções" (fontes, RAG, memória do usuário) embaixo,
  logo acima de "Limpar conversa". A tela Treinar não mostra mais as descrições das células: segurar o nome abre a
  explicação (os comentários da célula). 1.10.1: o + não mexe no teclado (`PopupWindow` sem foco); o painel de chats
  é mais fino (até 280 dp) e fecha arrastando para a esquerda (`ListaChats.Arrastavel`); cada resposta guarda o modelo
  que a gerou (`r` = arquivo do chat, `m` = nome, no `conversa.json`) e, onde o modelo muda (ou no fim, se o modelo
  em uso é outro), aparece a linha discreta "*modelo X usado" com o apelido (`Motor.marcarModelos`, calculada, não
  salva), no lugar do antigo aviso "Usando o modelo X".
- **Backups (1.9)**: a versão em uso guarda `origem` (o backup de onde veio, apagado quando os arquivos mudam). Um pacote com
  `laika_nome.txt` (PROJETO) vira um backup com esse nome (`backupComTrocas`: arquivos da versão em uso + os novos, a
  memória do usuário, sem conversa; nome repetido ganha a data), sem trocar a versão em uso, e o app oferece "Usar agora".
  A tela Treinar mostra o `PROJETO` da célula 1 (o `RAMO` continua vindo do GitHub).
- **Zip único** (`core/Pacote`): o `laika_pacote.zip` da célula 6 (ou o artefato baixado pela tela Colab, ou o
  `laika_dados.zip` antigo) é lido direto do fluxo; `Pacote.tipo()` olha só a primeira entrada (backup do app,
  checkpoint do PyTorch ou pacote). Modelos, tokenizer, índice e memória viram entradas do `Importador`
  (reconhecidas pelo conteúdo); os textos de `books/`, `wiki/` e `modern/` vão para um `Corpus` temporário e o
  celular monta o índice (`core/dados/ConstrutorIndice`, igual ao `rag.py build`, mais os `data/modern` que vão
  no APK). Tudo vira uma versão nova; a anterior vai para os backups. Importações longas rodam no
  `TrabalhoService` (primeiro plano, `dataSync`) e podem ser canceladas.
- **Grupos de modelos (0.23.0)** (`core/Grupos`, `grupos.json`): o `SeletorModelos` mostra os modelos na ordem escolhida e os grupos como um cartão (nome e versão atual) que abre as versões; "Organizar" tem ▲▼ para grupos, modelos e versões, "Agrupar", "Tirar", renomear e desfazer. Agrupar não mexe nos modelos.
- **Tela de conversa (1.4)**: o chip do topo (nome da versão) abre o `SeletorModelos` (painel que sobe do rodapé com
  a versão em uso e os backups; um toque troca). O menu ⋮ é o `MenuOpcoes` (`PopupWindow`): grupo "Opções" que
  abre e fecha com as caixinhas (fontes, RAG, memória do usuário, **memória de IA** = pref `historico`, **respostas longas** = pref `longas` (1.6:
  `Motor` acrescenta `Texto.GATILHO_LONGO` e usa o `tamanhoMaximo()`), modo completar),
  barrinhas de **Temperatura** (nome desde a 1.9; antes "Criatividade"; 0,10–1,50, passo 0,01, com − e +) e tamanho (16–120 tokens), e os itens memória, versões,
  **Treinar** e limpar. Sem leitura em voz alta, sem "Sobre" e sem compartilhar a conversa. O teclado não abre ao
  entrar (`stateHidden`). Pontinhos de "digitando", a tela só acompanha a resposta se estiver no fim (botão ↓).
  As ações da bolha (tocar ou segurar) são o `AcoesBolha`: barra flutuante com ícones acima da bolha (Copiar; Editar
  nas do usuário; Trecho lido e Gerar outra nas da Laika), sem compartilhar nem selecionar texto (1.5).
  Cada bolha mostra os tokens (pergunta: os dela; resposta: tempo, tokens/s, tokens da resposta e o total com o prompt, `Opcoes.tokensPrompt`). O `Motor.historicoAte()` monta as trocas (pula avisos, erros, respostas interrompidas e o modo completar, que fica
  marcado na conversa salva como `"x"`); "Gerar outra resposta" usa o histórico de antes da pergunta.
- **0.14.0-alpha**: o `Motor` tem duas filas: `fundo` (trocar modelo, importar, gerar) e `lado` (`emParalelo`: publicar,
  exportar, salvar zip do Colab), que não trava o chat; uma tarefa por fila, pedir outra mostra "Espere terminar"
  (`textoTarefas`/`progressoTarefas` juntam as duas no painel e na notificação). `carregarVersao` reaproveita o tokenizer
  e o índice abertos se a referência é a mesma e guarda a contagem de trechos em prefs (`trechos_<ref>`);
  `preaquecerModelos` (ao abrir o seletor) lê os bins de até 3 backups para o cache do sistema. Diálogos com o tema
  `Laika.Dialogo` (`android:alertDialogTheme`), barra de rolagem `barra_rolagem`. `ListaChats` é uma janela de tela
  inteira com o painel arrastável; `MainActivity.dispatchTouchEvent` abre a gaveta arrastando para a direita de qualquer
  ponto. Mensagens: sem tokens/s; `marcarModelos` põe o nome do modelo **antes** da resposta quando ele muda (a primeira
  do chat também), já ao enviar. `Mensagem.versoes`/`versao` (chaves `v` e `i` no `conversa.json`): "Gerar outra" guarda
  as respostas anteriores e as setas ‹ › da bolha (`Motor.mostrarVersao`) trocam; o histórico usa a que está na tela.
  `TesteActivity` (menu ⋮ → Testar respostas, `Motor.testar`: fora da conversa, sem histórico e sem `memoria.tratar`,
  que gravaria na memória): N respostas por pergunta, veredito + nota 0–5 + comentário, relatório e exportação .md/.csv;
  fica em `files/teste.json` até "Excluir". 0.24.0: **PQ-Bench** na mesma tela (`core/PqBench`, itens em `core/src/main/resources/pqbench.tsv`, que **não podem entrar no treino**; mesma conta do `avaliar.py` do pacote do usuário, nota e níveis conferidos iguais com a Laika original; só o IC usa outro sorteio; resultados em `files/pqbench.json`). O adaptador Python do pacote usa ReLU nos `LAIKA001`, mas a Tiny e a Breeze são GELU. 0.14.1: a tela mostra o modelo em uso com "Trocar" (o `SeletorModelos` do chat),
  tem "Respostas rápidas" (`Motor.testar(..., rapidas, ...)`: até 2 trechos) e o relatório começa reduzido (uma linha;
  tocar estende, com uma linha por pergunta, Exportar, Renomear e Excluir). Os botões das linhas centralizadas têm
  margem igual em cima e embaixo (só a de cima empurrava o botão para fora e ele aparecia cortado).
- **O treino no celular (GPU) foi retirado** na versão 1.2 do app, a pedido do usuário; o treino fica no Colab,
  ligado pela tela Colab. O que sobrou dele é só a montagem do índice a partir de textos.
- Testes do núcleo: `ComparaComPythonTest`, `VersoesTest`, `PacoteTest`, `dados/IndiceTest` (índice igual ao do
  `rag.py`), `colab/ColabTest` (leitor do notebook igual ao do `laika_colab.py` e o cliente do GitHub contra um
  servidor falso). Com os checkpoints: `LAIKA_CHECKPOINTS=<pasta> LAIKA_LIVROS=<pasta com um livro> ./gradlew :core:test`.
- Só o modelo em `model.py` (posições aprendidas, GELU exato, pesos compartilhados) é suportado; RoPE
  (Fase 2) exige mudar `Modelo.java` e o formato do `exportar_modelo.py`.

## 6c. Colab pelo app (Colab CLI, sem deixar o Colab aberto)

```
app (tela Colab) --API do GitHub--> workflow colab.yml (runner Linux) --Colab CLI--> máquina do Colab (GPU + Drive)
       ^   verificação "Laika no Colab" (andamento, link do Drive, últimas linhas)  |
       '--- artefato laika_pacote (zip da célula 6) <-------------------------------'
```

- O Colab CLI (`pip install google-colab-cli`, Python ≥ 3.12, Linux/macOS) não roda no Android; por isso o
  runner do GitHub Actions faz a ponte. A permissão do Google vem do segredo `COLAB_ADC` (credencial ADC do
  `gcloud` com os escopos `openid`, `cloud-platform`, `userinfo.email` e `colaboratory`), gravado pela célula 0.
- `core/colab/Caderno` lê as células como o `laika_colab.py` (o teste compara os dois); `core/colab/GitHub` é o
  cliente REST (disparo com `return_run_details`, procura pelo código do pedido no `run-name` como reserva,
  verificação, cancelar, `sinal.yml`, artefatos com redirecionamento sem o token).
- No app: `ColabActivity` (tela **Treinar**: configuração, células com os campos `#@param`, atalhos, GPU, execuções com o andamento
  ao vivo, autorização do Drive, cancelar, registro, "Modelos prontos"; sem atalhos desde a 0.24.0: o usuário pediu para tirar), `Colab` (token em `noBackupFilesDir`,
  execuções acompanhadas), `ColabService` (0.22.0: serviço em primeiro plano `specialUse` que consulta a cada 1 min
  enquanto há execução pedida, com notificação fixa do andamento; ao rodar, o app pede para sair da economia de
  bateria), `ColabJob` (JobScheduler persistente, reserva: religa o serviço depois de reiniciar o celular) e `ColabReceiver`
  (botão "Já autorizei" da notificação).
- Antes de funcionar: o branch com `.github/workflows/` precisa estar no `main` (o `workflow_dispatch` só
  aparece para workflows do branch principal); token fine-grained com Actions (leitura e escrita), Secrets
  (leitura e escrita) e Contents (leitura); rodar a célula 0 no navegador uma vez.
- O repositório é público: os registros do Actions, a verificação e os artefatos também são. O orquestrador
  tira e-mails e tokens do que publica e não imprime o link de autorização no registro (só na verificação).
- **Não testado com o Colab de verdade** (o ambiente de desenvolvimento não tem a conta Google): só com o CLI
  falso e a API falsa. Na primeira vez, acompanhe pela tela Colab e pelo registro do Actions.

## 7. Decisões e lições (não desfazer sem motivo)

1. **O chat decodifica só os tokens gerados.** O `decode` remove tokens especiais, então dividir o texto por `<|assistant|>` não funcionava e a pergunta aparecia repetida na resposta.
2. **Loss só na resposta** no fine-tuning (pergunta com label -100).
3. **O fine-tuning decorava o pergeresp** (78 exemplos, treino 0,12 × validação 2,78) e respondia tudo com ele. Solução: misturar sintéticos dos livros, replay e limitar a fração e as repetições dos exemplos escritos.
4. **O modelo de 14M decorava 4M tokens** (treino 3,0 × validação 4,9) → preset de 7M com dropout 0,2.
5. **Validação de cada arquivo**, não só do último (antes media um livro só).
6. **Memória do usuário fora do modelo** (JSON): vale entre conversas e não gasta a janela. O histórico da conversa (memória de IA, item 13) entra no prompt desde a 1.4.
7. **RAG conservador**: contexto errado atrapalha mais do que nenhum. Por isso existe o limite de confiança e o bloqueio para conversa, perguntas pessoais (pronomes), pedidos de tarefa e contas (`wants_rag`).
8. **Dados com numpy** no `train.py` e amostragem de texto (`--max-text-mb 40`) no `finetune.py`, para caber na RAM com 100 mil artigos.
9. **Legal**: só textos de domínio público ou com licença aberta. Traduções modernas têm direito do tradutor. Não raspar sites de notícias.
10. **Pedidos "sobre X" buscam só X no RAG** (`rag_queries`): "Faça um texto sobre planárias" achava o
    artigo errado porque as palavras do pedido (faça, texto) pesavam na busca. O Java faz o mesmo (`Texto.consultasRag`).
11. **Frase incompleta não vai para o modelo**: "Meu nome é" sozinho fazia o modelo repetir a frase; a memória
    responde pedindo o resto e não grava nada (Python e Java).
12. **Perguntas genéricas escritas à mão** (`tools/genericas_*.py`): o modelo pequeno precisa ver muitos tipos de
    pedido (texto sobre X, "E X?", por quê, como, diferenças, conversa) com respostas boas. Cada tema tem resposta
    curta e parágrafo; política e religião ficam neutras. Com 7,6 mil exemplos escritos, o `--synthetic` subiu
    para 10 mil para não mudar muito a mistura (escritos ~37% dos exemplos de chat).
13. **Memória de IA no prompt** (pedido do usuário na 1.4): o modelo só entende "E da Itália?" vendo a troca
    anterior. O contexto do RAG tem prioridade; o histórico usa o que sobra da janela (com 256 tokens e RAG, quase
    nada; com 512, ~5 trocas). O fine-tuning precisa ver históricos (conversas.jsonl e `--history-share`), senão o
    modelo se confunde com o prompt mais longo. As respostas da tabela de seguimento ("Por quê?", "Pode repetir?")
    não dizem mais "não vejo as mensagens anteriores".
14. **RAG pelo nome próprio**: "O que Santos Dumont inventou?" tinha nota 1,75 (< 1,8) com a pergunta inteira; buscar
    só "Santos Dumont" acha o artigo. A pergunta inteira continua sendo tentada primeiro, e na busca só pelo nome
    os textos de `data/modern` também precisam da nota mínima (senão "França" puxava "O Império Romano").
15. **Perguntas da Wikipédia com contexto**: o modelo pequeno não guarda fatos, então o fine-tuning ensina a *ler* o
    trecho (padrões "nasceu em", "fica em", "fundada em", "inventou"...), mais 10% de trechos errados com "não sei".
16. **Tamanho da resposta**: a barrinha vai até 120 (mais que isso tira espaço do histórico na janela de 256); acima de
    60 tokens o `<|end|>` é penalizado no começo (3,0 decaindo até zero na metade do que passa de 60).
17. **Memória de IA só em seguimento** (1.5): com o histórico em toda pergunta, o modelo repetia a resposta anterior
    em perguntas sem relação. `follows_up` decide (Python e Java, `Texto.segueConversa`); o fine-tuning continua
    misturando históricos sem relação (`--history-share`), o que ensina a ignorá-los.
18. **100M com RoPE e contexto 2048** (pedido do usuário): posições aprendidas de 2048 seriam 1,6M de parâmetros que
    aprendem devagar; o RoPE não tem parâmetros. Os presets antigos continuam com `pos_emb` (checkpoints compatíveis).
19. **GigaVerbo por grupos de linhas, de todos os arquivos**: cada parquet do `edu_high` vem de uma fonte (o primeiro é
    todo `mc4_pt`), então pegar os 3 primeiros arquivos inteiros daria só 3 fontes. O Carolina vai sem leis e decisões
    judiciais por padrão (~45% do corpus, estilo muito formal) e sem a Wikipédia que vem dentro dele.
20. **Respostas longas de até ~150 palavras**: cabem na janela de 256 do 7M (a maior tem 252 tokens), então servem a
    todos os modelos; com 2048 tokens, a barrinha do app vai até 400.
21. **Gatilho de resposta longa** (1.6, pedido do usuário): "Explique melhor." / "Resposta longa." no fim da pergunta
    pede o texto longo; no fine-tuning, a mesma pergunta sem gatilho tem a resposta curta. A opção do app só acrescenta
    " Resposta longa." (`Texto.GATILHO_LONGO`) e aumenta o tamanho até o máximo. O gatilho sai da busca (RAG, memória,
    seguimento): senão "Resposta longa" virava palavra de busca; sozinho ("Resposta longa."), conta como seguimento.
22. **Sem "O que é madeira/areia?"** nos exemplos (pedido do usuário, para testar se a Laika monta a resposta). O
    conhecimento da Wikipédia também os deixa de fora (`--conhecimento-excluir`). Os artigos "Madeira" e "Areia"
    existem no índice: para testar a generalização, desligue o RAG.
23. **"Laika" é a IA ou a cadela** (1.7): "laika" na lista de palavras pessoais desligava o RAG em "Pesquise sobre a
    cadela Laika", e o modelo inventava tudo. Com palavras como cadela, Sputnik, espaço, soviética, é a cadela. E
    "Você sabe o que é um vulcão?" não é pergunta pessoal (`_POLITE`).
24. **Radical leve em vez de 5 letras** (1.7): o prefixo juntava capital/capítulo, Portugal/português,
    planeta/planejamento. Tirar a vogal final também foi descartado ("pedra" viraria "Pedro").
25. **Textos de `data/modern` com nota mínima** (1.7): numa pergunta de uma palavra, qualquer texto com a palavra
    passava ("O que é pedra?" → "As pirâmides do Egito"). Agora precisam da nota ou de uma palavra no título.
26. **Fine-tuning como fonte de conhecimento** (1.7): um fato só fica guardado com muitas exposições em frases
    variadas, e o pré-treino viu cada artigo ~1 vez. Por isso os artigos importantes viram perguntas sem contexto,
    4 formas por fato, 2× por época. Só fatos da Wikipédia que o modelo já leu (ensinar fatos novos no
    fine-tuning aumenta a invenção, segundo Gekhman et al., 2024).
27. **GigaVerbo-v2-SFT** (1.7): os pesos continuam do zero; o conjunto (gerado por outra IA, como os exemplos escritos
    em `tools/`, que também foram escritos por uma IA) só entra como pergunta e resposta. Exemplos que citam outra IA
    são descartados, para não estragar a identidade da Laika.

28. **Buscas do fine-tuning em paralelo e com cache** (1.7): com a Wikipédia inteira, ~13 mil buscas em sequência
    levavam mais de 1 h com a A100 parada e sem mensagem. Mude `RAG_VERSAO` quando mexer na busca, senão o cache
    antigo é reaproveitado.

29. **Lotes agrupados por tamanho no fine-tuning** (1.7): com o SFT, quase todo lote sorteado de 16 tinha uma conversa
    longa, e os outros 15 exemplos eram completados com enchimento até ela; cada época do 100M levaria horas sem
    nenhuma mensagem. Continua com até 16 exemplos por lote (o mesmo número de atualizações; com 32 ou 64 por lote a
    perda do teste ficou pior), só sem o enchimento.

30. **Datas de acontecimentos e sem extenso** (1.8): o modelo achava o artigo "Queda de Constantinopla" e errava a data,
    porque a leitura da Wikipédia não tinha o padrão "ocorreu/aconteceu em 29 de maio de 1453"; agora tem (data, ano,
    "liderada por"). As respostas não trazem mais o ano por extenso ("(mil oitocentos...)" aparecia no meio das
    respostas); os séculos em algarismos romanos ficam. O ano por extenso continua só nas perguntas de conversão.
31. **Nome no Contexto** (1.8): "Faça uma frase com o meu nome" não tinha como saber o nome; a memória põe o nome
    no Contexto, como as anotações (Python e Java). "O nome dele" vem do histórico (seguimento).
32. **"Sou o rei do Reino Unido"** (1.9): o GigaVerbo-v2-SFT tem muitos pedidos de faz de conta ("Assuma o papel do
    rei...", "Você é um rei medieval. Qual é o seu nome?"), e o `converter_sft` tira a mensagem de sistema, onde às vezes
    estava o personagem; com 300 mil conversas contra ~400 exposições de identidade, "Qual é o seu nome?" virava um
    personagem, e temperatura baixa não ajuda (só deixa a resposta mais provável mais certa). Correções feitas: o nome da
    Laika não vai mais para o Contexto em perguntas sobre o nome (o 1.8 punha, num formato que o modelo nunca viu com a
    identidade), +164 exemplos de identidade com negações de personagem, conversas sobre reis seguidas de "Quem é você?",
    `--identity-share` e 4 perguntas na avaliação. Filtrar os personagens do SFT (e baixar de novo) ficou de fora, a pedido.
33. **PROJETO** (1.9): o `do_zero` de um modelo pequeno apagava o pré-treino, o tokenizer e a cópia dos tokens do 100M.
    Cada projeto tem as suas pastas; os dados baixados são de todos. **NOME separado** (1.9.1): o usuário pôs um
    PROJETO só para dar nome ao fine-tuning do 100M, a pasta nova estava vazia e a célula 4 falhou (sem tokenizer). Depois
    copiou os arquivos à mão e o Drive os chamou de "Cópia de ...": daí o `PARTIR_DE` e o renomear na célula 1 (1.9.2).
34. **Chats em vez de conversa por versão** (1.10, pedido do usuário): a conversa e a memória presas à versão faziam a
    troca de modelo perguntar "salvar/não salvar" e duplicavam o modelo no seletor (o em uso e o backup igual).
35. **Resumos que não copiam** (1.11): o modelo respondia "Resuma..." copiando o texto, porque ~2 mil dos ~2,4 mil
    resumos por época eram extrativos (uma frase do próprio trecho, de livros antigos do Gutenberg, quase sempre
    narrativa sem ideia central), e o texto de teste do menino nem tinha o que resumir. Agora: 1.008 resumos escritos
    com outras palavras (uma frase, duas frases, três tópicos) de 336 textos de vários tipos, o `summarization` do SFT
    e, no `avaliar.py`, a categoria "resumo" reprova a resposta copiada (`max_copia`: mais de 60% das sequências de 4
    palavras iguais às do texto) ou longa demais (`max_palavras`). Os resumos do SFT são gerados por outra IA e às vezes
    erram detalhes (uma data trocada); por isso entram só 10%.
36. **Avaliação de 26/10 (100M, 58/119)** levou à 1.12: (a) o conhecimento sem Contexto tirava o parêntese do título, e
    artigos de navios, novelas e partidos respondiam pelos nomes famosos ("Santos Dumont foi um cruzador", "Tiradentes foi
    um grupo político"); (b) "Bom dia!" e "Tchau!" buscavam no RAG (novela, filme); (c) com muitos artigos, a busca nem via
    o artigo principal ("TV Pantanal", "Isto É Pelé"); (d) contas 0/8, por isso calculadas fora do modelo, como faria um
    assistente com calculadora; (e) resumos ainda ~70% copiados: penalidade de cópia na geração e peso 3; (f) 7 de 8
    respostas de sim ou não começavam com "Não"; (g) respostas longas em ciclo (o mesmo parágrafo três vezes).
37. **Pessoas vivas e homônimos no RAG** (1.12): a Wikipédia do Hugging Face vem em ordem de criação dos artigos
    (Fernando Pessoa é o 3.215; Taylor Swift o 292.140; Neymar o 415.211; Anitta o 673.130), então com 100 mil artigos
    quase nenhum famoso atual está no índice: para eles, `ARTIGOS = "todos"` e refazer o índice. A mesma ordem serve de
    desempate entre homônimos ("Java (linguagem de programação)" é o 545; a ilha, o 15.980): +0,3 para o artigo mais
    antigo do grupo com o mesmo título principal (rowid do FTS5; Python e Java). Pistas na pergunta pesam mais.
38. **Celular mais rápido** (1.12): com o modelo de 100M (pesos em float16), cada peso era convertido de novo para cada
    token do prompt; agora a linha é convertida uma vez (mesmos números). O trabalho é dividido em pedaços pequenos
    entre até 8 núcleos (antes 4, em partes iguais: os núcleos lentos atrasavam). "Respostas rápidas" (menu Opções)
    usa no máximo 2 trechos do RAG: o tempo vai quase todo em ler o prompt (~540 tokens com 6 trechos).

39. **Estender o pré-treino sem perder unidades** (02/11): o `--resume` de um treino interrompido usava o PASSOS do
    campo; se ele mudasse (ou ficasse 0 = preset) e o passo salvo passasse do novo número, o treino recomeçava do
    `pretrain_best.pt` com agendamento novo, jogando fora as horas da execução. Agora o agendamento (passos, taxa,
    aquecimento, paciência) vem sempre do `pretrain_last.pt`. Estender um treino terminado usa 60% da taxa e só
    conta a paciência depois de 1/4 dos passos (no teste com o tiny a perda subiu nas duas primeiras validações e
    a paciência normal teria parado tudo); `passos_antes`/`tokens_antes` somam as rodadas para o `laika_info.json`.
    O `edu_high` do GigaVerbo-v2 tem ~16,2 milhões de documentos (76 GB em parquet) e, por amostra de 4 grupos,
    ~65 bilhões de tokens (contagem do tokenizer do Tucano; toxicidade ≤ 2 tira <1%): os 10 bilhões da célula 2
    são ~15% dele. No app (0.14.2 a 0.23.0; o atalho saiu na 0.24.0), Treinar → **Estender o 100M** preparava as células 2 (sem GPU) e 3 (A100, "continuar",
    PASSOS = tokens novos ÷ 262.144) e mostra horas e unidades estimadas (`ColabActivity.confirmarExtensao`).

40. **O Drive do Colab grava em segundo plano** (02/11): o usuário baixou o GigaVerbo várias vezes e a célula 2 sempre
    dizia "já tem 0.00 bilhão". O orquestrador desligava a máquina logo depois da última célula, e o que o Drive ainda
    não tinha enviado (os textos e o `.pronto`) se perdia. Agora `laika_colab.gravar_drive` roda `drive.flush_and_unmount()`
    antes do `colab stop` (só com o kernel livre; no limite de tempo a célula ainda está rodando). E os downloads
    (GigaVerbo, SFT, Carolina) contam como baixados os arquivos que já estão na pasta sem registro no `.pronto`.

42. **Conversa coerente** (16/11, app 0.17.0): a Laika 1.4 de 100M respondia "Oi Laika!" com uma frase do SFT, copiava
    a Wikipédia em "E Curitiba?" (o histórico entrava, mas o Contexto do RAG não tinha exemplos de seguimento) e, numa
    pergunta simples, gerava um texto longo e contraditório porque a barrinha passava de 60 tokens e o `<|end|>` era
    penalizado em toda pergunta. Correções em `docs/MELHORIAS_CONVERSA.md` (itens 1 a 4); só valem depois de refazer o
    fine-tuning. Com janela < 1024 nada muda no prompt (o `follows_up` continua).

43. **Laika 30M e o `continuar`** (17/11): `data/conversas` fica no Drive compartilhado; se o `train.py` a lesse sempre, o
    `continuar` do 200M passaria a incluí-la, retokenizaria tudo e mudaria os dados no meio do treino. Por isso só os presets
    com `conversas_repeat` a leem. E a célula 3, com `MODO = continuar`, `PASSOS = 0` e o pré-treino já terminado (sem
    `pretrain_last.pt`), não estende mais com os passos do preset inteiros (seriam +24 mil no 30M): só avisa e segue.
    Também em 17/11: "Você foi treinada do zero?" recebia "Não. Eu aprendi português do zero..." (`identidade4.py`), o
    mesmo "Não" contraditório das respostas de sim ou não da avaliação; agora é "Sim.".

48. **Só a T4 liga** (07/12): desde a noite de 06/12, A100, L4 e V6E1 recebem 503/502 do Colab (pelo CLI 0.7.6 e
    0.8.1, a qualquer hora, de tarde até depois da meia-noite) e **nem pelo navegador conectam**; o navegador não pede
    para aceitar termos. É o mesmo problema relatado por muitos no repositório do CLI desde novembro (issues #292,
    #282, #273, #236: GPUs pagas com 503, T4 e CPU funcionando), sem explicação do Google: não é o código do projeto.
    **Anotado para testar depois** (pedido do usuário): `colab --no-public-api` (o caminho antigo do CLI 0.8.x,
    citado pelo mantenedor no #289); seria um argumento a mais no `laika_colab.py`/`colab.yml`.

47. **Laika 2 e a chave no repositório** (06/12, app 0.19.0-alpha): os APKs até a 0.18.1 eram assinados com a chave de
    depuração do container que os montava; o container foi apagado, a chave junto, e o APK 0.18.2 não instalou por cima.
    O usuário não quis desinstalar. Agora o app é **"Laika 2"** (`applicationId com.brunodevpro.laika2`, ao lado do
    antigo) e é assinado **sempre** com `android/laika.keystore` (no repositório de propósito, pedido do usuário; senha
    `laika-app`, apelido `laika`; SHA-256 2F:92:D8:BD:...:5F:E5). **Nunca** gere outra chave nem assine com a de
    depuração. Os assets (`app/src/main/assets`, fora do Git) saem dos checkpoints com `exportar_modelo.py` ou, sem eles,
    do release "Laika Tiny" (é o "De Fábrica"). Antes de mandar um APK, confira a assinatura com `apksigner verify
    --print-certs`. O Android SDK não vem no container: baixe as command-line tools de dl.google.com e instale
    `platforms;android-35` e `build-tools;35.0.0`. Sem APK novo, mudanças no Colab podem chegar ao app por campos
    `#@param` do `colab.ipynb` (o app lê o notebook do GitHub), como os campos da célula 3.

46. **TPU pelo TorchTPU** (06/12, pedido do usuário: a v6e-1 gasta ~5 unidades/h e é mais rápida; ele vai usá-la nos
    treinos de 300–500M). O PyTorch/XLA parou na 2.9 (o torch está na 2.15) e o Google recomenda o TorchTPU para tudo que
    é novo; com ele o código é o mesmo da GPU, trocando "cuda" por "tpu". Na primeira vez, rode um treino curto e confira
    na célula 1 a linha "Acelerador: tpu (TPU v6e)" e a velocidade (tokens/s) antes de gastar horas. Em 07/12 o primeiro
    pedido da V6E1 deu tempo esgotado (o Colab não respondeu em 3 × 2 min, nem recusou): o CLI 0.7.6 e o 0.8.1 fazem o
    mesmo pedido, então a versão não era a causa; o tempo por pedido subiu para 7 min.

45. **O 50M só existe no release** (06/12): o 50M foi treinado em 23/10 na pasta `checkpoints` padrão (antes do
    PROJETO), e o `do_zero` do 100M gravou por cima no dia seguinte; "Laika 50MP-2E/8E" eram só nomes no app. O que
    sobrou foi o release "Laika Breeze" (backup do app: `base.bin` = pré-treino de 27 mil passos, val loss 2,866), e por
    isso o `PARTIR_DE` aceita o nome de um release. Pesos voltam com a precisão do float16 (diferença ~3e-5).

44. **Sugestão vazia** (03/12): depois do `<|assistant|>`, o token mais provável é o espaço sozinho (`Ġ`), que no treino
    vem antes do `<|end|>`; a escolha gulosa pegava o espaço e terminava. Nas sugestões do WhatsApp, o primeiro token não
    pode ser nem o fim nem o espaço solto (`tools/avaliar_whatsapp.completar`; o app precisará da mesma regra).

41. **int8 no app** (0.15.0, `Modelo`): com `int8` (pref `int8`, padrão ligado, `Motor.pesosInt8`/`mudarInt8`) e o
    modelo com pelo menos `LIMITE_INT8 = 20M` parâmetros, as matrizes do float16 do arquivo viram int8 por linha ao
    carregar, e `matmulInt8` quantiza também a entrada de cada token (escala por token) e soma em int. Só os pesos em int8
    (convertendo cada peso para float na hora) quase não ganhava velocidade no PC (50 → 48 ms/token); com a conta em
    inteiros, 54,6 → 34,8 ms/token num modelo sorteado do tamanho do de 100M (`Int8Test`, `LAIKA_BENCH=1`). O formato
    do arquivo e o `exportar_modelo.py` não mudam. Não foi conferido com o 100M de verdade (sem checkpoint aqui).

49. **Barrinhas e só dados bons** (24/12, app 0.21.0-alpha, pedido do usuário): a célula 3 tem o preset `sob_medida`
    (padrão) com `PARAMETROS_MILHOES` e `TOKENS_BILHOES` (`#@param` tipo slider, desenhados como barrinha no app;
    `config.sob_medida` escolhe as medidas, o número de passos vem dos tokens, `PASSOS > 0` manda no lugar). Desde 28/12 o `sob_medida` vai de 50 mil a 1 bilhão: abaixo de 5M (`config._mini`: vocabulário 1 a 8 mil, janela 256; antes 2–5M saíam com 5,2M, como o `laika2m`), e o campo `PARAMETROS_MIL` (em milhares) manda no lugar da barrinha. O app só importa um zip com o modelo de conversa junto: para os minúsculos, rodar as células 3, 4 e 6. Desde 26/12, o `sob_medida` prepara só os tokens pedidos (`train.py --dados-tokens`: a mesma fração do começo de cada arquivo, então os menores são subconjunto dos maiores), reduz lote e acumulação quando há poucos tokens (experimentos com menos de 1 token/parâmetro) e a célula 3 ganhou `TOKENS_MILHOES` e `TOKENIZADOR_DE`. Os livros
    do Gutenberg saíram dos notebooks (download, pré-treino, fine-tuning e índice: `rag.py build --sem-livros`); os
    padrões dos scripts Python não mudaram. A célula 2 baixa o Carolina na quantidade escolhida e só `dat,uni,wik`.
    `tokenizers<1` em todas as instalações: a 1.0 removeu `tokenizers.trainers`.

## 8. Limitações conhecidas

- O de 100M nunca foi treinado de verdade (só o `tiny_rope` em CPU); tempo e unidades do `docs/TREINO_100M.md` são estimativas.
- 100M no celular: ~210 MB de pesos em float16 e bem mais lento (prompt longo com RAG e histórico pode levar dezenas de segundos).
- O `--resume` continua do `pretrain_last.pt` só se o preset e o tokenizer forem os mesmos; trocar de preset exige `do_zero`.
- **Posições aprendidas** (presets até 50M) limitadas a `block_size`: mudar o contexto exige refazer o pré-treino. O RoPE
  (100M) também foi treinado só até 2048.
- GigaVerbo e Carolina têm licenças por fonte (texto da web no GigaVerbo, inclusive notícias): só pré-treino, nunca no RAG.
- O tokenizer foi treinado com muito português antigo do Gutenberg ("chronica", "portuguez").
- Os resumos escritos à mão (`tools/resumos*.py`) são de textos de 80 a 140 palavras: com o modelo de 7M (janela de 256),
  muitos passam do bloco e são descartados; servem principalmente aos modelos de janela 512 ou mais.
- Com 1 milhão de artigos, o índice RAG passa de ~4 GB (o de 100 mil tem 636 MB): o celular importa se houver
  espaço (~1,3× o arquivo), mas demora; para o app, o índice de 100 mil artigos costuma bastar.
- O `finetuned.pt` é sobrescrito, mas o anterior vai para `checkpoints/backups/` (os 3 últimos).
- Memória baseada em expressões regulares (frases fora dos padrões não são guardadas).
- Memória de IA limitada pela janela: com 256 tokens, uma pergunta com RAG quase não deixa espaço para o histórico.
  Os checkpoints treinados antes da 1.4 nunca viram históricos: é preciso refazer o fine-tuning (célula 4).
- Busca com radical leve (plural e verbos), sem embeddings. "Laika" sozinha (sem cadela, espaço...) continua sendo
  pergunta sobre a IA, sem RAG.
- Não há testes automatizados do treino em Python (só os do app e do orquestrador do Colab); o `avaliar.py` mede a
  qualidade, mas o banco tem só 125 perguntas e a nota é por palavras-chave.
- O conhecimento sem contexto escolhe os artigos pelo tamanho (o download guarda só 8 parágrafos de cada um, então
  muitos empatam) e pela ordem de criação; não há contagem de visitas nem de links.
- O controle do Colab pelo app depende do Colab CLI (ferramenta nova do Google; a interface pode mudar) e não
  foi testado contra o Colab de verdade.

## 9. Plano futuro (combinado com o usuário, ainda não implementado)

O usuário pretende assinar o **Google AI Pro** (200 unidades de computação do Colab por mês, A100 e,
provavelmente, 2 TB no Drive; o Colab CLI permite rodar scripts sem o navegador). Com isso, o objetivo é:

**Configuração alvo:** ~**100M de parâmetros** (768 dim, 12 camadas, 12 cabeças), **contexto 2048**,
**RoPE** no lugar das posições aprendidas, vocabulário BPE de ~24 mil, ~**2 bilhões de tokens** de treino
(20 tokens por parâmetro; 3 a 4 bilhões também seria bom para um modelo pequeno). Etapa intermediária
opcional: ~30M, contexto 1024, ~600M tokens.

### Fase 0 — Infraestrutura (fazer antes de gastar unidades)
- [x] Cache de atenção (KV cache) no modelo e no `generate()`; saída idêntica à versão sem cache (conferido).
- [x] Retomada completa: `pretrain_last.pt` com otimizador, scaler, step e geradores aleatórios; `--resume` continua de onde parou.
- [x] Acumulação de gradiente (`accum` no preset).
- [x] bf16 na A100 (`torch.cuda.is_bf16_supported()`), TF32 e `--compile`.
- [x] Tokens pré-processados em disco (`uint16` com `np.memmap`, em `data/tokens/`).
- [x] Backup automático do `finetuned.pt` com data e hora (`checkpoints/backups/`).
- [x] Script de avaliação (`avaliar.py`, célula 7): perplexidade fixa, 125 perguntas por categoria e a busca do RAG.

### Fase 1 — Dados
- [~] Wikipédia inteira (~1,1 milhão de artigos; ~200–400 M tokens): o `prepare_data.py --wiki -1` já baixa tudo,
  continuando de onde parou (célula 2: `ARTIGOS = "todos"`, sem GPU). Falta medir o tempo e o tamanho reais.
- [ ] Wikisource em português (dumps) e os livros do Gutenberg (só ~650 em português existem lá).
- [x] **GigaVerbo-v2** (`Polygl0t/gigaverbo-v2`, ~320 bilhões de tokens, sem licença única): `prepare_data.py --gigaverbo`, só `edu_high` e toxicidade ≤ 2.
- [x] **Corpus Carolina** (`--carolina`, sem leis/judiciário por padrão).
- [x] Retreinar o tokenizer (~24 mil) com uma amostra equilibrada (`tokenizer_mb`, dividida entre as pastas).
- [ ] Remover duplicatas e textos curtos demais.

### Fase 2 — Pré-treino
- [x] Preset `colab_100m`, RoPE, contexto 2048 (Python, exportador, `ConversorPt` e `Modelo.java`). Falta treinar de
  verdade e, se quiser, um `colab_30m` intermediário.
- [ ] Estimativa na A100: ~8,5 h para 2 bilhões de tokens com contexto 2048 (~45 a 125 unidades, pois o consumo da A100 varia de 5,4 a 15 unidades por hora conforme a fonte). Com 1024: ~7 h.
- [x] Otimizações de velocidade (12/12): AdamW `fused=True` (train e finetune, só GPU); perda em pedaços de 8192
  tokens com checkpoint (`model.forward(so_estado=True)` + `train.perda`; mesma perda e gradientes, diferença 6e-9),
  que libera a memória dos logits; `--micro-lote N|auto` (célula 3 `LOTE_MAIOR`, padrão ligado: o dobro do lote do
  preset com metade da acumulação, mesmos tokens por passo; faltou memória nos primeiros 20 passos, volta sozinho para a
  metade); `Antecipador` (thread que prepara os próximos lotes, sorteios com gerador semeado pelo passo de início).
  Medido antes (17/11): 200M na A100 com `--compile` a ~104 mil tokens/s (~52% do máximo) e a A100 a ~6,6 unidades/h;
  ganho esperado ~10% no 200M. Não medido com as mudanças (sem GPU aqui). O Muon (menos tokens para a mesma perda)
  ficou de fora.
- [ ] Opcional: fase curta de extensão para 8k (~5% dos tokens, ~1 h), só como experimento. 16k/32k não compensam para este tamanho (custo de 4 a 7 vezes e o modelo não aproveita).

### Fase 3 — Fine-tuning
- [~] Exemplos com vários trechos de RAG por pergunta (até 3, conforme a janela) e conversas com várias mensagens
  (`conversas.jsonl` e `--history-share`, até 5 trocas). Falta aproveitar a janela de 2048 (mais trechos e trocas).
- [x] `Polygl0t/gigaverbo-v2-sft` (Apache 2.0) como dados de instrução: `prepare_data.py --sft`, célula 2 (`SFT`).
- [x] Fine-tuning como fonte de conhecimento: perguntas sem contexto dos artigos importantes (`--conhecimento`).
- [x] Até 6 trechos do RAG com janela 2048 e `--rag-share 0.7`.

### Fase 3b — Conhecimento, para depois (combinado com o usuário: guardar, ainda não implementar)
Em ordem do que mais ajuda:
1. **Recozimento no fim do pré-treino**: continuar o pré-treino do 100M por ~100–200 milhões de tokens com taxa de
   aprendizado baixa, numa mistura de parágrafos iniciais dos ~20–50 mil artigos mais importantes repetidos ~5×,
   `data/modern` e os exemplos escritos (~1 h na A100). É o jeito mais natural de pôr fatos nos pesos.
2. **A mesma pergunta com e sem contexto**: cada fato do conhecimento também na versão com o trecho do artigo, para o
   modelo aprender a usar o trecho quando ele existe e a memória quando não existe.
3. **Exemplos de "não sei"** para nomes raros sem contexto (~3–5%, para não virar "não sei" para tudo).
Referência de quantidade: mínimo útil ~5 mil assuntos × 3 fatos × 5 formas ≈ 75 mil exemplos; bom para o 100M ~20 mil
assuntos ≈ 300 mil (~18 milhões de tokens por época, ~10–15 min na A100). Mais perguntas de molde não ajudam: o
formato já está coberto pelos ~15 mil escritos + sintéticos + leitura; falta variedade (SFT) e repetição de fatos.
- [ ] Manter os exemplos escritos em `tools/` e a identidade da Laika.

### Fase 3c — Conversa coerente, para ≥ 200M (anotado e implementado em 16/11/2026, app 0.17.0-alpha; falta treinar)
Plano detalhado em `docs/MELHORIAS_CONVERSA.md`: (1) perda em todas as respostas da conversa, não só na última;
(2) histórico sempre no prompt com janela ≥ 1024 (o `follows_up` fica só para as janelas pequenas); (3) 50–100 mil
conversas de 4–12 trocas, com a "ficha da Laika" (fatos inventados, mas fixos); (4) mistura por percentual e menos molde.
Preset proposto `colab_200m`: d 1024, 14 camadas, 16 cabeças, RoPE, contexto 2048 (~200,7M); o pré-treino de ~4 bilhões
de tokens custa ~4× o do 100M.
- [x] (1) `finetune.answer_mask`: nas conversas de `data/qa/*.jsonl` (dict `treino_desde`), todas as respostas (até
  `--conversa-max-respostas 8`); as trocas emprestadas pelo `add_history` continuam sem perda; `val conversa` entra no
  critério de parada.
- [x] (2) `data_utils.history_always/max_history/history_reserve` (Java: `Texto.historicoSempre/maxHistorico/
  reservaHistorico`): janela ≥ 1024 → histórico em toda mensagem, até 8 trocas, 500 tokens reservados antes do RAG;
  `--history-share` automático 0,45 com 1 a 6 trocas. Preset `tiny_1024` para testar em CPU.
- [x] (3) `tools/conversas_coerentes.py` → `data/qa/conversas_coerentes.jsonl` (~26 mil, 2 a 12 trocas: memória,
  voltar, ficha, correção, papo, pedidos, seguimento com Contexto, limites). `--conversa-share 0.2`.
- [x] (4) conhecimento automático 5 mil; mistura impressa em %. Falta: conversas de um modelo aberto, distinct-2.
- [x] A penalidade do `<|end|>` só com o gatilho de resposta longa (`generate(long_answer=)`, `Laika.Opcoes.longa`).
- [x] App: barrinha "Contexto: N de J tokens" acima do campo (`Motor.contextoUsado`, `estimarContexto`).

### Fase 3d — Laika 30M especialista em conversa (preparado em 17/11/2026; falta treinar)
- [x] Preset `colab_30m`, `data/conversas` no pré-treino (`prepare_data.py --conversas-pretreino`, `conversas_repeat`),
  célula 2 `CONVERSAS_PRETREINO`, atalho `conversas` no Drive, atalhos no app ("Dados para 30M", "Modelo de 30M",
  "Continuar o 30M", PROJETO `laika30m`) e `docs/TREINO_30M.md`.
- [ ] Treinar; esperar as 30 mil mensagens e 10 mil conversas escritas (especificação enviada ao usuário em 17/11) antes
  do fine-tuning.

### Fase 3e — Conversa normal, histórias e modelos especializados (anotado em 28/12/2026; nada implementado)
Ver `docs/PLANO_CONVERSA_HISTORIAS.md`.

### Fase 4 — RAG
- [ ] Índice com a Wikipédia inteira + Wikisource + livros (~4–5 GB). **Não** indexar o GigaVerbo.
- [ ] Vários trechos por pergunta quando a janela permitir; manter o limite de confiança.
- [ ] Opcional: busca por embeddings como segunda etapa de ordenação.

### Fase 5 — Windows
- [x] KV cache no `chat.py`. Opcional: salvar pesos em fp16 para o arquivo ficar menor.
- [ ] Tempo estimado por mensagem no processador (4–8 núcleos), com cache: 100M ~3–6 s numa pergunta com RAG, ~6–12 s com ~2000 tokens de prompt. Sem cache seria de dezenas de segundos a minutos.
- [ ] Atualizar o pacote e o LEIA-ME.

### Mais ideias
Ver `docs/SUGESTOES.md`: 25 sugestões que não estão neste plano (RMSNorm/SwiGLU, GQA, WSD, annealing com dados
melhores, ortografia antiga, exemplos de "não sei", contexto errado de propósito, 👍/👎 no app → DPO,
int8 e decodificação especulativa no celular, histórico de treinos...).

### Alternativa discutida
Fazer só o fine-tuning de um modelo aberto já treinado em português (ex.: **Tucano2-0.6B**, licença
permissiva) daria um resultado bem melhor, mas o projeto deixaria de ser "do zero". Decisão do usuário.

## 10. Preferências do usuário

- Respostas e interface em **português do Brasil**; comentários do código em português.
- Ele trabalha principalmente no **Colab** (Drive para persistência) e quer rodar a IA no **Windows**.
- Pediu antes: pré-treino com no máximo ~15 mil steps (no preset atual), fine-tuning com menos épocas que antes,
  muitos exemplos escritos à mão, citação `*Título` no RAG.
- Quando pedir "só analise" ou "não implemente", não altere código.
- (06/12) Pense em tudo antes de fazer (consequências, se há um jeito mais fácil) e pergunte quando houver uma
  decisão dele; não entregue algo que ele não consiga usar (ex.: um APK que não instala por cima). Ele fica estressado
  com retrabalho.
- Commits: o usuário é o autor; mensagens em português explicando o porquê.

## 11. Sugestão de primeiro pedido no Claude Code

> Leia o CLAUDE.md. Implemente a Fase 0 do plano (KV cache, retomada completa, acumulação de gradiente,
> bf16/compile, tokens em disco com memmap, backup do finetuned e script de avaliação), sem mudar o
> comportamento dos presets atuais. Teste com `--preset tiny` em CPU antes de terminar.
