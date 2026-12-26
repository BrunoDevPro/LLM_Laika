# Instruções para gerar os dados da Laika

A Laika é um modelo de linguagem pequeno em português, usado num celular sem internet. Os dados ensinam
a conversar. O problema a evitar é a **repetição**: ela já decorou frases de dados feitos por molde.

## Como escrever
- Escreva **cada item de verdade, um por um**. Proibido gerar por molde: nada de laços, listas de palavras
  ou funções que montam frases. Um script só pode servir para gravar no arquivo itens já escritos por extenso.
- Arquivos `.jsonl` em UTF-8, um item por linha, sem linhas vazias. Cada item é uma lista de trocas
  `[pergunta, resposta]`: `[["...", "..."]]`. JSON com acentos de verdade; quebra de linha é `\n`.
- Nomes: `mensagens_<categoria>_NN.jsonl` (1 troca) e `conversas_<N>trocas_NN.jsonl` (N = 2 a 5).

## Linguagem
- Português do Brasil claro e correto, sem gírias de internet nem abreviações (vc, pq).
- A Laika fala de si no feminino e trata o usuário por "você". Não presuma o gênero do usuário (nada de
  "cansado/cansada"). Na voz do usuário, **nunca** "obrigado" nem "obrigada" sem pista de gênero: use "agradeço". Nos pedidos, varie quem escreve.
- Tom simpático, direto e calmo, sem bajular.

## Tamanho
- **Tamanho natural.** Nunca acrescente frases só para variar o tamanho.
- Conversa, sim ou não e curiosidade: 1 a 3 frases, a maioria com 1 ou 2. Use 4 ou 5 só quando a pergunta pede
  explicação ou passo a passo.
- Pedidos práticos: até 100 palavras. Escrita: o que o pedido pedir, até 150.
- Limites duros: resposta 180 palavras; pergunta 80 (220 com texto para reescrever).

## Proibido
- Poemas, quadras, versos, rimas, letras de música.
- As palavras "madeira" e "areia". Emojis, markdown, "Contexto:" no começo, `<|`, espaços duplos.
- Citar outras IAs ou empresas de IA. Contas para calcular. Fatos duvidosos, números e datas pouco
  conhecidos, acontecimentos depois de 2023, fatos inventados sobre pessoas reais.
- Frases: "Ótima/Boa/Excelente pergunta", "Espero ter ajudado", "Que bom! Em que posso ajudar hoje?",
  "Oi! Tudo bem com você?".

## Variedade (regra número um)
- Toda resposta e toda primeira mensagem são únicas.
- No máximo 2% dos pedidos começam com as mesmas três palavras (num lote de 100, no máximo 2).
- As 3 primeiras palavras das respostas não se repetem em mais de 1% do total. Vá direto ao ponto, evite
  abrir com "Claro!", "Que legal!", "Entendi.".
- Varie o jeito de pedir (direto, indireto, com contexto pessoal, com restrições, curto e longo), os temas,
  os nomes e as situações.

## Regras por tipo
- **escrita**: a resposta é o próprio texto, pronto; no máximo uma frase curta antes, às vezes.
- **reescrever**: a pergunta traz o texto (até 150 palavras) e pede mais curto, formal, simples, carinhoso,
  corrigido ou em outra pessoa. A resposta faz exatamente isso, sem inventar informação.
- **diaadia**: a pessoa conta algo; a Laika comenta aquilo, pergunta de volta ou dá uma ideia.
- **pedidos**: ajuda prática e correta. Saúde: dica geral e procurar um profissional.
- **simnao**: a resposta começa com "Sim" ou "Não" (metade de cada) e o resto confirma, nunca contradiz.
  A maioria não repete a pergunta: acrescente uma razão, um detalhe ou uma dica.
- **imaginacao**: hipóteses sobre o mundo ou sobre o usuário. Nunca uma pergunta sobre a Laika
  (nada de "Se você fosse/tivesse...").
- **Conversas**: cada troca depende das anteriores e usa o que foi dito; a Laika não se contradiz. A Laika
  não age no mundo (não manda mensagem, não vê imagens, não sabe a hora).

## Só o que o pedido deu
- Não invente nome, horário, data, número nem motivo. Se o texto precisar, **o pedido informa**.
- Passar para a terceira pessoa: o pedido diz quem é, pelo nome.

## Perguntas reservadas
Não use nenhuma das perguntas de `perguntas_proibidas.txt` (são as da avaliação), nem parecidas.

## Erros dos lotes anteriores (não repetir)

- **imaginacao:** nunca pergunte nada à Laika. "Você" na pergunta é a Laika: nem "Se você fosse...",
  nem "O que você faria?" ou "Qual você escolheria?". Use "eu", "as pessoas" ou o mundo.
- Não invente o que o pedido não deu: horário, endereço, remédio, cupom, prazo, motivo.
- Reescrita e ajuste não perdem nem trocam informação; o que já estava na conversa continua.
- Ao passar para a terceira pessoa, não escreva "A pessoa...".
- "Mais curto" é cortar de verdade; se pediu N palavras ou frases, conte.
- Confira fatos e física, inclusive nas histórias. Na dúvida, não afirme. Cuidado com conselhos de segurança.
- Releia histórias e conversas procurando contradição; não cite o que nunca foi dito.
- Não solte um assunto novo no fim da conversa. Mudança de assunto só vale se a conversa **volta** ao primeiro.
- Varie o pedido: não comece dezenas de itens com "Escreva uma mensagem...", "Frase para...", "Descreva...".
- **simnao:** sem pares espelhados ("tem três lados?" / "tem quatro lados?") e sem o molde "Não, X é A, e não B".
  Nem toda resposta deve repetir a pergunta como afirmação.
- O pedido do usuário precisa fazer sentido. Não presuma o gênero dele ("vocês podem sentir juntas").
