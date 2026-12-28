"""Presets de tamanho. Escolha com: python train.py --preset tiny|colab|colab_big|colab_50m|colab_100m"""

import math

PRESETS = {
    # Para testar rápido em CPU (~1-2M de parâmetros).
    "tiny": dict(
        block_size=128, embed_size=128, heads=4, layers=4, dropout=0.1,
        vocab_size=4000, batch_size=32, learning_rate=1e-3,
        max_steps=3000, warmup_steps=100, eval_every=250, eval_iters=20, patience=8,
    ),
    # O tiny com RoPE e janela de 1024, para testar em CPU o histórico em toda mensagem (history_always).
    "tiny_1024": dict(
        block_size=1024, embed_size=128, heads=4, layers=4, dropout=0.1, rope=True,
        vocab_size=4000, batch_size=8, learning_rate=1e-3,
        max_steps=3000, warmup_steps=100, eval_every=250, eval_iters=10, patience=8,
    ),
    # O tiny com RoPE (como o de 100M), para testar em CPU o caminho sem tabela de posições.
    "tiny_rope": dict(
        block_size=256, embed_size=128, heads=4, layers=4, dropout=0.1, rope=True,
        vocab_size=4000, batch_size=32, learning_rate=1e-3,
        max_steps=3000, warmup_steps=100, eval_every=250, eval_iters=20, patience=8,
    ),
    # Para a GPU gratuita do Colab (~7M de parâmetros). Antes eram ~14M para ~4M de
    # tokens: o modelo decorava os livros (train loss 3.0, val loss 4.9).
    "colab": dict(
        block_size=256, embed_size=256, heads=8, layers=6, dropout=0.2,
        vocab_size=8000, batch_size=64, learning_rate=8e-4,
        max_steps=10000, warmup_steps=300, eval_every=500, eval_iters=40, patience=6,
    ),
    # ~52M de parâmetros, contexto 512 e vocabulário de 16 mil. Precisa de muitos dados
    # (a Wikipédia com 1 milhão de artigos, ~450 M tokens) e de MODO "do_zero" (tokenizer novo).
    # Lote efetivo 32 × 2 (acumulação) × 512 = 32 mil tokens por passo: 15 mil passos ≈ 490 M tokens.
    # T4: ~4–5 h (o GitHub Actions para em 6 h; "continuar" retoma do pretrain_last.pt). A100: ~1 h.
    "colab_50m": dict(
        block_size=512, embed_size=512, heads=8, layers=14, dropout=0.1,
        vocab_size=16000, batch_size=32, accum=2, learning_rate=5e-4,
        max_steps=15000, warmup_steps=750, eval_every=500, eval_iters=30, patience=6,
    ),
    # ~104M de parâmetros (768 dim, 12 camadas, 12 cabeças), contexto 2048 com RoPE (sem tabela de
    # posições) e vocabulário de 24 mil. Feito para ~2 bilhões de tokens (20 por parâmetro): Wikipédia
    # inteira + livros + Corpus Carolina + parte do GigaVerbo (prepare_data.py --carolina --gigaverbo).
    # Lote efetivo 16 × 8 (acumulação) × 2048 = 262 mil tokens por passo: 8 mil passos ≈ 2,1 bilhões.
    # Precisa de A100 (~4–6 h; o GitHub Actions para em 6 h e "continuar" retoma do pretrain_last.pt).
    # O tokenizer é treinado numa amostra de 1,5 GB (tokenizer_mb), não nos ~8 GB de texto.
    "colab_100m": dict(
        block_size=2048, embed_size=768, heads=12, layers=12, dropout=0.0, rope=True,
        vocab_size=24000, batch_size=16, accum=8, learning_rate=5e-4, tokenizer_mb=1500,
        max_steps=8000, warmup_steps=400, eval_every=250, eval_iters=40, patience=8,
    ),
    # ~31M especialista em conversa (docs/TREINO_30M.md): estreito e fundo (384 dim, 14 camadas; em modelos pequenos a
    # profundidade rende mais que a largura), RoPE, contexto 1024 (o histórico entra em toda mensagem) e vocabulário de
    # 16 mil (com 24 mil, mais de um quarto dos parâmetros iria para a tabela de palavras). Treinado muito além do
    # Chinchilla: 24 mil passos de 64 x 1024 x 4 = 262 mil tokens = ~6,3 bilhões de tokens (~200 por parâmetro).
    # conversas_repeat: data/conversas (conversas do SFT e de data/qa no formato do chat, prepare_data.py
    # --conversas-pretreino) entra 2 vezes no pré-treino, para o modelo ver conversas desde o começo.
    "colab_30m": dict(
        block_size=1024, embed_size=384, heads=6, layers=14, dropout=0.0, rope=True,
        vocab_size=16000, batch_size=64, accum=4, learning_rate=1.5e-3, tokenizer_mb=1500, conversas_repeat=2,
        max_steps=24000, warmup_steps=1000, eval_every=500, eval_iters=40, patience=8,
    ),
    # ~200M: 1024 dim, 14 camadas, 16 cabeças, RoPE, contexto 2048 (docs/MELHORIAS_CONVERSA.md, seção 5). Pede ~4 bilhões
    # de tokens (20 por parâmetro) e A100: ~4x o tempo do 100M. Lote 8 x 2048 x acumulação 16 = 262 mil tokens por passo
    # (o mesmo do 100M); a taxa é menor porque o modelo é maior. 16 mil passos = ~4,2 bilhões de tokens.
    "colab_200m": dict(
        block_size=2048, embed_size=1024, heads=16, layers=14, dropout=0.0, rope=True,
        vocab_size=24000, batch_size=8, accum=16, learning_rate=3e-4, tokenizer_mb=1500,
        max_steps=16000, warmup_steps=600, eval_every=500, eval_iters=40, patience=8,
    ),
    # ~500M (12/12/2026, Kaggle TPU v5e-8; kaggle/treino_tpu.ipynb): 1280 dim, 24 camadas, 20 cabeças de 64, RoPE, contexto
    # 2048, vocabulário 24 mil. ~6,5 bilhões de tokens (~13 por parâmetro, escolha do usuário: cabe em 1 a 2 semanas de
    # cota da TPU). Lote efetivo de 512 mil tokens por passo: 4 x 2048 x acumulação 64 num acelerador só; com 8 chips
    # (torchrun), a acumulação vira 8 em cada um (os mesmos tokens por passo). 12.400 passos = ~6,5 bilhões.
    "colab_500m": dict(
        block_size=2048, embed_size=1280, heads=20, layers=24, dropout=0.0, rope=True,
        vocab_size=24000, batch_size=4, accum=64, learning_rate=3e-4, tokenizer_mb=1500,
        max_steps=12400, warmup_steps=600, eval_every=250, eval_iters=20, patience=8,
    ),
    # Modelo maior (~14M): use se o train.py mostrar 30M+ tokens.
    "colab_big": dict(
        block_size=256, embed_size=384, heads=6, layers=6, dropout=0.15,
        vocab_size=8000, batch_size=64, learning_rate=6e-4,
        max_steps=15000, warmup_steps=500, eval_every=500, eval_iters=40, patience=6,
    ),
}


def _mini(n):
    """Modelos de 50 mil a 5 milhões, para medir a fluência de modelos minúsculos: vocabulário e janela menores (com os
    8 mil tokens de sempre, só a tabela de palavras já passaria de 2 milhões) e cabeças de 16 a 32 dimensões."""
    vocab = 8000 if n >= 4e6 else 4000 if n >= 1.2e6 else 2000 if n >= 3e5 else 1000
    opcoes = []
    for d in range(32, 257, 16):
        for camadas in range(2, 9):
            total = 12 * d * d * camadas + vocab * d
            # o tamanho pedido em primeiro lugar (erros até 3% empatam), depois a profundidade mais equilibrada
            ideal = min(8, max(2, round(4 + 2 * math.log10(n / 1e6))))
            opcoes.append((max(0.03, abs(total - n) / n), abs(camadas - ideal), d, camadas))
    d, camadas = min(opcoes)[2:]
    cabecas = max(2, d // 32) if d % 32 == 0 else 2
    return dict(block_size=256, embed_size=d, heads=cabecas, layers=camadas, dropout=0.0, rope=True, vocab_size=vocab,
                batch_size=64, accum=1, learning_rate=2e-3 if n < 1e6 else 1e-3, tokenizer_mb=300, conversas_repeat=1,
                max_steps=8000, warmup_steps=400, eval_every=250, eval_iters=40, patience=8)


def sob_medida(milhoes):
    """O preset "sob_medida" (barrinhas do app): um modelo de ~N milhões de parâmetros. Escolhe largura, profundidade,
    janela, vocabulário, lote e taxa; o número de passos vem dos tokens pedidos (train.py --tokens-bilhoes).
    A profundidade cresce devagar com o tamanho; em 100M e 200M dá as mesmas medidas dos presets colab_100m/200m."""
    n = float(milhoes) * 1e6
    if not 5e4 <= n <= 1e9:
        raise ValueError("parâmetros: entre 50 mil e 1000 milhões")
    if n < 5e6:
        return _mini(n)
    vocab = 8000 if n < 20e6 else 16000 if n < 60e6 else 24000
    block = 512 if n < 20e6 else 1024 if n < 60e6 else 2048
    camadas_ideal = min(24, max(6, round(8 + 6 * math.log10(n / 1e7))))
    opcoes = []
    for d in range(256, 1537, 128):
        camadas = round((n - vocab * d) / (12 * d * d))
        if 4 <= camadas <= 32:
            opcoes.append((abs(camadas - camadas_ideal), abs(12 * d * d * camadas + vocab * d - n), d, camadas))
    d, camadas = min(opcoes)[2:] if opcoes else (256, 4)
    lote = 64 if n < 60e6 else 16 if n < 150e6 else 8 if n < 300e6 else 4
    por_passo = 131072 if block == 512 else 262144
    return dict(block_size=block, embed_size=d, heads=d // 64, layers=camadas, dropout=0.0, rope=True,
                vocab_size=vocab, batch_size=lote, accum=max(1, por_passo // (lote * block)),
                learning_rate=6e-4 if n < 60e6 else 5e-4 if n < 150e6 else 3e-4, tokenizer_mb=1500,
                conversas_repeat=1, max_steps=8000, warmup_steps=400, eval_every=250, eval_iters=40, patience=8)
