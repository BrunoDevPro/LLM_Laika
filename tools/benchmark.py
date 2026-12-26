"""Benchmarks em português: CALAME-PT e LAMBADA-PT (o modelo precisa acertar a ÚLTIMA palavra do texto).

  python tools/benchmark.py --checkpoints checkpoints checkpoints_laika200
  python tools/benchmark.py --projetos "Laika Ember V1.4" "Laika Peony 1.5" --drive /content/drive/MyDrive/LLM_Laika

Com --projetos, cada nome é um PROJETO do Drive ("padrão" = a pasta checkpoints) ou um modelo publicado pelo app no
GitHub (nome do release): este é baixado e convertido de volta (tools/recuperar_do_app.py).

Medidas (quanto maior o acerto, melhor; quanto menor a perplexidade, melhor):
  * acerto: a escolha mais provável do modelo é a palavra certa, token por token (o critério do lm-evaluation-harness,
    o mesmo das tabelas do Tucano, então dá para comparar);
  * 1ª palavra: o modelo escreve e só a primeira palavra conta, sem diferenciar maiúsculas (o critério do GlórIA);
  * perplexidade: quão surpreso o modelo fica com a palavra certa (mostra diferenças mesmo quando o acerto é igual).

Usa o pré-treino (pretrain_best.pt), que é o "modelo base" comparado nas tabelas; --modelo os-dois mede também o
finetuned.pt. Só na leitura: não muda nenhum arquivo do modelo.
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

import torch
import torch.nn.functional as F
from tokenizers import Tokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from model import build_model  # noqa: E402

CONJUNTOS = {
    # nome: (conjunto no Hugging Face, configuração, divisão)
    "calame": ("NOVA-vision-language/calame-pt", "all", "train"),
    "lambada": ("TucanoBR/lambada-pt", "default", "train"),
}
# Publicados (card do Tucano-1b1 no Hugging Face), para comparar na mesma tabela: (CALAME-PT, LAMBADA-PT) em %.
REFERENCIAS = {"Tucano-160m": (52.31, 28.16), "Tucano-630m": (56.55, 33.13), "Tucano-1b1": (58.24, 34.70),
               "GlórIA-1b3": (52.79, 27.71)}
REPO = "BrunoDevPro/LLM_Laika"


def simples(texto):
    """Sem acentos, maiúsculas nem pontuação: "Laika Ember V1.4" -> "laika ember v1 4"."""
    sem = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", sem).strip()


def pasta_do_projeto(nome, drive):
    """A pasta do PROJETO no Drive (a mesma regra da célula 1 do notebook)."""
    if simples(nome) in ("padrao", "checkpoints"):
        return Path(drive) / "checkpoints"
    return Path(drive) / ("checkpoints_" + (simples(nome).replace(" ", "_") or "projeto"))


def lancamentos():
    with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/releases?per_page=100") as r:
        return json.load(r)


def achar_release(nome, releases):
    """O .zip do release com esse nome (ou tag); None se não houver."""
    for release in releases:
        if simples(nome) in (simples(release.get("name") or ""), simples(release["tag_name"])):
            for anexo in release["assets"]:
                if anexo["name"].lower().endswith(".zip"):
                    return anexo["browser_download_url"]
    return None


def resolver(nome, drive, arquivos, temporaria):
    """A pasta com o modelo `nome`: a do projeto no Drive ou a recuperada do release publicado."""
    pasta = pasta_do_projeto(nome, drive)
    if any((pasta / a).exists() for a in arquivos):
        return pasta
    releases = lancamentos()
    url = achar_release(nome, releases)
    if not url:
        raise SystemExit(f"Não achei \"{nome}\": nem a pasta {pasta} nem um modelo publicado no GitHub. Publicados: "
                         + ", ".join(r.get("name") or r["tag_name"] for r in releases))
    destino = Path(temporaria) / simples(nome).replace(" ", "_")
    destino.mkdir(parents=True, exist_ok=True)
    pacote = destino / "modelo.zip"
    print(f"{nome}: baixando o modelo publicado no GitHub...", flush=True)
    with urllib.request.urlopen(url) as resposta, open(pacote, "wb") as f:
        shutil.copyfileobj(resposta, f, 1 << 20)
    for arquivo in arquivos:
        subprocess.run([sys.executable, str(Path(__file__).with_name("recuperar_do_app.py")), str(pacote),
                        "--saida", str(destino), "--modelo", "base" if arquivo == "pretrain_best.pt" else "chat"],
                       check=True)
    pacote.unlink()
    return destino


def carregar_conjunto(nome, limite=0, arquivo=None):
    """[(texto sem a última palavra, última palavra)]. `arquivo` = JSONL local com sentence/last_word (testes)."""
    if arquivo:
        linhas = [json.loads(l) for l in open(arquivo, encoding="utf-8") if l.strip()]
    else:
        from datasets import load_dataset
        repo, config, divisao = CONJUNTOS[nome]
        linhas = load_dataset(repo, config, split=divisao)
    dados = [(l["sentence"].rstrip(), l["last_word"].strip()) for l in linhas]
    dados = [(t, p) for t, p in dados if t and p]
    return dados[:limite] if limite else dados


def normalizar(palavra):
    """A primeira palavra, em minúsculas e sem pontuação nas pontas."""
    m = re.search(r"[^\W_]+(?:[-'’][^\W_]+)*", palavra)
    return m.group(0).lower() if m else ""


def preparar(dados, tokenizer, block):
    """[(ids do contexto, ids da palavra, palavra)]; contexto maior que a janela perde o começo."""
    itens = []
    for texto, palavra in dados:
        alvo = tokenizer.encode(" " + palavra).ids
        contexto = tokenizer.encode(texto).ids[-(block - len(alvo)):]
        itens.append((contexto, alvo, palavra))
    return itens


def lotes(itens, tokens_por_lote):
    """Agrupa por tamanho, para não gastar conta com enchimento."""
    ordem = sorted(range(len(itens)), key=lambda i: len(itens[i][0]) + len(itens[i][1]))
    lote = []
    for i in ordem:
        n = len(itens[i][0]) + len(itens[i][1])
        if lote and (n * (len(lote) + 1) > tokens_por_lote or len(lote) >= 32):
            yield lote
            lote = []
        lote.append(itens[i])
    if lote:
        yield lote


@torch.no_grad()
def prever(model, sequencias, device, meia_precisao):
    """logits (lote, tempo, vocabulário) com enchimento à direita (a atenção causal não olha para ele)."""
    tamanho = max(len(s) for s in sequencias)
    x = torch.tensor([s + [0] * (tamanho - len(s)) for s in sequencias], device=device)
    with torch.autocast(device_type=device, dtype=torch.float16, enabled=meia_precisao):
        logits = model(x)
    return logits.float()


@torch.no_grad()
def medir(model, tokenizer, itens, block, device, meia_precisao=False, tokens_por_lote=8192, max_novos=5):
    certos = palavra1 = 0
    nll, n_tokens, feitos = 0.0, 0, 0
    inicio = aviso = time.time()
    for lote in lotes(itens, tokens_por_lote):
        logits = prever(model, [c + a for c, a, _ in lote], device, meia_precisao)
        for k, (contexto, alvo, palavra) in enumerate(lote):
            pos = slice(len(contexto) - 1, len(contexto) - 1 + len(alvo))
            saida = logits[k, pos]
            esperado = torch.tensor(alvo, device=saida.device)
            nll += F.cross_entropy(saida, esperado, reduction="sum").item()
            n_tokens += len(alvo)
            certos += bool((saida.argmax(-1) == esperado).all())
        # 1ª palavra: escreve até `max_novos` tokens de uma vez para o lote inteiro
        seqs = [list(c) for c, _, _ in lote]
        novos = [[] for _ in lote]
        for _ in range(max_novos):
            janela = [s[-block:] for s in seqs]
            saida = prever(model, janela, device, meia_precisao)
            for k, s in enumerate(janela):
                token = int(saida[k, len(s) - 1].argmax())
                seqs[k].append(token)
                novos[k].append(token)
        for k, (_, _, palavra) in enumerate(lote):
            palavra1 += normalizar(tokenizer.decode(novos[k])) == normalizar(palavra)
        feitos += len(lote)
        if time.time() - aviso > 60:
            aviso = time.time()
            falta = (aviso - inicio) / feitos * (len(itens) - feitos)
            print(f"  {feitos}/{len(itens)} textos | faltam ~{falta / 60:.0f} min", flush=True)
    n = max(1, len(itens))
    return {"textos": len(itens), "acerto": 100 * certos / n, "primeira_palavra": 100 * palavra1 / n,
            "perplexidade": math.exp(min(30, nll / max(1, n_tokens)))}


def carregar_modelo(pasta, arquivo, device):
    ckpt = torch.load(pasta / arquivo, map_location="cpu")
    model = build_model(ckpt["config"])
    model.load_state_dict(ckpt["model"])
    return model.to(device).eval(), ckpt["config"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoints", nargs="+", default=["checkpoints"], help="uma pasta por modelo a comparar")
    ap.add_argument("--projetos", nargs="+", help="em vez de --checkpoints: nomes de PROJETO ou de releases")
    ap.add_argument("--drive", default=".", help="com --projetos, onde ficam as pastas checkpoints*")
    ap.add_argument("--temporaria", default="data/benchmark", help="onde ficam os modelos baixados do GitHub")
    ap.add_argument("--nomes", nargs="+", help="nome de cada pasta na tabela (padrão: o nome da pasta)")
    ap.add_argument("--conjuntos", nargs="+", default=list(CONJUNTOS), choices=list(CONJUNTOS))
    ap.add_argument("--modelo", default="base", choices=["base", "chat", "os-dois"])
    ap.add_argument("--limite", type=int, default=0, help="só os N primeiros textos (teste rápido); 0 = todos")
    ap.add_argument("--saida", help="grava os resultados neste .json")
    ap.add_argument("--arquivo-calame", help=argparse.SUPPRESS)
    ap.add_argument("--arquivo-lambada", help=argparse.SUPPRESS)
    args = ap.parse_args()
    arquivos = {"base": ["pretrain_best.pt"], "chat": ["finetuned.pt"],
                "os-dois": ["pretrain_best.pt", "finetuned.pt"]}[args.modelo]
    if args.projetos:
        # Antes de medir: um nome errado para na hora, sem gastar a máquina.
        args.checkpoints = [str(resolver(n, args.drive, arquivos, args.temporaria)) for n in args.projetos]
        args.nomes = args.projetos
    if args.nomes and len(args.nomes) != len(args.checkpoints):
        ap.error("--nomes precisa ter um nome para cada pasta de --checkpoints")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    meia = device == "cuda"
    print("Dispositivo:", torch.cuda.get_device_name(0) if meia else "processador (demora bem mais)")
    dados = {c: carregar_conjunto(c, args.limite, getattr(args, f"arquivo_{c}")) for c in args.conjuntos}

    resultados = []
    for i, pasta in enumerate(map(Path, args.checkpoints)):
        for arquivo in arquivos:
            if not (pasta / arquivo).exists() or not (pasta / "tokenizer.json").exists():
                print(f"Pulando {pasta / arquivo}: não achei o modelo ou o tokenizer.json nessa pasta.")
                continue
            tokenizer = Tokenizer.from_file(str(pasta / "tokenizer.json"))
            model, config = carregar_modelo(pasta, arquivo, device)
            params = sum(p.numel() for p in model.parameters()) / 1e6
            nome = (args.nomes[i] if args.nomes else pasta.name) + (" (chat)" if arquivo == "finetuned.pt" else "")
            r = {"nome": nome, "parametros_milhoes": round(params, 1), "arquivo": str(pasta / arquivo)}
            for conjunto, textos in dados.items():
                print(f"\n{nome} ({params:.0f}M) no {conjunto.upper()}-PT: {len(textos)} textos", flush=True)
                itens = preparar(textos, tokenizer, config["block_size"])
                r[conjunto] = medir(model, tokenizer, itens, config["block_size"], device, meia)
                m = r[conjunto]
                print(f"  acerto {m['acerto']:.2f}% | 1ª palavra {m['primeira_palavra']:.2f}% | "
                      f"perplexidade da palavra {m['perplexidade']:.1f}", flush=True)
            resultados.append(r)
            del model
            if meia:
                torch.cuda.empty_cache()
    if not resultados:
        raise SystemExit("Nenhum modelo medido: confira os nomes dos projetos.")

    print("\n" + "=" * 60)
    print(f"{'modelo':<28}{'CALAME-PT':>12}{'LAMBADA-PT':>12}")
    for r in resultados:
        col = [f"{r[c]['acerto']:.2f}%" if c in r else "-" for c in CONJUNTOS]
        print(f"{r['nome'] + ' ' + str(round(r['parametros_milhoes'])) + 'M':<28}{col[0]:>12}{col[1]:>12}")
    for nome, (calame, lambada) in REFERENCIAS.items():
        print(f"{nome + ' (publicado)':<28}{calame:>11.2f}%{lambada:>11.2f}%")
    if args.saida:
        saida = Path(args.saida)
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"quando": time.strftime("%Y-%m-%d %H:%M"), "limite": args.limite,
                                     "resultados": resultados}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("Gravado em", saida)


if __name__ == "__main__":
    main()
