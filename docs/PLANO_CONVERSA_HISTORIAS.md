# Próximos modelos: conversa, histórias e áreas especializadas

Anotado em 28/12/2026, a pedido do usuário. **Nada implementado ainda.** São duas coisas separadas.

## 1. Conversa normal (modelo principal)

Hoje: ~30 mil mensagens soltas e ~11 mil conversas (mediana de 3 trocas, máximo 5).

- 20 a 30 mil conversas de 4 a 10 trocas: o dia, sentimentos, planos, gostos, brincadeiras.
- Correções e mudanças de assunto ("não é isso", "você já disse isso", "deixa pra lá").
- Nem sempre aconselhar ou perguntar no fim: a mesma frase em toda resposta vira repetição.
- SFT menor (de 300 mil para ~100 mil), para as conversas não sumirem na mistura.

## 2. Modelo de histórias (100M ou 200M)

Projeto novo partindo do pré-treino da Ember ou da Peony (`PARTIR_DE`), sem treinar do zero.

- O app gera no máximo 400 tokens (`Motor.tamanhoMaximo`): curtas de 80 a 150 palavras, médias de 180 a 280.
- ~30% como conversa com pedidos de ajuste ("final mais feliz", "mude o nome"), sempre com a história inteira
  reescrita e a mudança feita de verdade. A conversa toda precisa caber em 2048 tokens.
- Variedade: sortear por pedido o gênero, o cenário, o conflito, o tom, o narrador e o final; limitar "Era uma vez"
  e nomes repetidos.
- Começar com 10 mil, testar, e só então 50 a 100 mil.
- Formato: o de `data/qa/*.jsonl` (uma conversa por linha, lista de `[pergunta, resposta]`), numa pasta própria.

## Mudanças de código necessárias antes

- RAG: `wants_rag` (Python e `Texto.java`) manda buscar "Estou triste hoje", "Pode encurtar?", "Agora deixe o final
  mais feliz", "Conte uma história sobre um dragão". Corrigir (pede APK novo); até lá, desligar o RAG no app.
- `finetune.py` para com "Não consegui gerar exemplos dos livros" sem os sintéticos: criar um modo só com as
  histórias (e um pouco de identidade), com campo na célula 4.
- Falta também: documento com a especificação para a outra sessão e um validador (formato e histórias parecidas).

## 3. Modelos especializados (história, geografia, biologia...)

Anotado em 28/12/2026. **Nada implementado ainda.** Uma área por modelo (no app, podem ficar num grupo), começando
por uma, por exemplo biologia.

- 50 a 100M. Os artigos de uma área são poucos para treinar do zero (100 a 200 milhões de tokens é um chute): partir
  do pré-treino da Ember e continuar com os textos da área, repetidos; ou, do zero, um de 50M com metade textos
  gerais e metade da área.
- Fine-tuning de respostas diretas ("O que é um órgão?" → a definição em uma ou duas frases, sem enrolação), cada
  uma em várias formas, tiradas do texto da Wikipédia (e não escritas de memória por uma IA).
- RAG só com os artigos da área (índice pequeno, cabe no celular).
- Medir com ~100 perguntas escritas antes do treino.
- Falta no código: separar os artigos por área (o download atual não traz categorias), escolher a pasta na célula 3
  (`--books` é fixo) e um fine-tuning sem os exemplos gerais.

## Guardado para o próximo APK (0.24.0)

- Atalhos da tela Treinar retirados (código pronto; APK não enviado, a pedido).
- Correção da busca (RAG) descrita acima, no Python e no Java.
