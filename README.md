# Laika

Um modelo de linguagem pequeno, em português, treinado do zero. Conversa, resume textos e busca informações na
Wikipédia, e roda no próprio celular (app Android).

[![Abrir no Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/BrunoDevPro/LLM_Laika/blob/main/colab.ipynb)

O nome é uma homenagem à cadela Laika, que foi ao espaço no Sputnik 2, em 1957.

## Benchmarks

| Modelo | Parâmetros | CALAME-PT | LAMBADA-PT | ARC-PT | HellaSwag-PT (0 / 10) |
|---|---|---|---|---|---|
| TeenyTinyLlama-160m | ~160M | 46,72 | 20,98 | 26,15 | 29,29 |
| Tucano-160m | ~160M | 52,31 | 28,16 | 27,01 | 33,07 |
| TeenyTinyLlama-460m | ~460M | 49,42 | 23,29 | 29,40 | 33,00 |
| **Laika Ember V1.4** | 104M | 47,04 | 19,93 | 23,16 | 28,56 / 28,40 |
| **Laika Peony 1.5** | 201M | 51,08 | 20,75 | 25,98 | 30,40 / 30,28 |

Acerto em % (quanto maior, melhor). CALAME e LAMBADA: acertar a última palavra do texto. ARC e HellaSwag:
múltipla escolha com 4 alternativas (chutar dá cerca de 25%). Os nomes em negrito são os modelos deste projeto.

**Como foi medido** (26/12/2026, T4 do Colab):
- Só as Laikas foram rodadas aqui. Os números do TeenyTinyLlama e do Tucano são os
  [publicados pelo projeto Tucano](https://github.com/Nkluge-correa/Tucano/tree/main/evaluations).
- Critérios dos scripts do Tucano, no **modelo base** (só o pré-treino), com os pesos publicados nos releases
  (float16): no CALAME e no LAMBADA, 0 exemplos e a primeira palavra gerada precisa ser exatamente a última palavra;
  no ARC, 25 exemplos; no HellaSwag, 0 e 10 exemplos (a tabela do Tucano informa 10 e o código dele usa 0, e o
  publicado é um número só). ARC e HellaSwag usam a log-probabilidade dividida pelo tamanho da alternativa.
- Exemplos avaliados: CALAME 2.075, LAMBADA 5.153, ARC 1.170, HellaSwag 9.229.
- Textos dos testes nos dados de treino: a busca por trechos de ~60 caracteres em 20,3 GB achou 2 do CALAME, 0 do
  LAMBADA, 4 do ARC e 6 do HellaSwag (no máximo 0,34% de um teste). Paráfrases não são detectadas.
- Para repetir: célula 9 do [notebook](colab.ipynb) ou `python tools/benchmark.py` (veja `tools/benchmark.py`).

Mais detalhes: [guia](docs/GUIA.md) · [app Android](android/LEIA-ME.md)
