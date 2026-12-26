# Dados para finetuning

Especificação original: `Laika_dados_conversa.pdf`. Validador (com as metas novas): `validar_dados.py`.
Instruções para quem gera: `instrucoes.md`.

    python validar_dados.py .           # durante a geração (LOTE APROVADO)
    python validar_dados.py . --final   # entrega (APROVADO)

Gerador enxuto (uma chamada por arquivo, tokens registrados em `uso.tsv`):

    python gerar.py mensagens_diaadia_02.jsonl 200 "temas deste lote"

Regras pedidas depois do lote 1, já no validador: tamanho natural (curtas: 1 a 3 frases), "agradeço" em vez de
"obrigado", no máximo 2% dos pedidos
com o mesmo começo, sem perguntas de `data/avaliacao` (`perguntas_proibidas.txt`), sem números que o pedido
não deu, sim ou não sem repetir a pergunta. O lote 1 ainda **não** passa nelas.

## Mudanças em relação ao PDF (pedidas pelo dono do projeto)

- Sem poemas, quadras, versos, rimas nem letras de música.
- `imaginacao` e "imaginação continuada": nenhuma pergunta sobre a Laika (essas ficam na categoria `laika`).

| Mensagens simples | Meta |
|---|---|
| escrita | 8.600 (reescrever um texto: 2.000) |
| demais categorias | como no PDF |
| **total** | **29.600** |

| Conversas por família | Meta |
|---|---|
| Escrita com ajustes | 4.000 |
| Seguimento de pergunta | 2.500 |
| Pedidos práticos com ajustes | 2.000 |
| Dia a dia e memória | 800 |
| Imaginação continuada | 800 |
| Mudança de assunto e volta | 600 |
| Apoio | 100 |
| **total** | **10.800** (2 trocas 4.300, 3: 3.300, 4: 2.100, 5: 1.100) |
