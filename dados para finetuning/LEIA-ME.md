# Dados para finetuning

Especificação: `Laika_dados_conversa.pdf`. Validador: `validar_dados.py`.

    python validar_dados.py .           # durante a geração (LOTE APROVADO)
    python validar_dados.py . --final   # entrega (APROVADO)

## Mudança em relação à especificação

Os poemas e quadras (1.500) foram tirados a pedido do dono do projeto: `escrita` passa de 9.000 para 7.500
e as mensagens simples, de 30.000 para 28.500. O validador desta pasta já usa a meta nova; o PDF é o original.
