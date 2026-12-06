"""Recupera o pré-treino (ou o modelo de chat) e o tokenizer de um backup do app, de volta para o PyTorch.

    python tools/recuperar_do_app.py <backup.zip ou pasta> --saida checkpoints [--modelo base|chat]

O app guarda cada versão num formato próprio (android/exportar_modelo.py): os pesos em float16 (`base.bin` = o
pré-treino, usado em "completar texto"; `chat.bin` = o fine-tuning) e o vocabulário num `tokenizer.txt`. Um backup
exportado ou publicado pelo app (Versões e backups → Exportar/Publicar; os releases do GitHub) tem esses arquivos em
`arquivos/`. Este script faz o caminho de volta:
  saida/pretrain_best.pt   pesos (os float16 viram float32: o modelo é o mesmo, com a precisão do arquivo do app)
  saida/tokenizer.json     o mesmo tokenizer BPE byte-level do train.py (vocabulário, merges e tokens especiais)
Serve para partir de um modelo cuja pasta no Drive foi apagada ou sobrescrita (célula 1, PARTIR_DE = nome do release).
"""

import argparse
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

MAGIC = b"LAIKA001"
MAGIC_ROPE = b"LAIKA002"


def nomes_dos_tensores(camadas, rope=False):
    """A mesma ordem do exportar_modelo.tensor_order (repetida aqui para não precisar do torch para ler)."""
    nomes = ["tok_emb.weight"] if rope else ["tok_emb.weight", "pos_emb.weight"]
    for i in range(camadas):
        p = f"blocks.{i}."
        nomes += [p + "ln1.weight", p + "ln1.bias", p + "attn.qkv.weight", p + "attn.proj.weight",
                  p + "ln2.weight", p + "ln2.bias", p + "ff.net.0.weight", p + "ff.net.0.bias",
                  p + "ff.net.2.weight", p + "ff.net.2.bias"]
    return nomes + ["ln_f.weight", "ln_f.bias"]


def formato(nome, vocab, bloco, dim):
    if nome == "tok_emb.weight":
        return (vocab, dim)
    if nome == "pos_emb.weight":
        return (bloco, dim)
    if nome.endswith("attn.qkv.weight"):
        return (3 * dim, dim)
    if nome.endswith("attn.proj.weight"):
        return (dim, dim)
    if nome.endswith("ff.net.0.weight"):
        return (4 * dim, dim)
    if nome.endswith("ff.net.0.bias"):
        return (4 * dim,)
    if nome.endswith("ff.net.2.weight"):
        return (dim, 4 * dim)
    return (dim,)  # LayerNorm e o bias da segunda camada do feed-forward


def ler_bin(dados):
    """(config, {nome: array float32}, val_loss, step) de um .bin do app."""
    magic = dados[:8]
    if magic not in (MAGIC, MAGIC_ROPE):
        raise SystemExit("Não é um arquivo de pesos do app (LAIKA001/LAIKA002).")
    rope = magic == MAGIC_ROPE
    vocab, bloco, dim, cabecas, camadas = struct.unpack_from("<5i", dados, 8)
    pos, theta = 28, 10000.0
    if rope:
        (theta,) = struct.unpack_from("<f", dados, pos)
        pos += 4
    pesos = {}
    for nome in nomes_dos_tensores(camadas, rope):
        forma = formato(nome, vocab, bloco, dim)
        n = int(np.prod(forma))
        pesos[nome] = np.frombuffer(dados, dtype="<f2", count=n, offset=pos).astype(np.float32).reshape(forma)
        pos += 2 * n
    val, step = float("nan"), -1
    if dados[pos:pos + 4] == b"INFO":
        val, step, _ = struct.unpack_from("<dqb", dados, pos + 4)
    elif pos != len(dados):
        raise SystemExit(f"Tamanho inesperado: sobraram {len(dados) - pos} bytes depois dos pesos.")
    config = {"vocab_size": vocab, "block_size": bloco, "embed_size": dim, "heads": cabecas, "layers": camadas,
              "dropout": 0.1}
    if rope:
        config.update(rope=True, rope_theta=theta, dropout=0.0)
    # O dropout não vai no arquivo do app: usa o do preset com as mesmas medidas, se houver.
    try:
        from config import PRESETS
        for p in PRESETS.values():
            if all(p.get(k) == config[k] for k in ("vocab_size", "block_size", "embed_size", "heads", "layers")) \
                    and bool(p.get("rope")) == rope:
                config["dropout"] = p.get("dropout", config["dropout"])
                break
    except ImportError:
        pass
    return config, pesos, val, step


def tokenizer_json(texto):
    """O tokenizer.json (texto) a partir do tokenizer.txt do app."""
    from tokenizers import Tokenizer, decoders, models, pre_tokenizers
    linhas = texto.split("\n")
    i = 0

    def secao(nome):
        nonlocal i
        cabeca, n = linhas[i].split(" ")
        if cabeca != nome:
            raise SystemExit(f"tokenizer.txt: esperava a seção {nome!r} e achei {cabeca!r}")
        itens = linhas[i + 1:i + 1 + int(n)]
        i += 1 + int(n)
        return itens

    vocab = secao("vocab")
    especiais = secao("special")
    merges = [tuple(m.split(" ")) for m in secao("merges")]
    tok = Tokenizer(models.BPE(vocab={t: k for k, t in enumerate(vocab)}, merges=merges, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tok.decoder = decoders.ByteLevel()
    tok.add_special_tokens(especiais)
    for t in especiais:
        if tok.token_to_id(t) != vocab.index(t):
            raise SystemExit(f"O token especial {t} mudou de id ao recriar o tokenizer.")
    return tok.to_str(pretty=True)


def abrir(origem):
    """{nome: bytes} de um backup do app: .zip ou pasta (com ou sem a subpasta arquivos/)."""
    origem = Path(origem)
    if origem.is_dir():
        base = origem / "arquivos" if (origem / "arquivos").is_dir() else origem
        return {p.name: p.read_bytes() for p in base.iterdir() if p.is_file()}
    with zipfile.ZipFile(origem) as z:
        return {Path(n).name: z.read(n) for n in z.namelist() if Path(n).name in ("base.bin", "chat.bin",
                                                                               "tokenizer.txt")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("origem", help="backup do app (.zip) ou pasta com base.bin/chat.bin e tokenizer.txt")
    ap.add_argument("--saida", default="checkpoints")
    ap.add_argument("--modelo", choices=["base", "chat"], default="base",
                    help="base = o pré-treino (o padrão, para um fine-tuning novo); chat = o fine-tuning")
    args = ap.parse_args()
    import torch
    from model import build_model

    arquivos = abrir(args.origem)
    for falta in (f"{args.modelo}.bin", "tokenizer.txt"):
        if falta not in arquivos:
            raise SystemExit(f"O backup não tem {falta} (tem: {', '.join(sorted(arquivos)) or 'nada'}).")
    config, pesos, val, step = ler_bin(arquivos[f"{args.modelo}.bin"])
    estado = {k: torch.from_numpy(v.copy()) for k, v in pesos.items()}
    estado["head.weight"] = estado["tok_emb.weight"]  # pesos compartilhados (o app guarda uma vez só)
    modelo = build_model(config)
    modelo.load_state_dict(estado)  # confere nomes e formatos
    saida = Path(args.saida)
    saida.mkdir(parents=True, exist_ok=True)
    nome = "pretrain_best.pt" if args.modelo == "base" else "finetuned.pt"
    ckpt = {"model": modelo.state_dict(), "config": config, "step": step,
            "val_loss": None if val != val else val, "recuperado_do_app": True}
    if args.modelo == "chat":
        ckpt["finetuned"] = True
    torch.save(ckpt, saida / nome)
    (saida / "tokenizer.json").write_text(tokenizer_json(arquivos["tokenizer.txt"].decode("utf-8")), encoding="utf-8")
    n = sum(p.numel() for p in modelo.parameters())
    print(f"{nome}: {n / 1e6:.1f}M parâmetros, {config['embed_size']} dim, {config['layers']} camadas, contexto "
          f"{config['block_size']}, val loss {val:.3f}, step {step}; tokenizer.json com {config['vocab_size']} tokens "
          f"-> {saida}")


if __name__ == "__main__":
    main()
