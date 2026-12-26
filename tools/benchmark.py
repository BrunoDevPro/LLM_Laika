"""Benchmarks em português, com os critérios dos scripts do Tucano (github.com/Nkluge-correa/Tucano/evaluations),
que são os das tabelas publicadas do Tucano e do TeenyTinyLlama:

  CALAME-PT e LAMBADA-PT (0-shot): o modelo escreve até 10 tokens; a primeira palavra, sem . , ? !, precisa ser
    exatamente a última palavra do texto (maiúsculas contam). É o "acerto".
    Também saem o critério do lm-evaluation-harness (token por token) e a perplexidade da palavra.
  ARC-PT (25-shot, teste) e HellaSwag-PT (validação): múltipla escolha; vale a alternativa com maior
    log-probabilidade dividida pelo número de caracteres ("acc_norm"). Exemplos sorteados com a semente 42, como no
    harness. O HellaSwag sai com 0 e com 10 exemplos (a tabela do Tucano diz 10, o código dele usa 0).

  python tools/benchmark.py --projetos "Laika Ember V1.4" "Laika Peony 1.5" --drive /content/drive/MyDrive/LLM_Laika

Com --projetos, cada nome é um PROJETO do Drive ("padrão" = a pasta checkpoints) ou um modelo publicado pelo app no
GitHub (nome do release): este é baixado e convertido de volta (tools/recuperar_do_app.py).

Usa o pré-treino (pretrain_best.pt), que é o "modelo base" das tabelas; --modelo os-dois mede também o
finetuned.pt. Só leitura: não muda nenhum arquivo do modelo.
"""

import argparse
import json
import math
import random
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
    "arc": ("jon-tow/okapi_arc_challenge", "pt", "test"),
    "hellaswag": ("jon-tow/okapi_hellaswag", "pt", "validation"),
}
ULTIMA_PALAVRA = ("calame", "lambada")
TITULOS = {"calame": "CALAME", "lambada": "LAMBADA", "arc": "ARC 25", "hellaswag0": "HellaSwag 0",
           "hellaswag10": "HellaSwag 10"}
# Publicados (github.com/Nkluge-correa/Tucano/evaluations/README.md), em %: CALAME, LAMBADA, ARC, HellaSwag.
REFERENCIAS = {"TeenyTinyLlama-160m": (46.72, 20.98, 26.15, 29.29), "TeenyTinyLlama-460m": (49.42, 23.29, 29.40, 33.00),
               "Tucano-160m": (52.31, 28.16, 27.01, 33.07), "Tucano-630m": (56.55, 33.13, 28.89, 39.41),
               "Tucano-1b1": (58.24, 34.70, 30.43, 42.84)}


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


def carregar_linhas(nome, divisao=None):
    from datasets import load_dataset
    repo, config, padrao = CONJUNTOS[nome]
    return load_dataset(repo, config, split=divisao or padrao)


def carregar_conjunto(nome, limite=0, arquivo=None):
    """[(texto sem a última palavra, última palavra)]. `arquivo` = JSONL local com sentence/last_word (testes)."""
    if arquivo:
        linhas = [json.loads(l) for l in open(arquivo, encoding="utf-8") if l.strip()]
    else:
        from datasets import load_dataset
        repo, config, divisao = CONJUNTOS[nome]
        linhas = load_dataset(repo, config, split=divisao)
    dados = [(l["sentence"].rstrip(), l["last_word"].strip()) for l in linhas]  # nenhum texto termina em espaço
    dados = [(t, p) for t, p in dados if t and p]
    return dados[:limite] if limite else dados


def primeira_palavra(texto):
    """Como o script do Tucano: a primeira palavra gerada, sem . , ? !."""
    partes = texto.split()
    return re.sub(r"[.,?!]", "", partes[0]).strip() if partes else ""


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
def estados(model, sequencias, device, meia_precisao):
    """Saída antes da camada final (lote, tempo, dim), com enchimento à direita (a atenção causal não olha para ele).
    Os logits saem só nas posições que interessam: com prompts de 2 mil tokens, o lote inteiro não caberia."""
    tamanho = max(len(s) for s in sequencias)
    x = torch.tensor([s + [0] * (tamanho - len(s)) for s in sequencias], device=device)
    with torch.autocast(device_type=device, dtype=torch.float16, enabled=meia_precisao):
        return model(x, so_estado=True)


def logits_em(model, estado, inicio, n):
    return model.head(estado[inicio:inicio + n].float())


class Relogio:
    def __init__(self, total):
        self.total, self.feitos = total, 0
        self.inicio = self.aviso = time.time()

    def andou(self, n):
        self.feitos += n
        if time.time() - self.aviso > 120:
            self.aviso = time.time()
            falta = (self.aviso - self.inicio) / self.feitos * (self.total - self.feitos)
            print(f"  {self.feitos}/{self.total} | faltam ~{falta / 60:.0f} min", flush=True)


@torch.no_grad()
def medir(model, tokenizer, itens, block, device, meia_precisao=False, tokens_por_lote=8192, max_novos=10):
    """CALAME e LAMBADA."""
    fim = {tokenizer.token_to_id(t) for t in ("<|endoftext|>", "<|end|>")}
    certos = exatos = 0
    nll, n_tokens = 0.0, 0
    relogio = Relogio(len(itens))
    for lote in lotes(itens, tokens_por_lote):
        estado = estados(model, [c + a for c, a, _ in lote], device, meia_precisao)
        for k, (contexto, alvo, _) in enumerate(lote):
            saida = logits_em(model, estado[k], len(contexto) - 1, len(alvo))
            esperado = torch.tensor(alvo, device=saida.device)
            nll += F.cross_entropy(saida, esperado, reduction="sum").item()
            n_tokens += len(alvo)
            exatos += bool((saida.argmax(-1) == esperado).all())
        # O critério do Tucano: escreve até `max_novos` tokens (o lote inteiro junto) e olha a primeira palavra.
        seqs = [list(c) for c, _, _ in lote]
        novos = [[] for _ in lote]
        parou = [False] * len(lote)
        for _ in range(max_novos):
            janela = [s[-block:] for s in seqs]
            estado = estados(model, janela, device, meia_precisao)
            for k, s in enumerate(janela):
                token = int(logits_em(model, estado[k], len(s) - 1, 1)[0].argmax())
                seqs[k].append(token)
                parou[k] = parou[k] or token in fim
                if not parou[k]:
                    novos[k].append(token)
        for k, (_, _, palavra) in enumerate(lote):
            certos += primeira_palavra(tokenizer.decode(novos[k])) == palavra
        relogio.andou(len(lote))
    n = max(1, len(itens))
    return {"textos": len(itens), "acerto": 100 * certos / n, "lm_eval": 100 * exatos / n,
            "perplexidade": math.exp(min(30, nll / max(1, n_tokens)))}


# ---------- múltipla escolha (ARC e HellaSwag) ----------
def limpar_hellaswag(texto):
    texto = texto.strip().replace(" [title]", ". ")
    return re.sub(r"\[.*?\]", "", texto).replace("  ", " ")


def perguntas(nome, linhas):
    """[{query, choices, gold}] no formato do harness multilíngue usado pelo Tucano."""
    saida = []
    for l in linhas:
        if nome == "arc":
            letras = list(l["choices"]["label"])
            resposta = l["answerKey"]
            gold = letras.index(resposta) if resposta in letras else int(resposta) - 1
            saida.append({"query": "Question: " + l["question"] + "\nAnswer:", "choices": list(l["choices"]["text"]),
                          "gold": gold})
        else:
            ctx = l["ctx_a"] + " " + l["ctx_b"].capitalize()
            saida.append({"query": limpar_hellaswag(l["activity_label"] + ": " + ctx),
                          "choices": [limpar_hellaswag(f) for f in l["endings"]], "gold": int(l["label"])})
    return saida


def montar_escolhas(docs, treino, shots, limite=0):
    """[(prompt, doc)]: ordem e exemplos sorteados com a semente 42, como no lm-evaluation-harness. Sem conjunto de
    treino (HellaSwag), os exemplos saem do próprio conjunto, sem a pergunta atual."""
    rnd = random.Random()
    rnd.seed(42)
    docs = list(docs)
    rnd.shuffle(docs)
    montados = []
    for doc in docs[:limite or len(docs)]:
        exemplos = []
        if shots:
            if treino:
                exemplos = rnd.sample(treino, shots)
            else:
                exemplos = [d for d in rnd.sample(docs, shots + 1) if d != doc][:shots]
        texto = "".join(d["query"] + " " + d["choices"][d["gold"]] + "\n\n" for d in exemplos) + doc["query"]
        montados.append((texto, doc))
    return montados


@torch.no_grad()
def medir_escolhas(model, tokenizer, montados, block, device, meia_precisao=False, tokens_por_lote=8192):
    itens = []  # (contexto, alternativa, (pergunta, alternativa))
    for i, (texto, doc) in enumerate(montados):
        contexto = tokenizer.encode(texto).ids
        for j, alternativa in enumerate(doc["choices"]):
            alvo = tokenizer.encode(" " + alternativa).ids[:block - 1]
            itens.append((contexto[-(block - len(alvo)):], alvo, (i, j)))  # prompt longo perde o começo
    notas = {}
    relogio = Relogio(len(itens))
    for lote in lotes(itens, tokens_por_lote):
        estado = estados(model, [c + a for c, a, _ in lote], device, meia_precisao)
        for k, (contexto, alvo, chave) in enumerate(lote):
            logp = F.log_softmax(logits_em(model, estado[k], len(contexto) - 1, len(alvo)), dim=-1)
            notas[chave] = logp[torch.arange(len(alvo)), torch.tensor(alvo, device=logp.device)].sum().item()
        relogio.andou(len(lote))
    certos = normalizados = 0
    for i, (_, doc) in enumerate(montados):
        ll = [notas[i, j] for j in range(len(doc["choices"]))]
        por_letra = [v / max(1, len(c)) for v, c in zip(ll, doc["choices"])]
        certos += max(range(len(ll)), key=ll.__getitem__) == doc["gold"]
        normalizados += max(range(len(ll)), key=por_letra.__getitem__) == doc["gold"]
    n = max(1, len(montados))
    return {"perguntas": len(montados), "acerto": 100 * normalizados / n, "sem_normalizar": 100 * certos / n}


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
    ap.add_argument("--shots-hellaswag", nargs="+", type=int, default=[0, 10])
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

    # Os conjuntos, uma vez só para todos os modelos: {título: função que mede um modelo}
    testes = {}
    for c in args.conjuntos:
        if c in ULTIMA_PALAVRA:
            testes[c] = carregar_conjunto(c, args.limite, getattr(args, f"arquivo_{c}"))
        else:
            docs = perguntas(c, carregar_linhas(c))
            if c == "arc":
                treino = perguntas(c, carregar_linhas(c, "train"))
                testes["arc"] = montar_escolhas(docs, treino, 25, args.limite)
            else:
                for shots in args.shots_hellaswag:
                    testes[f"hellaswag{shots}"] = montar_escolhas(docs, None, shots, args.limite)

    resultados = []
    modelos = []
    for i, pasta in enumerate(map(Path, args.checkpoints)):
        for arquivo in arquivos:
            if not (pasta / arquivo).exists() or not (pasta / "tokenizer.json").exists():
                print(f"Pulando {pasta / arquivo}: não achei o modelo ou o tokenizer.json nessa pasta.")
                continue
            nome = (args.nomes[i] if args.nomes else pasta.name) + (" (chat)" if arquivo == "finetuned.pt" else "")
            modelos.append((nome, pasta, arquivo))
            resultados.append({"nome": nome, "arquivo": str(pasta / arquivo)})
    if not resultados:
        raise SystemExit("Nenhum modelo medido: confira os nomes dos projetos.")

    def gravar():
        if args.saida:
            saida = Path(args.saida)
            saida.parent.mkdir(parents=True, exist_ok=True)
            saida.write_text(json.dumps({"quando": time.strftime("%Y-%m-%d %H:%M"), "limite": args.limite,
                                         "resultados": resultados}, ensure_ascii=False, indent=1), encoding="utf-8")

    # Um teste de cada vez em todos os modelos, os mais rápidos primeiro: se a máquina cair, já há comparação.
    ordem = [t for t in ("calame", "lambada", "arc", "hellaswag0", "hellaswag10") if t in testes]
    for teste in ordem:
        for (nome, pasta, arquivo), r in zip(modelos, resultados):
            tokenizer = Tokenizer.from_file(str(pasta / "tokenizer.json"))
            model, config = carregar_modelo(pasta, arquivo, device)
            r["parametros_milhoes"] = round(sum(p.numel() for p in model.parameters()) / 1e6, 1)
            block = config["block_size"]
            print(f"\n{nome} no {TITULOS[teste]}: {len(testes[teste])} exemplos", flush=True)
            inicio = time.time()
            if teste in ULTIMA_PALAVRA:
                itens = preparar(testes[teste], tokenizer, block)
                m = r[teste] = medir(model, tokenizer, itens, block, device, meia)
                print(f"  acerto {m['acerto']:.2f}% | lm-eval {m['lm_eval']:.2f}% | "
                      f"perplexidade da palavra {m['perplexidade']:.1f}", end="")
            else:
                m = r[teste] = medir_escolhas(model, tokenizer, testes[teste], block, device, meia)
                print(f"  acerto (acc_norm) {m['acerto']:.2f}% | sem normalizar {m['sem_normalizar']:.2f}%", end="")
            print(f" | {(time.time() - inicio) / 60:.1f} min", flush=True)
            gravar()
            del model
            if meia:
                torch.cuda.empty_cache()

    print("\n" + "=" * 90)
    print(f"{'modelo':<30}" + "".join(f"{TITULOS[t]:>13}" for t in ordem))
    for r in resultados:
        print(f"{r['nome'] + ' ' + str(round(r['parametros_milhoes'])) + 'M':<30}"
              + "".join(f"{r[t]['acerto']:>12.2f}%" for t in ordem))
    coluna = {"calame": 0, "lambada": 1, "arc": 2, "hellaswag0": 3, "hellaswag10": 3}
    for nome, valores in REFERENCIAS.items():
        print(f"{nome + ' (publicado)':<30}" + "".join(f"{valores[coluna[t]]:>12.2f}%" for t in ordem))
    if args.saida:
        print("Gravado em", args.saida)


if __name__ == "__main__":
    main()
