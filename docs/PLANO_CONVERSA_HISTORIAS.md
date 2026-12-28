# Próximos textos de fine-tuning: conversa e histórias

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
