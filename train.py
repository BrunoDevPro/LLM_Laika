"""Pré-treinamento: aprende português a partir dos textos em data/books, data/wiki e data/modern
(e, para os modelos grandes, data/carolina e data/gigaverbo, baixados pelo prepare_data.py; e data/conversas, as
conversas no formato do chat, para os modelos de conversa: prepare_data.py --conversas-pretreino)."""

import argparse
import hashlib
import shutil
import json
import math
import os
import contextlib
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
import torch.distributed as dist
import torch.utils.checkpoint
from tokenizers import Tokenizer, models, pre_tokenizers, decoders, trainers

import queue
import threading

import acelerador
from config import PRESETS, sob_medida
from data_utils import SPECIAL_TOKENS, EOT_TOKEN, UNK_TOKEN
from model import RECALCULAR_ACIMA, build_model

parser = argparse.ArgumentParser()
parser.add_argument("--preset", default="tiny", choices=[*PRESETS, "sob_medida"])
parser.add_argument("--parametros-milhoes", type=float, default=200,
                    help="preset sob_medida: tamanho do modelo, em milhões de parâmetros")
parser.add_argument("--tokens-bilhoes", type=float, default=2.5,
                    help="preset sob_medida: tokens de treino, em bilhões (define o número de passos)")
parser.add_argument("--books", nargs="+",
                    default=["data/books", "data/wiki", "data/modern", "data/carolina", "data/gigaverbo",
                             "data/conversas"],
                    help="pastas com .txt para o pré-treino (as que não existirem são ignoradas)")
parser.add_argument("--dados-tokens", type=int, default=None,
                    help="preparar só ~N tokens dos textos, a mesma fração do começo de cada arquivo (0 = todos; no "
                         "sob_medida, o padrão é o pedido em --tokens-bilhoes)")
parser.add_argument("--tokenizer", default=None,
                    help="usa este tokenizer.json em vez de treinar um (para comparar modelos com o mesmo vocabulário)")
parser.add_argument("--modern-repeat", type=int, default=3,
                    help="quantas vezes os textos de data/modern entram no treino (são poucos e modernos)")
parser.add_argument("--conversas-repeat", type=int, default=None,
                    help="quantas vezes data/conversas entra no treino (padrão: o do preset; 0 = fica de fora, o "
                         "padrão dos presets sem conversas_repeat, para a pasta compartilhada no Drive não mudar os "
                         "dados de outro modelo)")
parser.add_argument("--qa", default="data/qa")
parser.add_argument("--out", default="checkpoints")
parser.add_argument("--max-steps", type=int, default=None)
parser.add_argument("--lr", type=float, default=None,
                    help="taxa de aprendizado máxima (padrão: a do preset; ao estender um pré-treino que já "
                         "terminou, 60%% dela)")
parser.add_argument("--batch-size", type=int, default=None, help="troca o lote do preset (testes rápidos)")
parser.add_argument("--accum", type=int, default=None,
                    help="troca a acumulação de gradiente (ex.: faltou memória na GPU: --batch-size 8 --accum 16)")
parser.add_argument("--tokenizer-mb", type=float, default=None,
                    help="treina o tokenizer numa amostra de N MB, equilibrada entre as pastas (0 = todos os textos)")
parser.add_argument("--compile", action="store_true", help="usa torch.compile (GPU; mais rápido depois de compilar)")
parser.add_argument("--micro-lote", default=None,
                    help="exemplos por passada na GPU, com a acumulação ajustada para os mesmos tokens por passo: um "
                         "número, ou \"auto\" (o dobro do preset; se faltar memória, volta sozinho para a metade). "
                         "Com ele, a perda é calculada em pedaços, o que libera a memória dos logits")
parser.add_argument("--eval-iters", type=int, default=None, help="troca o nº de lotes da validação")
parser.add_argument("--eval-every", type=int, default=None, help="troca de quantos em quantos passos validar")
parser.add_argument("--tokens-dir", default="data/tokens",
                    help="onde guardar os textos já tokenizados (uint16 em disco, lidos com memmap)")
parser.add_argument("--tokens-backup", default=None,
                    help="pasta (ex.: no Drive) para guardar uma cópia dos tokens: numa máquina nova, copiar de "
                         "volta é mais rápido do que tokenizar bilhões de tokens de novo")
parser.add_argument("--so-tokenizar", action="store_true",
                    help="treina o tokenizer e tokeniza os textos (em --out e --tokens-dir) e para: prepara os dados "
                         "numa máquina sem acelerador (ex.: kaggle/dados.ipynb) para treinar em outra")
parser.add_argument("--tokens-prontos", default=None,
                    help="pasta com tokenizer.json e tokens/ prontos (de --so-tokenizar): treina sem os textos")
parser.add_argument("--horas", type=float, default=None,
                    help="para depois de N horas, guardando o ponto de retomada (pretrain_last.pt): a próxima "
                         "execução continua com --resume (ex.: o Kaggle para a TPU em 9 h)")
parser.add_argument("--resume", action="store_true",
                    help="continua: retoma um treino interrompido (pretrain_last.pt) do ponto em que parou, "
                         "ou parte dos pesos do pretrain_best.pt com um agendamento novo")
args = parser.parse_args()

dados_tokens = args.dados_tokens  # 0 = todos os textos
if args.preset == "sob_medida":
    cfg = sob_medida(args.parametros_milhoes)
    alvo_tokens = args.tokens_bilhoes * 1e9
    # Poucos tokens (experimentos com menos de ~10 por parâmetro): passos menores, senão o treino teria meia dúzia
    # de ajustes dos pesos. Primeiro menos acumulação, depois lote menor (no mínimo 8 exemplos).
    bloco = cfg["block_size"]
    while cfg["accum"] > 1 and alvo_tokens / (cfg["batch_size"] * cfg["accum"] * bloco) < 1000:
        cfg["accum"] //= 2
    while cfg["batch_size"] > 8 and alvo_tokens / (cfg["batch_size"] * cfg["accum"] * bloco) < 300:
        cfg["batch_size"] //= 2
    passo_tokens = cfg["batch_size"] * cfg["accum"] * bloco
    passos = max(20, round(alvo_tokens / passo_tokens))
    cfg.update(max_steps=passos, warmup_steps=min(1000, max(10, passos // 20)),
               eval_every=max(10, min(500, passos // 20)))
    if dados_tokens is None:  # só o necessário: o que o treino vai ler (com PASSOS, passos x tokens por passo)
        dados_tokens = int(args.max_steps * passo_tokens if args.max_steps else alvo_tokens)
else:
    cfg = dict(PRESETS[args.preset])
cfg.setdefault("accum", 1)
cfg["preset"] = args.preset
for chave, valor in [("max_steps", args.max_steps), ("batch_size", args.batch_size), ("eval_iters", args.eval_iters),
                     ("eval_every", args.eval_every), ("accum", args.accum), ("learning_rate", args.lr)]:
    if valor:
        cfg[chave] = valor
# Pastas que entram mais de uma vez: data/modern (poucos textos, modernos) e data/conversas (modelos de conversa).
REPETIR = {"modern": args.modern_repeat,
           "conversas": args.conversas_repeat if args.conversas_repeat is not None else cfg.get("conversas_repeat", 0)}
ARQUITETURA = ("vocab_size", "block_size", "embed_size", "heads", "layers", "rope")

out_dir = Path(args.out)
out_dir.mkdir(exist_ok=True)
tokenizer_path = out_dir / "tokenizer.json"
best_path = out_dir / "pretrain_best.pt"
last_path = out_dir / "pretrain_last.pt"

# Vários aceleradores na mesma máquina (torchrun: os 8 chips da TPU v5e-8 do Kaggle, as 2 T4): um processo por
# acelerador, cada um com uma parte do lote, e os gradientes somados entre eles (DistributedDataParallel). Os tokens
# por passo são os mesmos de um acelerador só (a acumulação é dividida entre os processos).
MUNDO, RANK, LOCAL = (int(os.environ.get(k, padrao)) for k, padrao in
                      (("WORLD_SIZE", "1"), ("RANK", "0"), ("LOCAL_RANK", "0")))
# LAIKA_DDP=1: usa o caminho de vários processos mesmo com um só (testes).
distribuido, principal = MUNDO > 1 or os.environ.get("LAIKA_DDP") == "1", int(os.environ.get("RANK", "0")) == 0
device = acelerador.escolher()  # cuda, tpu (TorchTPU, na v6e-1/v5e-1 do Colab) ou cpu
use_cuda = device == "cuda"
# O roteiro do Kaggle diz qual acelerador tem de ser: sem isto, uma TPU que falhasse ao iniciar deixaria o treino cair
# calado para o processador e gastar a sessão inteira nele.
if os.environ.get("LAIKA_EXIGIR") not in (None, "", device):
    raise SystemExit(f"Era para treinar em {os.environ['LAIKA_EXIGIR']}, mas só há {device}.")
if distribuido:
    if use_cuda:
        torch.cuda.set_device(LOCAL)  # "cuda" passa a ser a GPU deste processo
    # Na TPU, cada processo já fica preso a um chip (TorchTPU); o backend "tpu_dist" soma os gradientes entre eles.
    dist.init_process_group(backend={"cuda": "nccl", "tpu": "tpu_dist"}.get(device, "gloo"))
    if not principal:
        sys.stdout = open(os.devnull, "w")  # só o processo 0 escreve no registro (e grava os arquivos)
use_amp = device != "cpu"
# bf16 na TPU e na A100/L4/H100 (não precisa do GradScaler); fp16 na T4.
bf16 = acelerador.usa_bf16(device)
amp_dtype = torch.bfloat16 if bf16 else torch.float16
if use_cuda:
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
print("Dispositivo:", acelerador.nome(device), "(bf16)" if bf16 else "(fp16)" if use_amp else "",
      f"× {MUNDO} processos" if distribuido else "")

book_files = []
for folder in ([] if args.tokens_prontos else args.books):
    if Path(folder).name in REPETIR and REPETIR[Path(folder).name] == 0:
        continue  # ex.: data/conversas num modelo que não é de conversa
    found = sorted(Path(folder).glob("*.txt"))
    if not found and folder in ("data/carolina", "data/gigaverbo", "data/conversas"):
        continue  # só existem se o prepare_data.py baixou
    size = sum(f.stat().st_size for f in found) / 1e6
    print(f"{folder}: {len(found)} arquivos ({size:.1f} MB)")
    book_files.extend(found)
if not book_files and not args.tokens_prontos:
    raise SystemExit(f"Nenhum .txt em {args.books}. Rode prepare_data.py ou coloque seus livros lá.")


# ---------- Tokenizer ----------
def amostra_tokenizer(files, mb, pasta):
    """Uma amostra de ~mb MB para treinar o tokenizer, dividida igualmente entre as pastas (a que tem menos
    texto entra inteira e o que sobra vai para as outras). Com 8 GB de texto, treinar o BPE em tudo gastaria
    dezenas de GB de RAM; e assim o português antigo dos livros não domina o vocabulário."""
    pasta.mkdir(parents=True, exist_ok=True)
    por_pasta = {}
    for f in files:
        por_pasta.setdefault(f.parent, []).append(f)
    tamanhos = {d: sum(f.stat().st_size for f in fs) for d, fs in por_pasta.items()}
    restante, faltam, saida = mb * 1e6, len(por_pasta), []
    for d in sorted(por_pasta, key=tamanhos.get):
        cota = min(tamanhos[d], restante / faltam)
        restante -= cota
        faltam -= 1
        por_arquivo = cota / len(por_pasta[d])
        destino = pasta / f"{d.name}.txt"
        with open(destino, "w", encoding="utf-8") as out:
            for f in por_pasta[d]:
                with open(f, encoding="utf-8", errors="ignore") as g:
                    texto = g.read(int(por_arquivo) + 1)
                if len(texto) > por_arquivo:
                    texto = texto[:texto.rfind("\n\n") if "\n\n" in texto else len(texto)]
                for especial in SPECIAL_TOKENS:  # as conversas têm <|user|>...; o tokenizer já os conhece
                    texto = texto.replace(especial, " ")
                out.write(texto + "\n\n")
        saida.append(destino)
        print(f"  amostra do tokenizer: {d} {cota / 1e6:,.0f} MB")
    return saida


if args.tokens_prontos:
    # Tokens prontos (de --so-tokenizar, em outra máquina): o tokenizer vem junto e fica também em --out, para o
    # fine-tuning e o export usarem o mesmo.
    tok_pronto = Path(args.tokens_prontos) / "tokenizer.json"
    # Só o processo 0 confere e copia: os outros liam o arquivo pela metade enquanto ele copiava, achavam que era de
    # outro treino e saíam (com os 8 chips, o treino morria no começo). A cópia aparece de uma vez.
    if principal:
        if tokenizer_path.exists() and tokenizer_path.read_bytes() != tok_pronto.read_bytes():
            raise SystemExit(f"{tokenizer_path} é de outro treino que os tokens de {args.tokens_prontos}: use outra "
                             "pasta em --out (ou apague-a) para começar do zero.")
        if not tokenizer_path.exists():
            out_dir.mkdir(parents=True, exist_ok=True)
            copia = tokenizer_path.with_suffix(".tmp")
            shutil.copy(tok_pronto, copia)
            os.replace(copia, tokenizer_path)
    tokenizer = Tokenizer.from_file(str(tok_pronto))
    print("Tokenizer e tokens prontos de", args.tokens_prontos)
elif args.resume and tokenizer_path.exists():
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    print("Tokenizer carregado de", tokenizer_path)
elif distribuido:
    raise SystemExit("Com vários processos (torchrun), o tokenizer e os tokens precisam estar prontos: rode antes com "
                     "--so-tokenizar (um processo só) e use --tokens-prontos.")
elif args.tokenizer:
    tokenizer = Tokenizer.from_file(args.tokenizer)
    if Path(args.tokenizer).resolve() != tokenizer_path.resolve():
        shutil.copy(args.tokenizer, tokenizer_path)
    print(f"Tokenizer de {args.tokenizer} ({tokenizer.get_vocab_size()} tokens)")
else:
    tokenizer = Tokenizer(models.BPE(unk_token=UNK_TOKEN))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=cfg["vocab_size"],
        special_tokens=SPECIAL_TOKENS,
        initial_alphabet=pre_tokenizers.ByteLevel.alphabet(),
    )
    qa_files = sorted(Path(args.qa).glob("*.txt")) if Path(args.qa).exists() else []
    amostra_mb = args.tokenizer_mb if args.tokenizer_mb is not None else cfg.get("tokenizer_mb", 0)
    total_mb = sum(f.stat().st_size for f in book_files) / 1e6
    if amostra_mb and total_mb > amostra_mb:
        pasta_amostra = out_dir / "_amostra_tokenizer"
        arquivos = amostra_tokenizer(book_files, amostra_mb, pasta_amostra)
        tokenizer.train([str(p) for p in arquivos + qa_files], trainer)
        shutil.rmtree(pasta_amostra, ignore_errors=True)
    else:
        tokenizer.train([str(p) for p in book_files + qa_files], trainer)
    tokenizer.save(str(tokenizer_path))
    print("Tokenizer treinado e salvo em", tokenizer_path)

cfg["vocab_size"] = tokenizer.get_vocab_size()
eot_id = tokenizer.token_to_id(EOT_TOKEN)


# ---------- Dados: tokens em disco ----------
# Validação = os últimos 5% de CADA arquivo (antes era só o fim do último livro, o que media um
# livro só). Os tokens vão para dois arquivos uint16 (treino e validação) lidos com np.memmap:
# com 1 milhão de artigos (~450 M tokens) eles não caberiam na RAM como antes. Se os textos e o
# tokenizer não mudaram, os arquivos da execução anterior são reaproveitados.
def assinatura(files):
    h = hashlib.sha1(tokenizer_path.read_bytes())
    h.update(f"repeat={args.modern_repeat}".encode())
    if REPETIR["conversas"] not in (0, 1):
        h.update(f"conversas={REPETIR['conversas']}".encode())
    if dados_tokens:
        h.update(f"tokens={dados_tokens}".encode())
    for f in files:
        h.update(f"{f.parent.name}/{f.name}:{f.stat().st_size}\n".encode())
    return h.hexdigest()[:16]


def pedacos(texto, tamanho=1 << 20):
    """Textos grandes em pedaços de ~1 MB, cortados no fim de um parágrafo."""
    if len(texto) <= 8 << 20:
        return [texto]
    partes, ini = [], 0
    while ini < len(texto):
        fim = texto.find("\n\n", ini + tamanho)
        fim = len(texto) if fim < 0 else fim + 2
        partes.append(texto[ini:fim])
        ini = fim
    return partes


def fracao_dos_textos(files, alvo):
    """Que fração do começo de cada arquivo dá ~alvo tokens de treino (os 5% de validação à parte). A medida de
    tokens por byte sai de uma amostra de cada pasta, porque o português de cada fonte rende diferente."""
    por_pasta = {}
    for f in files:
        por_pasta.setdefault(f.parent.name, []).append(f)
    total, bytes_por_char = 0.0, {}
    for nome, arquivos in por_pasta.items():
        passo = max(1, len(arquivos) // 5)
        textos = []
        for f in arquivos[::passo][:5]:
            with open(f, encoding="utf-8", errors="ignore") as g:
                textos.append(g.read(100_000))
        n_bytes = sum(len(t.encode("utf-8")) for t in textos)
        n_tokens = sum(len(e.ids) for e in tokenizer.encode_batch(textos))
        bytes_por_char[nome] = n_bytes / max(1, sum(map(len, textos)))
        total += sum(f.stat().st_size for f in arquivos) * n_tokens / max(1, n_bytes) * max(1, REPETIR.get(nome, 1))
    return min(1.0, alvo / 0.95 / max(1.0, total)), bytes_por_char


def ler_texto(path, fracao=1.0, bytes_por_char=None):
    """O arquivo inteiro ou o começo dele (fracao), cortado no fim de um parágrafo ou de uma linha."""
    if fracao >= 1.0:
        return path.read_text(encoding="utf-8")
    n = max(200, int(path.stat().st_size * fracao / (bytes_por_char or {}).get(path.parent.name, 1.0)))
    with open(path, encoding="utf-8") as g:
        texto = g.read(n + 1)
    if len(texto) <= n:
        return texto
    texto = texto[:n]
    for marca in ("\n\n", "\n", " "):
        fim = texto.rfind(marca)
        if fim > n // 2:
            return texto[:fim]
    return texto


def grupos_para_tokenizar(files, fracao=1.0, bytes_por_char=None, max_chars=32 << 20, max_arquivos=16):
    """Junta arquivos em grupos de até 16 arquivos ou ~32 milhões de caracteres: (arquivos, textos, nº de pedaços)."""
    grupo, textos, partes, chars = [], [], [], 0
    for path in files:
        p = pedacos(ler_texto(path, fracao, bytes_por_char))
        grupo.append(path)
        textos += p
        partes.append(len(p))
        chars += sum(len(t) for t in p)
        if len(grupo) >= max_arquivos or chars >= max_chars:
            yield grupo, textos, partes
            grupo, textos, partes, chars = [], [], [], 0
    if grupo:
        yield grupo, textos, partes


def tokens_prontos(pasta):
    """Os tokens gravados por --so-tokenizar (o .json de um treino e os dois .bin), sem precisar dos textos."""
    pasta = pasta / "tokens" if (pasta / "tokens").is_dir() else pasta
    metas = [m for m in pasta.glob("*.json") if (pasta / (m.stem + "_treino.bin")).exists()]
    if len(metas) != 1:
        raise SystemExit(f"Esperava os tokens de um treino em {pasta} (um .json e os .bin); achei {len(metas)}.")
    info, sig = json.loads(metas[0].read_text()), metas[0].stem
    print(f"Tokens prontos em {pasta} ({sig}): {info['treino']:,} de treino, {info['val']:,} de validação.")
    return (np.memmap(pasta / f"{sig}_treino.bin", dtype=info["dtype"], mode="r"),
            np.memmap(pasta / f"{sig}_val.bin", dtype=info["dtype"], mode="r"))


def tokenizar_para_disco(files, pasta):
    pasta.mkdir(parents=True, exist_ok=True)
    sig = assinatura(files)
    meta, treino, val = pasta / f"{sig}.json", pasta / f"{sig}_treino.bin", pasta / f"{sig}_val.bin"
    copia = Path(args.tokens_backup) if args.tokens_backup else None
    if not (meta.exists() and treino.exists() and val.exists()) and copia and (copia / meta.name).exists():
        print(f"Copiando os tokens já calculados de {copia}...", flush=True)
        for f in (treino, val, meta):  # o .json por último: só vale se os .bin chegaram inteiros
            shutil.copy(copia / f.name, f)
    if meta.exists() and treino.exists() and val.exists():
        print(f"Tokens já calculados em {pasta} ({sig}).")
    elif distribuido:
        raise SystemExit(f"Os tokens destes textos ainda não estão em {pasta}: com vários processos, tokenize antes "
                         "com um processo só (--so-tokenizar).")
    else:
        for antigo in pasta.iterdir():  # caches de outros textos/tokenizers só ocupam espaço
            if not antigo.name.startswith(sig):
                antigo.unlink()
        dtype = np.uint16 if tokenizer.get_vocab_size() <= 65535 else np.uint32
        n_treino = n_val = feitos = avisado = 0
        inicio = ultimo_aviso = time.time()
        fracao, bytes_por_char = 1.0, None
        if dados_tokens:
            fracao, bytes_por_char = fracao_dos_textos(files, dados_tokens)
            print(f"Preparando ~{dados_tokens / 1e6:,.1f} milhões de tokens: {100 * fracao:.3g}% do começo de cada "
                  "arquivo." if fracao < 1 else
                  f"Pedidos {dados_tokens / 1e6:,.0f} milhões de tokens, mais do que os textos têm: entram todos.")
        with open(treino, "wb") as ft, open(val, "wb") as fv:
            for grupo, textos, partes in grupos_para_tokenizar(files, fracao, bytes_por_char):
                # encode_batch tokeniza em paralelo. Arquivos pequenos vão inteiros (os mesmos tokens de antes);
                # os grandes (Carolina, GigaVerbo) vão em pedaços de ~1 MB, para não gastar dezenas de GB de RAM.
                codigos = tokenizer.encode_batch(textos)
                k = 0
                for path, n_partes in zip(grupo, partes):
                    ids = np.concatenate([np.asarray(enc.ids, dtype=dtype) for enc in codigos[k:k + n_partes]]
                                         + [np.array([eot_id], dtype=dtype)])
                    k += n_partes
                    cut = int(len(ids) * 0.95)
                    repeat = REPETIR.get(path.parent.name, 1)
                    for _ in range(max(1, repeat)):
                        ft.write(ids[:cut].tobytes())
                    fv.write(ids[cut:].tobytes())
                    n_treino += cut * max(1, repeat)
                    n_val += len(ids) - cut
                feitos += len(grupo)
                if feitos - avisado >= 160 or feitos == len(files) or time.time() - ultimo_aviso > 60:
                    avisado, ultimo_aviso = feitos, time.time()
                    print(f"  tokenizados {feitos}/{len(files)} arquivos ({n_treino:,} tokens, "
                          f"{time.time() - inicio:.0f}s)", flush=True)
        meta.write_text(json.dumps({"treino": n_treino, "val": n_val, "dtype": np.dtype(dtype).name}))
        if copia:
            copia.mkdir(parents=True, exist_ok=True)
            for antigo in copia.iterdir():
                if not antigo.name.startswith(sig):
                    antigo.unlink()
            print(f"Guardando uma cópia dos tokens em {copia}...", flush=True)
            for f in (treino, val, meta):
                shutil.copy(f, copia / f.name)
    info = json.loads(meta.read_text())
    return (np.memmap(treino, dtype=info["dtype"], mode="r"), np.memmap(val, dtype=info["dtype"], mode="r"))


block = cfg["block_size"]
# Micro-lote: com a perda em pedaços, os logits do lote inteiro (ex.: 8 × 2048 × 24 mil em float32 = 1,5 GB) não
# ficam na memória, e cabe um lote maior com menos acumulação (a GPU fica mais ocupada a cada passada). Os tokens por
# passo (batch_size × accum) não mudam, então a conta do treino é a mesma; só a forma de dividir o trabalho muda.
tokens_lote = cfg["batch_size"] * cfg["accum"]
perda_pedacos = False
micro_auto = bool(args.micro_lote) and str(args.micro_lote).lower() == "auto" and use_cuda and not distribuido
if args.micro_lote and device != "cpu" and not (str(args.micro_lote).lower() == "auto" and not micro_auto):
    # "auto" (o dobro, voltando para a metade se faltar memória) só com uma GPU; na TPU e com vários processos, um
    # número (ex.: --micro-lote 2 na v5e, que tem 16 GB por chip).
    alvo = cfg["batch_size"] * 2 if micro_auto else int(args.micro_lote)
    alvo = max(1, min(alvo, tokens_lote))
    while tokens_lote % alvo:  # precisa dividir o lote efetivo
        alvo -= 1
    cfg["batch_size"], cfg["accum"], perda_pedacos = alvo, tokens_lote // alvo, True
    print(f"Micro-lote {cfg['batch_size']} × acumulação {cfg['accum']} (perda em pedaços)")
if device == "tpu":
    # Na TPU a perda também é calculada em pedaços: os logits do lote inteiro (16 × 2048 × 24 mil = 2,9 GB) somados ao
    # resto estouravam os 32 GB da v6e. Sem um micro-lote numérico pedido, metade do lote com o dobro da acumulação
    # (os mesmos tokens por passo); vale também por chip na v5e-8 do Kaggle, que tem 16 GB em cada um.
    perda_pedacos = True
    if not str(args.micro_lote or "").isdigit() and cfg["batch_size"] > 1:
        cfg["batch_size"] //= 2
        cfg["accum"] = tokens_lote // cfg["batch_size"]
        print(f"TPU: micro-lote {cfg['batch_size']} × acumulação {cfg['accum']} (perda em pedaços)")
if distribuido:
    # A acumulação do preset é para um acelerador só: dividida entre os processos, os tokens por passo não mudam.
    if cfg["accum"] % MUNDO:
        print(f"Aviso: acumulação {cfg['accum']} não divide por {MUNDO} processos; arredondada.")
    cfg["accum"] = max(1, round(cfg["accum"] / MUNDO))
cfg["mundo"] = MUNDO
if args.tokens_prontos:
    train_data, val_data = tokens_prontos(Path(args.tokens_prontos))
else:
    train_data, val_data = tokenizar_para_disco(book_files, Path(args.tokens_dir))
if args.so_tokenizar:
    print(f"Pronto: tokenizer em {tokenizer_path} e {len(train_data):,} tokens de treino + {len(val_data):,} de "
          f"validação em {args.tokens_dir}.")
    sys.exit(0)
if len(val_data) < block * 10 or len(train_data) < block * 100:
    raise SystemExit(f"Poucos dados ({len(train_data)} tokens). Adicione mais livros.")

# Parâmetros vs. tokens: regra prática ~20 tokens de treino por parâmetro.
model = build_model(cfg).para_dispositivo(device)
# torch.compile: o modelo compilado só faz as contas; os pesos salvos são os do model (mesmos tensores).
# Na TPU o TorchTPU já junta as operações sozinho (modo eager); o --compile fica só para a GPU.
n_params = model.num_params()
# LAIKA_RECALCULAR = 1 ou 0 força (o teste rápido do Kaggle liga num modelo pequeno, para exercitar o mesmo caminho).
model.recalcular = os.environ.get("LAIKA_RECALCULAR", "1" if n_params > RECALCULAR_ACIMA else "0") == "1"
if model.recalcular:
    print("Modelo grande: as camadas são recalculadas na volta (menos memória, ~25% mais lento).")
tokens_por_passo = cfg["batch_size"] * cfg["accum"] * block * MUNDO
print(f"Tokens: {len(train_data):,} | Parâmetros: {n_params:,} | "
      f"tokens/parâmetro: {len(train_data) / n_params:.3g} (ideal ≈ 20) | "
      f"{tokens_por_passo:,} tokens por passo, {cfg['max_steps']:,} passos "
      f"(~{tokens_por_passo * cfg['max_steps'] / max(1, len(train_data)):.1f} passadas pelos dados)")


def mesma_arquitetura(config):
    return all(bool(config.get(k)) == bool(cfg.get(k)) if k == "rope" else config.get(k) == cfg.get(k)
               for k in ARQUITETURA)


def descrever(config):
    return (f"preset {config.get('preset', '?')}: {config['embed_size']} dim, {config['layers']} camadas, "
            f"contexto {config['block_size']}, vocabulário {config['vocab_size']}")


def montar_lote(source, n, sorteio=np.random):
    """n trechos sorteados (no processador; com GPU, em memória fixada para a cópia não travar)."""
    starts = sorteio.integers(0, len(source) - block - 1, size=n) if hasattr(sorteio, "integers") else \
        sorteio.randint(0, len(source) - block - 1, size=n)
    x = torch.from_numpy(np.stack([source[i:i + block] for i in starts]).astype(np.int64))
    y = torch.from_numpy(np.stack([source[i + 1:i + block + 1] for i in starts]).astype(np.int64))
    return (x.pin_memory(), y.pin_memory()) if use_cuda else (x, y)


def para_dispositivo(xy):
    return tuple(t.to(device, non_blocking=use_cuda) for t in xy)


def get_batch(source):
    return para_dispositivo(montar_lote(source, cfg["batch_size"]))


class Antecipador:
    """Prepara os próximos lotes de treino numa thread, enquanto a GPU calcula o atual. Os sorteios vêm de um gerador
    próprio, semeado pelo passo de início: retomar o treino dá sempre a mesma sequência de lotes."""

    def __init__(self, source, n, semente):
        self.fila, self.parar = queue.Queue(maxsize=4), threading.Event()
        sorteio = np.random.default_rng(semente)

        def trabalhar():
            while not self.parar.is_set():
                lote = montar_lote(source, n, sorteio)
                while not self.parar.is_set():
                    try:
                        self.fila.put(lote, timeout=0.5)
                        break
                    except queue.Full:
                        continue

        self.thread = threading.Thread(target=trabalhar, daemon=True)
        self.thread.start()

    def proximo(self):
        return para_dispositivo(self.fila.get())

    def fechar(self):
        self.parar.set()
        self.thread.join(timeout=5)


class ComPerda(torch.nn.Module):
    """O modelo e a perda num módulo só (o DistributedDataParallel embrulha os dois). Com perda_pedacos, a saída (head)
    e a perda são calculadas em pedaços de tokens e refeitas no backward (checkpoint): os logits do lote inteiro nunca
    ficam guardados."""

    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, x, y):
        if not perda_pedacos:
            logits = self.m(x)
            return F.cross_entropy(logits.float().view(-1, logits.size(-1)), y.view(-1))
        h = self.m(x, so_estado=True)
        h, alvos = h.reshape(-1, h.size(-1)), y.reshape(-1)
        pedaco = 8192
        total = h.new_zeros((), dtype=torch.float32)
        for i in range(0, h.size(0), pedaco):
            total = total + torch.utils.checkpoint.checkpoint(
                lambda hh, yy: F.cross_entropy(self.m.head(hh).float(), yy, reduction="sum"),
                h[i:i + pedaco], alvos[i:i + pedaco], use_reentrant=False,
                preserve_rng_state=False)  # não há sorteio na saída (e a TPU pode não informar o estado do sorteio)
        return total / alvos.numel()


# torch.compile: o modelo compilado só faz as contas; os pesos salvos são os do model (mesmos tensores).
# Na TPU o TorchTPU já junta as operações sozinho (modo eager); o --compile fica só para a GPU.
avaliar_perda = ComPerda(model)
ddp = None
rodar_modelo = avaliar_perda
if distribuido:
    ddp = rodar_modelo = torch.nn.parallel.DistributedDataParallel(
        avaliar_perda, device_ids=[LOCAL] if use_cuda else None,
        gradient_as_bucket_view=True)  # sem uma segunda cópia dos gradientes (2 GB num modelo de 500M)
if args.compile and use_cuda and not model.recalcular:  # compilar e recalcular juntos nunca foi testado
    rodar_modelo = torch.compile(rodar_modelo)


def perda(x, y):
    return rodar_modelo(x, y)


def media_entre_processos(valor):
    """A mesma média em todos os processos (a validação e as decisões de parar não podem divergir)."""
    if not distribuido:
        return valor
    t = torch.tensor([float(valor)], device=device)
    dist.all_reduce(t)
    return t.item() / MUNDO


@torch.no_grad()
def evaluate():
    model.eval()
    losses = []
    for _ in range(cfg["eval_iters"]):
        x, y = get_batch(val_data)
        with torch.autocast(device_type=device, dtype=amp_dtype, enabled=use_amp):
            losses.append(avaliar_perda(x, y).item())
    model.train()
    return media_entre_processos(sum(losses) / len(losses))


# ---------- Otimizador ----------
decay = [p for p in model.parameters() if p.dim() >= 2]
no_decay = [p for p in model.parameters() if p.dim() < 2]
optimizer = torch.optim.AdamW(
    [{"params": decay, "weight_decay": 0.1}, {"params": no_decay, "weight_decay": 0.0}],
    lr=cfg["learning_rate"], betas=(0.9, 0.95),
    # Fundido: a atualização de todos os pesos num único kernel da GPU (~5% mais rápido; mesmos números).
    **({"fused": True} if use_cuda else {}),
    # Na TPU, um peso de cada vez: em grupo, o passo do AdamW copiava todos os pesos de uma vez na memória.
    **({"foreach": False} if device == "tpu" else {}),
)
scaler = torch.amp.GradScaler("cuda", enabled=use_cuda and not bf16)


def lr_at(step):
    if step < cfg["warmup_steps"]:
        return cfg["learning_rate"] * (step + 1) / cfg["warmup_steps"]
    progress = (step - cfg["warmup_steps"]) / max(1, cfg["max_steps"] - cfg["warmup_steps"])
    return cfg["learning_rate"] * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(progress, 1.0))))


# ---------- De onde começar ----------
start_step, best_val, evals_without_gain, retomado = 0, float("inf"), 0, False
if args.resume and last_path.exists():
    # No processador: o arquivo (pesos + otimizador, ~6 GB num modelo de 500M) não cabe junto com o modelo numa T4;
    # o load_state_dict abaixo copia cada parte para o acelerador.
    last = acelerador.abrir_retomada(last_path)
    if not mesma_arquitetura(last["config"]):
        raise SystemExit(f"O treino interrompido no Drive é do {descrever(last['config'])}. Para trocar de "
                         f"preset ({args.preset}), use MODO = \"do_zero\".")
    # O agendamento é sempre o do treino interrompido (passos, taxa, aquecimento, paciência, passos anteriores):
    # com outro PASSOS, a taxa de aprendizado saltaria no meio e, pior, se o passo salvo passasse do novo
    # número, o treino recomeçaria do zero e as horas já pagas seriam perdidas.
    salvo = last["config"]
    if args.max_steps and args.max_steps != salvo.get("max_steps"):
        print(f"Aviso: PASSOS = {args.max_steps} ignorado; o treino interrompido continua com os "
              f"{salvo.get('max_steps')} passos com que começou.")
    for k in ("max_steps", "learning_rate", "warmup_steps", "patience", "paciencia_desde",
              "passos_antes", "tokens_antes"):
        if k in salvo:
            cfg[k] = salvo[k]
    if last["step"] < cfg["max_steps"]:
        model.load_state_dict(last["model"])
        acelerador.carregar_otimizador(optimizer, last["optimizer"])
        # Vazio = salvo em bf16 (TPU, A100), que não usa o GradScaler: na T4 (fp16) ele começa do padrão.
        if last["scaler"]:
            scaler.load_state_dict(last["scaler"])
        start_step, best_val, evals_without_gain = last["step"], last["best_val"], last["evals_without_gain"]
        torch.set_rng_state(last["rng_torch"].cpu())
        np.random.set_state(last["rng_numpy"])
        random.setstate(last["rng_python"])
        if use_cuda and last.get("rng_cuda") is not None:
            torch.cuda.set_rng_state(last["rng_cuda"].cpu())
        retomado = True
        print(f"Retomando o treino interrompido no passo {start_step} de {cfg['max_steps']:,} "
              f"(melhor val loss até aqui {best_val:.4f}).")
    del last
if not retomado and args.resume and best_path.exists():
    ckpt = torch.load(best_path, map_location=acelerador.map_location(device), weights_only=False)
    if not mesma_arquitetura(ckpt["config"]):
        raise SystemExit(f"O pré-treino do Drive é do {descrever(ckpt['config'])}. Para trocar de preset "
                         f"({args.preset}), use MODO = \"do_zero\".")
    model.load_state_dict(ckpt["model"])
    # Estender um pré-treino que já terminou (ex.: com mais GigaVerbo): taxa menor (60%), senão o modelo
    # "desaprende" um pouco no começo; e a parada antecipada só conta depois de 1/4 dos passos, porque a perda
    # sobe um pouco com o novo aquecimento antes de voltar a cair (com a paciência normal, o treino pararia no
    # começo e as unidades gastas não dariam em nada). Os passos e tokens anteriores ficam somados no checkpoint.
    antes = ckpt["config"]
    cfg["learning_rate"] = args.lr or cfg["learning_rate"] * 0.6
    cfg["paciencia_desde"] = max(cfg["warmup_steps"] * 2, cfg["max_steps"] // 4)
    cfg["passos_antes"] = antes.get("passos_antes", 0) + ckpt.get("step", 0)
    cfg["tokens_antes"] = antes.get("tokens_antes", 0) + ckpt.get("step", 0) * antes.get("batch_size", 0) * \
        antes.get("accum", 1) * antes.get("block_size", 0) * antes.get("mundo", 1)
    print(f"Pesos carregados de {best_path} (val loss {ckpt['val_loss']:.4f}); estendendo com agendamento novo: "
          f"{cfg['max_steps']:,} passos, taxa máxima {cfg['learning_rate']:g}, parada antecipada só depois do "
          f"passo {cfg['paciencia_desde']:,} (já foram {cfg['passos_antes']:,} passos, "
          f"~{cfg['tokens_antes'] / 1e9:.2f} bilhão de tokens).")
    del ckpt


def gravar(dados, caminho):
    """Traz os tensores para o processador em TODOS os processos e só o 0 grava o arquivo. Na TPU, ler dados do
    acelerador num processo só trava os outros (os chips precisam andar juntos)."""
    if device == "tpu":
        dados = acelerador.para_cpu(dados)
    if principal:
        torch.save(dados, caminho)


def salvar_ultimo(step):
    """Estado completo (pesos, otimizador, passo, sorteios) para continuar se a sessão cair."""
    tmp = last_path.with_suffix(".tmp")
    gravar({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                       "scaler": scaler.state_dict(), "config": cfg, "step": step, "best_val": best_val,
                       "evals_without_gain": evals_without_gain, "rng_torch": torch.get_rng_state(),
                       "rng_numpy": np.random.get_state(), "rng_python": random.getstate(),
            "rng_cuda": torch.cuda.get_rng_state() if use_cuda else None}, tmp)
    if principal:
        os.replace(tmp, last_path)


# ---------- Treino ----------
start = time.time()
tokens_feitos, inicio_janela = 0, time.time()
model.train()
antecipador = Antecipador(train_data, cfg["batch_size"], [0, start_step, RANK])
limite = time.time() + args.horas * 3600 if args.horas else None
parou_por_tempo = False
# Além de a cada validação, o ponto de retomada é gravado de tempos em tempos: numa máquina lenta, 250 passos podem
# levar mais de uma hora, e uma queda perderia tudo isso.
SALVAR_A_CADA = float(os.environ.get("LAIKA_SALVAR_SEG") or 3600)
ultimo_salvo = time.time()

for step in range(start_step, cfg["max_steps"] + 1):
    for group in optimizer.param_groups:
        group["lr"] = lr_at(step)

    if (step % cfg["eval_every"] == 0 or step == cfg["max_steps"]) and not (retomado and step == start_step):
        val_loss = evaluate()
        marker = ""
        if val_loss < best_val:
            best_val, evals_without_gain, marker = val_loss, 0, "  <- melhor, salvo"
            gravar({"model": model.state_dict(), "config": cfg, "step": step, "val_loss": val_loss}, best_path)
        elif step >= cfg.get("paciencia_desde", 0):
            evals_without_gain += 1
        print(f"step {step:>6} | val loss {val_loss:.4f} (ppl {math.exp(val_loss):.0f}) | "
              f"{time.time() - start:.0f}s{marker}", flush=True)
        if evals_without_gain >= cfg["patience"]:
            print("Early stopping: a validação parou de melhorar.")
            break
        if step == cfg["max_steps"]:
            break
        salvar_ultimo(step)
        ultimo_salvo = time.time()

    # Limite de tempo (--horas): guarda o ponto de retomada e para. A decisão é a mesma em todos os processos.
    if limite and step % 10 == 0 and step > start_step:
        if media_entre_processos(1.0 if time.time() > limite else 0.0) > 0:
            salvar_ultimo(step)
            parou_por_tempo = True
            print(f"Limite de {args.horas:g} h: parado no passo {step:,} de {cfg['max_steps']:,}. Rode de novo com "
                  "--resume (MODO \"continuar\") para continuar daqui.", flush=True)
            break

    if step % 10 == 0 and step > start_step:
        if media_entre_processos(1.0 if time.time() - ultimo_salvo > SALVAR_A_CADA else 0.0) > 0:
            salvar_ultimo(step)
            ultimo_salvo = time.time()
            print(f"Ponto de retomada salvo no passo {step:,}.", flush=True)

    while True:
        optimizer.zero_grad(set_to_none=True)
        try:
            for micro in range(cfg["accum"]):  # acumulação: o lote efetivo é batch_size × accum (× processos)
                x, y = antecipador.proximo()
                # Com vários processos, os gradientes só são somados entre eles na última passada da acumulação.
                sincronizar = ddp is None or micro == cfg["accum"] - 1
                with (contextlib.nullcontext() if sincronizar else ddp.no_sync()):
                    with torch.autocast(device_type=device, dtype=amp_dtype, enabled=use_amp):
                        loss = perda(x, y) / cfg["accum"]
                    scaler.scale(loss).backward()
            break
        except torch.cuda.OutOfMemoryError:
            # Só numa GPU (com vários processos, um sozinho não pode mudar o lote; e a TPU não avisa assim).
            if not use_cuda or distribuido or cfg["batch_size"] <= 1:
                raise
        # Fora do except, para a memória ficar livre. Metade do micro-lote, o dobro da acumulação (os mesmos tokens
        # por passo), quantas vezes for preciso, em qualquer passo.
        optimizer.zero_grad(set_to_none=True)
        x = y = loss = None
        torch.cuda.empty_cache()
        cfg["batch_size"] //= 2
        cfg["accum"] = tokens_lote // cfg["batch_size"]
        print(f"Faltou memória: micro-lote {cfg['batch_size']} × acumulação {cfg['accum']}", flush=True)
        antecipador.fechar()
        antecipador = Antecipador(train_data, cfg["batch_size"], [0, step])
    scaler.unscale_(optimizer)
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    scaler.step(optimizer)
    scaler.update()
    tokens_feitos += tokens_por_passo

    if step % 50 == 0 or step == start_step + 10:  # no passo 10, já dá para ver a velocidade
        agora = time.time()
        valor = loss.item()  # em todos os processos (na TPU, ler o valor só no processo 0 pode travar os outros)
        print(f"step {step:>6} | train loss {valor * cfg['accum']:.4f} | "
              f"{tokens_feitos / max(1e-9, agora - inicio_janela):,.0f} tokens/s", flush=True)
        tokens_feitos, inicio_janela = 0, agora

antecipador.fechar()
if distribuido:
    dist.barrier()  # o processo 0 terminou de gravar
if parou_por_tempo:
    if distribuido:
        dist.destroy_process_group()
    sys.exit(0)
# Terminou (passos ou early stopping): o próximo "continuar" parte do melhor, com agendamento novo.
if principal and last_path.exists():
    last_path.unlink()
if distribuido:
    dist.destroy_process_group()
print("=" * 40)
print(f"Pré-treino concluído. Melhor val loss: {best_val:.4f} -> {best_path}")
print("Referência: val loss > 4.5 = ainda não aprendeu gramática; < 3.5 = frases já fazem sentido.")
print("Teste a fluência com: python chat.py --base")
