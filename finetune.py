"""Fine-tuning: ensina o formato pergunta -> resposta.

Para o modelo não decorar o pergeresp (e responder tudo com ele), cada lote mistura:
  1) exemplos escritos à mão do data/qa/*.txt (pelo menos ~25% dos exemplos de chat; com
     ~7,5 mil exemplos, cada um aparece uma vez por época, ~37%); o identidade.txt (nome da
     Laika) tem peso extra;
  2) exemplos sintéticos: "continue o texto", "frase com a palavra X", "complete a frase"
     (de todos os textos), as perguntas
     "O que é X?" tiradas da Wikipédia (data/qa_auto/) e ~20 mil perguntas com Contexto tiradas
     dos trechos da Wikipédia ("Onde X nasceu?", "O que X inventou?"; 10% com o trecho errado e a
     resposta "não sei");
  3) trechos de texto puros (replay), para não esquecer o português do pré-treino;
  4) CONHECIMENTO (--conhecimento): os artigos mais importantes da Wikipédia viram perguntas SEM
     Contexto, cada fato em várias formas ("Onde X nasceu?", "Você sabe onde X nasceu?", "Fale
     sobre X."), repetidas a cada época: o modelo pequeno só guarda um fato vendo-o muitas vezes;
  5) instruções do GigaVerbo-v2-SFT (data/sft/, de prepare_data.py --sft): pedidos variados de
     verdade e perguntas com contexto, em vez de só moldes escritos à mão.

Com o índice do RAG pronto (python rag.py build), parte das perguntas ganha um
"Contexto:" achado nos textos, igual ao que o chat faz. Assim o modelo aprende a usar
o contexto quando ele ajuda e a ignorá-lo quando não ajuda.

Memória de IA: as conversas de data/qa/*.jsonl (conversas.jsonl e conversas_coerentes.jsonl) e parte dos outros
exemplos (~30%; ~45% com janela >= 1024) vêm com trocas anteriores no prompt, como o chat manda. Nas conversas de
verdade, TODAS as respostas são treinadas (a resposta da 3ª troca depende das duas primeiras e também ensina); nas
trocas emprestadas sem relação (add_history), só a última resposta.

Parte de checkpoints/pretrain_best.pt e grava em checkpoints/finetuned.pt, então o
pré-treino nunca é sobrescrito: dá para repetir só este script à vontade.
"""

import argparse
import gc
import json
import math
import multiprocessing
import os
import random
import shutil
import time
from pathlib import Path

# Os lotes têm formatos variados: sem isto o PyTorch fragmenta a memória da GPU e falta espaço com folga sobrando.
# Precisa vir antes do torch ser usado.
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import numpy as np
import torch
import torch.nn.functional as F
from tokenizers import Tokenizer

import acelerador
from chat import build_prompt, generate, with_citation
from data_utils import (history_always, load_qa_examples, parse_qa_text, synthetic_examples, fit_context, split_conversation,
                        reading_examples, chat_turn, rag_chunks, wants_rag, knowledge_examples, normalize, wants_summary,
                        MAX_CONTEXT_WORDS,
                        ASSISTANT_TOKEN, END_TOKEN, EOT_TOKEN, PAD_TOKEN, USER_TOKEN)
from model import RECALCULAR_ACIMA, build_model
from prepare_data import ler_sft
from rag import RAG_VERSAO, RagIndex, open_index, wiki_passages

parser = argparse.ArgumentParser()
parser.add_argument("--books", nargs="+", default=["data/books", "data/wiki", "data/modern"])
parser.add_argument("--summary-books", default="data/books",
                    help="de onde saem os trechos dos 'Resuma o texto' sintéticos")
parser.add_argument("--qa", default="data/qa")
parser.add_argument("--qa-auto", default="data/qa_auto", help="perguntas geradas da Wikipédia")
parser.add_argument("--wiki-qa", type=int, default=3000, help="máximo de perguntas da Wikipédia usadas")
parser.add_argument("--wiki-dir", default="data/wiki")
parser.add_argument("--wiki-leitura", type=int, default=20000,
                    help="perguntas com Contexto tiradas dos trechos da Wikipédia (\"Onde X nasceu?\"...)")
parser.add_argument("--wiki-mb", type=float, default=40,
                    help="MB de artigos lidos para essas perguntas, no mínimo; aumenta sozinho para dar as de "
                         "--wiki-leitura")
parser.add_argument("--history-share", type=float, default=None,
                    help="fração dos exemplos que ganham trocas anteriores sem relação (memória de IA); padrão: 0,3 "
                         "(1 a 4 trocas) e, com janela >= 1024, 0,45 (1 a 6 trocas), porque aí o chat põe o "
                         "histórico em toda mensagem e o modelo precisa aprender a ignorá-lo quando não importa")
parser.add_argument("--conversa-share", type=float, default=0.2,
                    help="fração (mínima) dos exemplos de chat vinda das conversas de várias trocas (data/qa/*.jsonl)")
parser.add_argument("--conversa-max-repeat", type=int, default=3, help="máximo de vezes que cada conversa aparece por época")
parser.add_argument("--conversas-fora", default="conversas_coerentes.jsonl",
                    help="arquivos de data/qa/*.jsonl que ficam de fora, separados por vírgula. O padrão tira as "
                         "conversas por molde de 16/11 (só 5%% de respostas diferentes: a Laika 200M decorou frases "
                         "como \"Legal! Vou lembrar do seu time.\"); \"\" usa todos")
parser.add_argument("--conversa-max-respostas", type=int, default=8,
                    help="respostas treinadas por conversa (as últimas); as anteriores ficam só como histórico")
parser.add_argument("--resumo-boost", type=int, default=3,
                    help="peso extra dos resumos escritos à mão (vezes o do pergeresp): eram ~1 mil num meio de centenas "
                         "de milhares de exemplos, e o modelo continuava copiando o texto")
parser.add_argument("--identity-boost", type=int, default=2,
                    help="peso extra do identidade.txt (quem é a Laika)")
parser.add_argument("--identity-share", type=float, default=0.005,
                    help="fração mínima de exemplos de identidade por época (com o SFT e o conhecimento, o peso extra "
                         "sozinho deixava a identidade em ~0,1%%, e o modelo respondia como os personagens do SFT)")
parser.add_argument("--out", default="checkpoints")
parser.add_argument("--horas", type=float, default=0,
                    help="limite de tempo do treino (0 = sem limite): a taxa de aprendizado cai até o fim dele, e o "
                         "modelo é validado e salvo ao atingi-lo (ex.: no Kaggle, que para a sessão em 12 h)")
parser.add_argument("--ponto-cada", type=float, default=15,
                    help="de quantos em quantos minutos gravar o ponto de retomada (finetuned_last.pt); se o treino "
                         "cair, rodar de novo com as mesmas opções continua dele. 0 = não gravar")
parser.add_argument("--epochs", type=int, default=2, help="era 4; com muito mais exemplos, 2 bastam")
parser.add_argument("--max-qa-repeat", type=int, default=2, help="máximo de vezes que cada exemplo escrito à mão aparece por época")
parser.add_argument("--max-text-mb", type=float, default=40,
                    help="MB de texto (amostrados) usados para exemplos sintéticos e replay")
parser.add_argument("--max-summary-books", type=int, default=80)
parser.add_argument("--resumos-extrativos", type=float, default=0.0,
                    help="fração dos sintéticos com resumo extrativo dos livros (uma frase copiada do trecho); era 0,2, "
                         "mas ensinava a copiar em vez de resumir: os resumos agora vêm escritos à mão e do SFT")
parser.add_argument("--rag-db", default="data/rag/laika_rag.db")
parser.add_argument("--rag-share", type=float, default=0.7,
                    help="fração das perguntas (que pedem informação) que ganham Contexto do RAG")
parser.add_argument("--no-rag", action="store_true")
parser.add_argument("--conhecimento", type=int, default=-1,
                    help="artigos da Wikipédia que viram perguntas sem Contexto (-1 = automático: 5 mil; eram 20 mil "
                         "acima de 20M de parâmetros, mas 20 mil artigos × 4 formas eram centenas de milhares de "
                         "perguntas de molde, e o modelo respondia tudo como ficha de enciclopédia; 0 = desliga)")
parser.add_argument("--conhecimento-formas", type=int, default=4, help="formas de perguntar cada fato")
parser.add_argument("--conhecimento-repetir", type=int, default=2, help="vezes que cada uma aparece por época")
parser.add_argument("--conhecimento-excluir", default="Madeira,Areia",
                    help="títulos que ficam de fora (para testar se a Laika responde sozinha)")
parser.add_argument("--sft-dir", default="data/sft", help="instruções do GigaVerbo-v2-SFT (prepare_data.py --sft)")
parser.add_argument("--sft-max", type=int, default=300000, help="máximo de exemplos do SFT usados")
parser.add_argument("--lr", type=float, default=None,
                    help="taxa de aprendizado (o tamanho do passo de cada ajuste dos pesos); "
                         "padrão: 5e-5 até 20M de parâmetros e 1e-4 nos modelos maiores")
parser.add_argument("--batch-size", type=int, default=16,
                    help="exemplos por lote (no máximo; lotes de conversas longas têm menos, ver --tokens-por-lote)")
parser.add_argument("--tokens-por-lote", type=int, default=0,
                    help="tokens de chat por lote, contando o enchimento (0 = batch-size × min(janela, 512))")
parser.add_argument("--val-max", type=int, default=2000, help="exemplos de cada tipo usados na validação")
parser.add_argument("--no-backup", action="store_true", help="não guarda o finetuned.pt anterior em checkpoints/backups")
parser.add_argument("--synthetic", type=int, default=10000,
                    help="nº de exemplos gerados dos livros (era 4000; subiu junto com os ~7,5 mil escritos à mão)")
parser.add_argument("--qa-share", type=float, default=0.25, help="fração dos exemplos de chat vinda do pergeresp")
parser.add_argument("--replay", type=float, default=0.25, help="fração de cada lote com texto puro dos livros")
parser.add_argument("--val-fraction", type=float, default=0.1)
parser.add_argument("--patience", type=int, default=2)
parser.add_argument("--dropout", type=float, default=0.1)
parser.add_argument("--seed", type=int, default=0)
parser.add_argument("--meta", action="append", default=[], metavar="CHAVE=VALOR",
                    help="dado guardado junto com o modelo no finetuned.pt (ex.: nome_no_prompt=false, o formato do "
                         "modelo do WhatsApp); true/false viram booleano")
parser.add_argument("--sem-amostras", action="store_true",
                    help="não mostra as respostas de teste (célula 8: o registro do Colab pelo app é público, e um "
                         "modelo treinado com conversas do WhatsApp pode repetir trechos delas)")
args = parser.parse_args()

random.seed(args.seed)
torch.manual_seed(args.seed)
out_dir = Path(args.out)
device = acelerador.escolher()  # cuda, tpu (TorchTPU) ou cpu
print("Dispositivo:", acelerador.nome(device))

for falta in ("tokenizer.json", "pretrain_best.pt"):
    if not (out_dir / falta).exists():
        raise SystemExit(f"Falta {out_dir / falta}: rode o pré-treino (célula 3) antes. No Colab, um PROJETO novo "
                         "começa com a pasta vazia; para só dar um nome ao modelo, deixe PROJETO vazio e use NOME.")
tokenizer = Tokenizer.from_file(str(out_dir / "tokenizer.json"))
# No processador: na GPU, o checkpoint ficaria ocupando memória o treino inteiro (2 GB num modelo de 500M).
ckpt = torch.load(out_dir / "pretrain_best.pt", map_location="cpu")
cfg = ckpt["config"]
block = cfg["block_size"]

model = build_model(cfg, dropout=args.dropout).para_dispositivo(device)
model.load_state_dict(ckpt.pop("model"))
n_params = sum(p.numel() for p in model.parameters())
model.recalcular = n_params > RECALCULAR_ACIMA
if model.recalcular:
    print("Modelo grande: as camadas são recalculadas na volta (menos memória, ~25% mais lento).")
    if device == "tpu":  # repetir os mesmos sorteios na volta não foi testado na TPU: sem dropout
        for m in model.modules():
            if isinstance(m, torch.nn.Dropout):
                m.p = 0.0
            elif isinstance(getattr(m, "dropout", None), float):
                m.dropout = 0.0
# Modelos maiores com a taxa do de 7M quase não aprendiam os exemplos escritos (nem o próprio nome).
lr = args.lr if args.lr is not None else (1e-4 if n_params > 20e6 else 5e-5)
print(f"Pré-treino carregado (val loss {ckpt['val_loss']:.4f}, step {ckpt['step']}, "
      f"{n_params / 1e6:.1f}M parâmetros, taxa de aprendizado {lr:g})")

assistant_id = tokenizer.token_to_id(ASSISTANT_TOKEN)
end_id = tokenizer.token_to_id(END_TOKEN)
pad_id = tokenizer.token_to_id(PAD_TOKEN)
eot_id = tokenizer.token_to_id(EOT_TOKEN)


# ---------- Dados ----------
def sample_texts(files, max_bytes):
    """Lê arquivos em ordem aleatória até max_bytes (com 100 mil artigos, ler tudo não cabe na RAM).
    Os textos de data/modern entram sempre."""
    files = list(files)
    random.shuffle(files)
    files.sort(key=lambda f: f.parent.name != "modern")
    texts, total = [], 0
    for f in files:
        if total >= max_bytes and f.parent.name != "modern":
            break
        texts.append(f.read_text(encoding="utf-8"))
        total += f.stat().st_size
    return texts


book_files = [f for folder in args.books for f in sorted(Path(folder).glob("*.txt"))]
if not book_files:
    raise SystemExit(f"Nenhum texto em {args.books}: o fine-tuning usa os textos para gerar exemplos.")
book_texts = sample_texts(book_files, args.max_text_mb * 1e6)
summary_texts = []
if args.resumos_extrativos > 0:
    summary_files = sorted(Path(args.summary_books).glob("*.txt"))
    random.shuffle(summary_files)
    summary_texts = [p.read_text(encoding="utf-8") for p in summary_files[:args.max_summary_books]]
print(f"Textos usados: {len(book_texts)} de {len(book_files)} arquivos "
      f"(~{sum(map(len, book_texts)) / 1e6:.0f} M caracteres)")

print("Lendo perguntas/respostas:")
qa_texts = load_qa_examples(args.qa)
# Conversas de várias trocas (todos os data/qa/*.jsonl): "Qual é a capital da França?" ... "E da Itália?", e as
# coerentes (tools/conversas_coerentes.py), em que a resposta depende de algo dito várias mensagens antes.
conv_texts = []
conversas_fora = {n.strip() for n in args.conversas_fora.split(",") if n.strip()}
# Títulos de chat: o app pede sem Contexto e sem histórico (Motor.java), então eles saem daqui, ficam fora do RAG e
# do histórico e voltam aos exemplos escritos na hora de tokenizar. Os data/qa/titulos*.jsonl não são conversas.
PEDIDO_TITULO = "Dê um título curto para esta conversa: "
titulo_texts = [t for t in qa_texts if split_conversation(t)[1].startswith(PEDIDO_TITULO)]
qa_texts = [t for t in qa_texts if not split_conversation(t)[1].startswith(PEDIDO_TITULO)]
for titulos_path in sorted(Path(args.qa).glob("titulos*.jsonl")):
    if titulos_path.name in conversas_fora:
        continue
    novos = [chat_turn(q, a) for line in titulos_path.read_text(encoding="utf-8").splitlines() if line.strip()
             for q, a in json.loads(line)]
    print(f"  {titulos_path.name}: {len(novos)} títulos")
    titulo_texts += novos
for conversas_path in sorted(Path(args.qa).glob("*.jsonl")):
    if conversas_path.name.startswith("titulos"):
        continue
    if conversas_path.name in conversas_fora:
        print(f"  {conversas_path.name}: fica de fora (--conversas-fora)")
        continue
    conversas = [" ".join(chat_turn(q, a) for q, a in json.loads(line))
                 for line in conversas_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(f"  {conversas_path.name}: {len(conversas)} conversas")
    conv_texts += conversas
# Conversa -> a partir de qual troca as respostas são treinadas (0 = todas). Quem não está aqui treina só a última.
# add_history soma as trocas emprestadas (sem relação) e add_context leva o valor para o texto com o Contexto.
treino_desde = {c: 0 for c in conv_texts}
identity_texts = set(parse_qa_text((Path(args.qa) / "identidade.txt").read_text(encoding="utf-8"))) \
    if (Path(args.qa) / "identidade.txt").exists() else set()

syn_texts = synthetic_examples(book_texts, args.synthetic, seed=args.seed,
                               summary_texts=summary_texts or None, summary_share=args.resumos_extrativos)
print(f"Exemplos sintéticos gerados dos textos: {len(syn_texts)}"
      + (f" (resumos extrativos de {len(summary_texts)} livros incluídos)" if args.resumos_extrativos > 0 else ""))
if Path(args.qa_auto).exists():
    print("Perguntas automáticas (Wikipédia):")
    auto = load_qa_examples(args.qa_auto)
    random.shuffle(auto)
    syn_texts += auto[:args.wiki_qa]

# Perguntas com Contexto tiradas dos trechos da Wikipédia (os mesmos trechos que o RAG usa).
wiki_files = sorted(Path(args.wiki_dir).glob("*.txt"))
random.shuffle(wiki_files)
passages, size = [], 0
# Cada MB de artigos rende ~730 perguntas: com 40 MB fixos, pedir 40 mil dava só ~29 mil. 1,6 MB por mil dá folga.
wiki_mb = max(args.wiki_mb, args.wiki_leitura * 1.6 / 1000)
for f in wiki_files:
    if size >= wiki_mb * 1e6:
        break
    passages += list(wiki_passages(f.read_text(encoding="utf-8")))
    size += f.stat().st_size
reading = reading_examples(passages, args.wiki_leitura, chunks=rag_chunks(block), seed=args.seed)
print(f"Leitura da Wikipédia: {len(reading)} perguntas com Contexto (de {len(passages)} trechos)")
syn_texts += reading


def select_articles(files, n, exclude):
    """Os n artigos "mais importantes": os mais longos, com um peso a mais para os primeiros arquivos
    (a Wikipédia vem em ordem de criação, e os artigos antigos costumam ser os assuntos centrais)."""
    import heapq
    files = sorted(files)
    heap = []
    for i, f in enumerate(files):
        peso = 1.5 - 0.5 * i / max(1, len(files) - 1)
        title, words = None, 0
        for block in f.read_text(encoding="utf-8").split("\n\n") + ["."]:
            block = block.strip()
            if block and block[-1] not in ".!?…" and len(block) < 120:
                # Títulos desambiguados ("Santos Dumont (cruzador)") ficam fora: ver data_utils.homonym_article.
                if title and "(" not in title and normalize(title) not in exclude:
                    item = (words * peso, title, i)
                    (heapq.heappush if len(heap) < n else heapq.heappushpop)(heap, item)
                title, words = block, 0
            else:
                words += len(block.split())
        if title and "(" not in title and normalize(title) not in exclude:
            item = (words * peso, title, i)
            (heapq.heappush if len(heap) < n else heapq.heappushpop)(heap, item)
        if (i + 1) % 100 == 0:
            print(f"  conhecimento: {i + 1}/{len(files)} arquivos lidos", flush=True)
    wanted = {}
    for _, title, i in heap:
        wanted.setdefault(i, set()).add(title)
    articles = {}
    for i, titles in wanted.items():
        for title, text, _ in wiki_passages(files[i].read_text(encoding="utf-8")):
            if title in titles:
                articles.setdefault(title, []).append(text)
    return list(articles.items())


n_know = args.conhecimento if args.conhecimento >= 0 else 5000
know_texts = []
if n_know and wiki_files:
    excluir = {normalize(t.strip()) for t in args.conhecimento_excluir.split(",") if t.strip()}
    articles = select_articles(wiki_files, n_know, excluir)
    know_texts = knowledge_examples(articles, forms=args.conhecimento_formas)
    random.shuffle(know_texts)
    print(f"Conhecimento: {len(know_texts)} perguntas sem Contexto de {len(articles)} artigos "
          f"({args.conhecimento_formas} formas por fato, {args.conhecimento_repetir}x por época; "
          f"fora: {args.conhecimento_excluir or 'nenhum'})")

# Instruções do GigaVerbo-v2-SFT: conversas já prontas (com ou sem Contexto); ficam fora do RAG e do histórico.
sft_texts = [" ".join(chat_turn(q, a) for q, a in conversa) for conversa in ler_sft(args.sft_dir)] \
    if args.sft_max > 0 else []
random.shuffle(sft_texts)
sft_texts = sft_texts[:args.sft_max]
if sft_texts:
    print(f"GigaVerbo-v2-SFT: {len(sft_texts)} exemplos de {args.sft_dir}")

# ---------- Contexto do RAG em parte das perguntas ----------
rag = None if args.no_rag else open_index(args.rag_db)


_rag_do_processo = None


def _abrir_no_processo(arquivo):
    global _rag_do_processo
    _rag_do_processo = RagIndex(arquivo)


def _buscar_no_processo(item):
    question, k = item
    return [[h["title"], h["text"]] for h in _rag_do_processo.contexts(question, k)]


def find_contexts(questions, k):
    """{pergunta: [[título, trecho], ...]} para as perguntas: buscas em paralelo (uma por núcleo do processador)
    e cache em data/rag/contextos_cache.json, que vale enquanto o índice e a busca (RAG_VERSAO) não mudarem.

    Com a Wikipédia inteira, cada busca leva ~0,3–0,5 s; em sequência, ~13 mil buscas levavam mais de 1 h."""
    cache_path = Path(args.rag_db).with_name("contextos_cache.json")
    chave = f"{rag.assinatura}|{RAG_VERSAO}|{k}"
    cache = {}
    try:
        salvo = json.loads(cache_path.read_text(encoding="utf-8"))
        if salvo.get("chave") == chave:
            cache = salvo["contextos"]
    except (OSError, ValueError, KeyError):
        pass
    faltam = [q for q in dict.fromkeys(questions) if q not in cache]
    print(f"RAG: {len(set(questions)) - len(faltam)} perguntas já estavam no cache, {len(faltam)} para buscar",
          flush=True)

    def gravar():
        try:
            parcial = cache_path.with_suffix(".parcial")
            parcial.write_text(json.dumps({"chave": chave, "contextos": cache}, ensure_ascii=False), encoding="utf-8")
            os.replace(parcial, cache_path)
        except OSError as error:
            print("  não consegui gravar o cache de contextos:", error)

    if faltam:
        # Até 8 processos. Cada um é uma cópia do processo principal, que já tem o SFT e o conhecimento na memória;
        # o gc.freeze() impede que o coletor de lixo de cada cópia passe por esses objetos e obrigue o sistema a
        # duplicá-los (com 12 cópias, a máquina do Colab ficou sem memória e foi desligada no meio das buscas).
        nucleos = min(os.cpu_count() or 1, 8)
        inicio = time.time()
        if nucleos > 1 and len(faltam) >= 200:
            gc.collect()
            gc.freeze()
            pool = multiprocessing.get_context("fork").Pool(nucleos, _abrir_no_processo, (rag.arquivo,))
            resultados = pool.imap(_buscar_no_processo, [(q, k) for q in faltam], chunksize=8)
        else:
            pool = None
            resultados = ([[h["title"], h["text"]] for h in rag.contexts(q, k)] for q in faltam)
        try:
            for i, (question, hits) in enumerate(zip(faltam, resultados), 1):
                cache[question] = hits
                if i % 1000 == 0 or i == len(faltam):
                    vel = i / max(1e-6, time.time() - inicio)
                    print(f"  RAG: {i}/{len(faltam)} buscas ({vel:.1f}/s com {nucleos if pool else 1} núcleo(s); "
                          f"faltam ~{(len(faltam) - i) / vel / 60:.0f} min)", flush=True)
                if i % 2000 == 0:
                    gravar()  # se cair, a próxima vez continua daqui
        finally:
            if pool is not None:
                pool.terminate()
                gc.unfreeze()
        gravar()
    return cache


def add_context(lists, share):
    """Põe o Contexto do RAG na última pergunta de parte dos exemplos, como o chat faz (1 a 6 trechos,
    conforme a janela). Recebe várias listas e busca tudo de uma vez (em paralelo, com cache)."""
    if rag is None or share <= 0:
        return lists, [0] * len(lists)
    k = rag_chunks(block)
    escolhidos = []
    for examples in lists:
        marcados = []
        for example in examples:
            history, question, _ = split_conversation(example)
            # A resposta anterior, nas conversas: pergunta sobre ela não vai para o RAG (como no chat).
            anterior = history.rsplit(ASSISTANT_TOKEN, 1)[-1].replace(END_TOKEN, "").strip() if history else None
            marcados.append(random.random() < share and wants_rag(question, anterior))
        escolhidos.append(marcados)
    perguntas = [split_conversation(e)[1] for examples, marcados in zip(lists, escolhidos)
                 for e, m in zip(examples, marcados) if m]
    contextos = find_contexts(perguntas, k)
    saida, contagem = [], []
    for examples, marcados in zip(lists, escolhidos):
        out, n = [], 0
        for example, marcado in zip(examples, marcados):
            hits = contextos.get(split_conversation(example)[1]) if marcado else None
            if hits:
                history, question, answer = split_conversation(example)
                prefix = history + " " if history else ""

                def count(user_text):
                    return len(tokenizer.encode(prefix + chat_turn(user_text, answer)).ids)
                user_text = fit_context(count, question, " ".join(t for _, t in hits), block,
                                        max_words=MAX_CONTEXT_WORDS * len(hits))
                if user_text:
                    novo = prefix + chat_turn(user_text, answer)
                    if example in treino_desde:
                        treino_desde[novo] = treino_desde[example]
                    out.append(novo)
                    n += 1
                    continue
            out.append(example)
        saida.append(out)
        contagem.append(n)
    return saida, contagem


# Com janela >= 1024 o chat põe o histórico em toda mensagem (history_always): mais exemplos com trocas sem
# relação, e mais longas, para o modelo aprender a ignorá-las quando a pergunta não depende delas.
history_share = args.history_share if args.history_share is not None else (0.45 if history_always(block) else 0.3)
history_turns = 6 if history_always(block) else 4


def add_history(examples, pool, share, skip=frozenset()):
    """Põe 1 a history_turns trocas anteriores (sem relação) em parte dos exemplos: o modelo se acostuma a ver o
    histórico no prompt (memória de IA) e a usá-lo só quando ele importa, como nas conversas."""
    if not pool or share <= 0:
        return examples, 0
    out, n = [], 0
    for example in examples:
        if example not in skip and random.random() < share:
            for k in range(random.randint(1, history_turns), 0, -1):
                joined = " ".join(chat_turn(q, a) for q, a in random.sample(pool, k)) + " " + example
                if len(tokenizer.encode(joined).ids) <= block:
                    if example in treino_desde:  # as trocas emprestadas não são treinadas
                        treino_desde[joined] = treino_desde[example] + k
                    out.append(joined)
                    n += 1
                    break
            else:
                out.append(example)
        else:
            out.append(example)
    return out, n


if rag is not None:
    (qa_texts, syn_texts, conv_texts), (n_qa_ctx, n_syn_ctx, n_conv_ctx) = add_context(
        [qa_texts, syn_texts, conv_texts], args.rag_share)
    print(f"RAG: {n_qa_ctx} perguntas escritas à mão, {n_syn_ctx} automáticas e {n_conv_ctx} últimas perguntas de "
          "conversas ganharam Contexto")
else:
    print("RAG desligado: o fine-tuning segue sem exemplos com Contexto do RAG "
          "(os de data/qa/leitura.txt e da Wikipédia continuam).")

# Trocas curtas, sem contexto, para servir de histórico.
pool = [split_conversation(e)[1:] for e in qa_texts if e.count(USER_TOKEN) == 1 and "Contexto:" not in e]
pool = [(q, a) for q, a in pool if len(q.split()) <= 15 and len(a.split()) <= 25]
qa_texts, n_qa_hist = add_history(qa_texts, pool, history_share, skip=identity_texts)
syn_texts, n_syn_hist = add_history(syn_texts, pool, history_share)
conv_texts, n_conv_hist = add_history(conv_texts, pool, history_share / 2)
print(f"Memória de IA: {n_qa_hist + n_syn_hist + n_conv_hist} exemplos ganharam mensagens anteriores sem relação "
      f"(fração {history_share:g}, 1 a {history_turns} trocas)")

for sample in random.sample(syn_texts, min(4, len(syn_texts))):
    print("   ", sample[:160].replace("\n", " "))


def answer_mask(ids, first_turn):
    """Quais posições de ids são treinadas: as respostas (e o <|end|>) das trocas a partir de first_turn
    (None = só a última). A pergunta e as trocas anteriores viram -100."""
    starts = [i for i, t in enumerate(ids) if t == assistant_id]
    if first_turn is None:
        first_turn = len(starts) - 1
    first_turn = max(first_turn, len(starts) - args.conversa_max_respostas)
    mask = [False] * len(ids)
    for turn, start in enumerate(starts):
        if turn < first_turn:
            continue
        j = start + 1
        while j < len(ids):
            mask[j] = True
            if ids[j] == end_id:
                break
            j += 1
    return mask


def encode_chat(texts, identity=frozenset()):
    items, too_long = [], 0
    texts = [t for t in texts if t not in identity]  # a identidade é tratada à parte
    # Em lotes: o tokenizer usa todos os núcleos (com centenas de milhares de exemplos, um por um demorava).
    lotes = (tokenizer.encode_batch(texts[i:i + 20000]) for i in range(0, len(texts), 20000))
    for text, enc in zip(texts, (e for lote in lotes for e in lote)):
        ids = enc.ids
        if len(ids) > block:
            too_long += 1
            continue
        if assistant_id not in ids or end_id not in ids:
            continue
        # Exemplos comuns: só a ÚLTIMA resposta (as trocas antes dela são histórico emprestado). Conversas de
        # verdade (treino_desde): todas as respostas desde a primeira troca delas.
        mask = answer_mask(ids, treino_desde.get(text))
        inputs = ids[:-1]
        labels = [tok if mask[pos + 1] else -100 for pos, tok in enumerate(ids[1:])]
        items.append((inputs, labels))
    return items, too_long


# Resumos escritos à mão (pedidos de resumo com o texto na mensagem) ganham peso extra, como a identidade.
qa_texts += titulo_texts  # sem Contexto nem histórico, como o app pede
resumo_texts = [t for t in qa_texts if t not in identity_texts and wants_summary(split_conversation(t)[1])
                and not split_conversation(t)[1].startswith("Dê um título")]
resumo_set = set(resumo_texts)
qa_texts = [t for t in qa_texts if t not in resumo_set]
qa_data, qa_long = encode_chat(qa_texts, identity_texts)
resumo_data, _ = encode_chat(resumo_texts)
# Em ordem: a de um conjunto muda a cada execução, e o ponto de retomada precisa dos mesmos lotes.
id_data, _ = encode_chat(sorted(identity_texts))
syn_data, _ = encode_chat(syn_texts)
know_data, _ = encode_chat(know_texts)
sft_data, sft_long = encode_chat(sft_texts)
conv_data, conv_long = encode_chat(conv_texts)
if conv_long:
    print(f"Conversas: {conv_long} passam de {block} tokens e ficaram de fora (servem aos modelos de janela maior).")
if sft_long:
    print(f"GigaVerbo-v2-SFT: {sft_long} exemplos passam de {block} tokens e ficaram de fora.")
if qa_long:
    print(f"ATENÇÃO: {qa_long} exemplos do pergeresp passam de {block} tokens e foram descartados.")
if not syn_data:
    raise SystemExit("Não consegui gerar exemplos dos livros. Confira os .txt em data/books.")


def split(items):
    random.shuffle(items)
    n_val = max(1, int(len(items) * args.val_fraction)) if len(items) >= 10 else 0
    return items[n_val:], items[:n_val]


qa_train, qa_val = split(qa_data)
id_train, id_val = split(id_data)
resumo_train, resumo_val = split(resumo_data)
qa_val += id_val + resumo_val
syn_train, syn_val = split(syn_data)
know_train, know_val = split(know_data)
sft_train, sft_val = split(sft_data)
conv_train, conv_val = split(conv_data)

# Repete o pergeresp só o suficiente para ele ser ~qa_share dos exemplos de chat.
qa_repeat = 0
if qa_train:
    wanted = args.qa_share / (1 - args.qa_share) * len(syn_train)
    qa_repeat = min(args.max_qa_repeat, max(1, round(wanted / len(qa_train))))
know_repeat = args.conhecimento_repetir if know_train else 0
# Conversas: pelo menos conversa_share dos exemplos de chat (repetindo até conversa_max_repeat vezes).
conv_repeat = 0
if conv_train:
    resto = len(syn_train) + len(qa_train) * qa_repeat + len(know_train) * know_repeat + len(sft_train)
    wanted = args.conversa_share / (1 - args.conversa_share) * resto
    conv_repeat = min(args.conversa_max_repeat, max(1, round(wanted / len(conv_train))))
resumo_repeat = max(1, qa_repeat) * args.resumo_boost if resumo_train else 0
id_repeat = 0
if id_train:
    outros = (len(syn_train) + len(qa_train) * qa_repeat + len(resumo_train) * resumo_repeat
              + len(know_train) * know_repeat + len(sft_train) + len(conv_train) * conv_repeat)
    id_repeat = max(qa_repeat * args.identity_boost, min(16, math.ceil(args.identity_share * outros / len(id_train))))
print(f"Treino: {len(syn_train)} sintéticos + {len(qa_train)} do pergeresp (x{qa_repeat}) + "
      f"{len(id_train)} de identidade (x{id_repeat}) + {len(resumo_train)} resumos (x{resumo_repeat}) + "
      f"{len(know_train)} de conhecimento (x{know_repeat}) + {len(conv_train)} conversas (x{conv_repeat}) + "
      f"{len(sft_train)} do SFT | validação: {len(syn_val)} sintéticos + {len(qa_val)} escritos à mão + "
      f"{len(know_val)} de conhecimento + {len(conv_val)} conversas + {len(sft_val)} do SFT")
_mistura = {"sintéticos": len(syn_train), "escritos": len(qa_train) * qa_repeat, "identidade": len(id_train) * id_repeat,
            "resumos": len(resumo_train) * resumo_repeat, "conhecimento": len(know_train) * know_repeat,
            "conversas": len(conv_train) * conv_repeat, "SFT": len(sft_train)}
_total = max(1, sum(_mistura.values()))
print("Mistura por época: " + ", ".join(f"{k} {100 * v / _total:.0f}%" for k, v in _mistura.items() if v))

# Texto contínuo dos livros para o replay (numpy para economizar memória).
parts = [np.array(enc.ids + [eot_id], dtype=np.int32) for enc in tokenizer.encode_batch(book_texts)]
stream = torch.from_numpy(np.concatenate(parts)).long()
del parts
n_replay = round(args.batch_size * args.replay / (1 - args.replay)) if args.replay > 0 else 0


# Trechos de até 512 tokens: com o contexto de 2048 (100M), trechos da janela inteira só gastariam memória.
replay_len = min(block, 512)


def replay_items(n):
    if n == 0:
        return []
    starts = torch.randint(0, len(stream) - replay_len - 1, (n,)).tolist()
    return [(stream[s:s + replay_len].tolist(), stream[s + 1:s + replay_len + 1].tolist()) for s in starts]


# Lotes por número de tokens, com exemplos de tamanho parecido juntos. Antes eram 16 exemplos sorteados: quase
# todo lote tinha uma conversa longa do SFT, e os curtos eram completados com enchimento até ela (a GPU fazia
# contas à toa e cada época do 100M levava horas).
# Até batch-size exemplos por lote, como antes (o mesmo número de atualizações por época), mas agrupados por tamanho
# e com no máximo batch-size × min(janela, 512) tokens: os lotes de conversas longas ficam com menos exemplos.
tokens_lote = args.tokens_por_lote or args.batch_size * min(block, 512)
max_por_lote = args.batch_size


def make_batches(items, shuffle=True):
    """Divide os exemplos em lotes de até tokens_lote tokens (com o enchimento) e até max_por_lote exemplos.
    Ordena por tamanho dentro de blocos de 8192 exemplos sorteados e depois embaralha a ordem dos lotes."""
    ordem = list(range(len(items)))
    if shuffle:
        random.shuffle(ordem)
    lotes = []
    for c in range(0, len(ordem), 8192):
        lote, maior = [], 0
        for i in sorted(ordem[c:c + 8192], key=lambda i: len(items[i][0])):
            n = len(items[i][0])
            if lote and (max(maior, n) * (len(lote) + 1) > tokens_lote or len(lote) >= max_por_lote):
                lotes.append(lote)
                lote, maior = [], 0
            lote.append(i)
            maior = max(maior, n)
        if lote:
            lotes.append(lote)
    if shuffle:
        random.shuffle(lotes)
    return [[items[i] for i in lote] for lote in lotes]


def make_batch(items):
    longest = max(len(inp) for inp, _ in items)
    linhas = len(items)
    if device == "tpu":
        # Na TPU, cada formato de lote novo é compilado de novo (minutos perdidos a cada tamanho). Com o comprimento
        # em múltiplos de 128 e o número de linhas em múltiplos de 4, sobram poucos formatos; as linhas a mais são
        # só enchimento, sem perda (rótulos -100).
        longest = min(-(-longest // 128) * 128, max(block, longest))
        linhas = -(-linhas // 4) * 4
    xs, ys = [], []
    for inp, lab in items:
        pad = longest - len(inp)
        # Padding à direita: com máscara causal, as posições reais nunca enxergam o padding.
        xs.append(inp + [pad_id] * pad)
        ys.append(lab + [-100] * pad)
    for _ in range(linhas - len(items)):
        xs.append([pad_id] * longest)
        ys.append([-100] * longest)
    return torch.tensor(xs, device=device), torch.tensor(ys, device=device)


# bf16 na TPU e na A100/L4 (metade da memória; o de 100M não caberia em float32 com o lote inteiro). Na T4, fp16 com
# GradScaler (em float32, um modelo de 500M não caberia nos 16 GB).
amp = device != "cpu"
bf16 = acelerador.usa_bf16(device)
amp_dtype = torch.bfloat16 if bf16 else torch.float16
scaler = torch.amp.GradScaler("cuda", enabled=device == "cuda" and not bf16)


def batch_loss(items):
    x, y = make_batch(items)
    with torch.autocast(device_type=device, dtype=amp_dtype, enabled=amp):
        logits = model(x)
    return F.cross_entropy(logits.float().view(-1, logits.size(-1)), y.view(-1), ignore_index=-100)


def partes_que_cabem(items, fazer):
    """Chama fazer(lote); se faltar memória na GPU, divide o lote em dois e tenta cada metade. Sem isto, um lote
    grande demais derrubava o treino, e a retomada (que repete os mesmos lotes) cairia sempre no mesmo ponto."""
    try:
        fazer(items)
        return
    except torch.cuda.OutOfMemoryError:
        if len(items) < 2:
            raise
    # Fora do except: enquanto a exceção existe, os tensores dela continuam ocupando a memória.
    print(f"  faltou memória num lote de {len(items)} exemplos: fazendo em duas partes", flush=True)
    torch.cuda.empty_cache()
    partes_que_cabem(items[:len(items) // 2], fazer)
    partes_que_cabem(items[len(items) // 2:], fazer)


def rotulos(items):
    return sum(t != -100 for _, lab in items for t in lab)


def passo_do_lote(items):
    """Gradiente do lote inteiro, em partes se não couber de uma vez; devolve a perda média."""
    total, falta_dividir = rotulos(items), True

    def inteiro_ou_parte(parte):
        nonlocal valor, falta_dividir
        if len(parte) == len(items):
            optimizer.zero_grad(set_to_none=True)  # também apaga o que um backward interrompido deixou
        elif falta_dividir:
            optimizer.zero_grad(set_to_none=True)
            falta_dividir = False
        # Cada parte pesa pelo número de tokens treinados: a soma é a mesma média do lote inteiro.
        peso = rotulos(parte) / max(1, total) if len(parte) < len(items) else 1.0
        if peso == 0:
            return
        loss = batch_loss(parte) * peso
        scaler.scale(loss).backward()
        valor += loss.item()

    valor = 0.0
    partes_que_cabem(items, inteiro_ou_parte)
    return valor


@torch.no_grad()
def validate(items):
    if not items:
        return float("nan")
    model.eval()
    lotes = make_batches(items, shuffle=False)
    # Média por exemplo (cada lote pesa pelo número de exemplos, como antes com lotes do mesmo tamanho).
    total = 0.0
    for lote in lotes:
        partes = []  # (perda, tokens treinados): um lote dividido dá a mesma média que inteiro
        partes_que_cabem(lote, lambda parte: partes.append((batch_loss(parte).item(), rotulos(parte))))
        total += sum(l * n for l, n in partes if n) / max(1, sum(n for _, n in partes)) * len(lote)
    model.train()
    return total / len(items)


SAMPLE_HISTORY = [("Qual é a capital da França?", "A capital da França é Paris.")]
SAMPLE_PROMPTS = [
    "Qual é o seu nome?", "Oi", "O que é um vulcão?", "Quem foi Santos Dumont?", "Qual é a capital da França?",
    "Complete a frase: Quem espera", "Escreva uma frase com a palavra noite.",
    # Um texto com uma ideia central e detalhes para cortar (o do menino era uma lista de ações sem o que resumir).
    "Resuma em uma frase: A prefeitura de Lagoa Bonita começou a trocar as lâmpadas antigas da iluminação pública "
    "por lâmpadas de LED. A troca deve terminar em seis meses e vai alcançar quase quatro mil postes. Segundo a "
    "prefeitura, as novas lâmpadas gastam cerca de metade da energia e duram muito mais, o que vai reduzir a conta "
    "de luz do município. Os moradores também esperam ruas mais claras e seguras à noite. O dinheiro economizado "
    "deve ser usado na reforma das praças.",
]


@torch.no_grad()
def show_samples():
    if args.sem_amostras:
        return
    model.eval()
    # Na TPU, a geração token a token muda o formato a cada passo (seria compilada de novo a cada token): as
    # respostas de teste saem de uma cópia do modelo no processador.
    m, dev = model, device
    if device == "tpu":  # um modelo novo com os pesos trazidos (copiar os tensores da TPU direto não é garantido)
        m, dev = build_model(cfg, dropout=0.0), "cpu"
        m.load_state_dict(acelerador.para_cpu(model.state_dict()))
        m.eval()
    for question in SAMPLE_PROMPTS:
        prompt, source = build_prompt(question, tokenizer, block, rag, None, max_new_tokens=60)
        answer = generate(m, tokenizer, prompt, dev, max_new_tokens=60, avoid_copy=wants_summary(question))
        print(f"   Você: {question}\n   LLM:  {with_citation(answer, source)}")
    # Memória de IA: a pergunta só faz sentido com a anterior.
    prompt, source = build_prompt("E da Itália?", tokenizer, block, rag, None, 60, SAMPLE_HISTORY)
    answer = generate(m, tokenizer, prompt, dev, max_new_tokens=60)
    print(f"   (depois de \"{SAMPLE_HISTORY[0][0]}\") Você: E da Itália?\n   LLM:  {with_citation(answer, source)}")
    if history_always(block):  # memória de verdade: o fato foi dito duas trocas antes
        hist = [("Meu nome é Ana e tenho um gato chamado Tom.", "Prazer, Ana! Vou lembrar do Tom.")] + SAMPLE_HISTORY
        prompt, _ = build_prompt("Qual é o nome do meu gato?", tokenizer, block, rag, None, 60, hist)
        answer = generate(m, tokenizer, prompt, dev, max_new_tokens=60)
        print(f"   (depois de \"{hist[0][0]}\" e da França) Você: Qual é o nome do meu gato?\n   LLM:  {answer}")
    model.train()


# ---------- Treino ----------
optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01,
                              **({"fused": True} if device == "cuda" else {}),  # fundido: ~5% mais rápido
                              **({"foreach": False} if device == "tpu" else {}))  # sem copiar todos os pesos de uma vez


def epoch_batches():
    return make_batches(syn_train + qa_train * qa_repeat + id_train * id_repeat + resumo_train * resumo_repeat
                        + know_train * know_repeat + conv_train * conv_repeat
                        + sft_train)


# Validação com uma amostra fixa de cada tipo (com o SFT e o conhecimento seriam dezenas de milhares por época).
for nome in ("syn_val", "qa_val", "know_val", "sft_val", "conv_val"):
    if len(globals()[nome]) > args.val_max:
        globals()[nome] = random.sample(globals()[nome], args.val_max)

primeiros_lotes = epoch_batches()
steps_per_epoch = len(primeiros_lotes)
total_steps = steps_per_epoch * args.epochs
warmup = min(100, total_steps // 10)
tokens_epoca = sum(len(inp) for lote in primeiros_lotes for inp, _ in lote)
print(f"{steps_per_epoch} lotes por época ({tokens_epoca / 1e6:.0f} milhões de tokens de chat), até {total_steps} "
      f"no total (cada lote: até {tokens_lote} tokens / {max_por_lote} exemplos de chat + {n_replay} trechos de livro)")


def lr_at(step):
    if step < warmup:
        return lr * (step + 1) / warmup
    progress = (step - warmup) / max(1, total_steps - warmup)
    if args.horas:  # com limite de tempo, a taxa chega ao mínimo até ele, mesmo que a época não termine
        progress = max(progress, (time.time() - inicio_treino) / (args.horas * 3600))
    return lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(progress, 1.0))))



best_val, bad_epochs, step = float("inf"), 0, 0
best_path = out_dir / "finetuned.pt"

# ---------- Ponto de retomada ----------
# Se a sessão cair (limite de 6 h, máquina desligada), rodar de novo com as mesmas opções continua daqui. A
# assinatura impede misturar treinos: outro pré-treino ou outras opções começam do zero.
last_path = out_dir / "finetuned_last.pt"
NAO_MUDAM_O_TREINO = {"sem_amostras", "no_backup", "ponto_cada"}
assinatura = json.dumps({"opcoes": {k: v for k, v in sorted(vars(args).items()) if k not in NAO_MUDAM_O_TREINO},
                         "pretreino": [ckpt["step"], ckpt["val_loss"], n_params]}, sort_keys=True)
retomada = None
if last_path.exists():
    retomada = acelerador.abrir_retomada(last_path)
    if retomada["assinatura"] != assinatura:
        print("Há um ponto de retomada de um treino com outras opções (ou outro pré-treino): começando do zero.")
        retomada = None
ponto_epoca, ponto_k, ponto_running, ponto_tempo = 1, 0, 0.0, 0.0
if retomada:
    model.load_state_dict(retomada["model"])
    acelerador.carregar_otimizador(optimizer, retomada["optimizer"])
    if retomada["scaler"]:
        scaler.load_state_dict(retomada["scaler"])
    ponto_epoca, ponto_k, step = retomada["epoch"], retomada["k"], retomada["step"]
    ponto_running, ponto_tempo = retomada["running"], retomada["tempo"]
    best_val, bad_epochs = retomada["best_val"], retomada["bad_epochs"]
    if retomada["total_steps"] != total_steps:
        print(f"Aviso: os dados mudaram desde o ponto de retomada ({retomada['total_steps']} lotes antes, "
              f"{total_steps} agora); continuando assim mesmo.")
    print(f"Retomando o fine-tuning: época {ponto_epoca}, {ponto_k} lotes já feitos.", flush=True)
else:
    print("\nAntes do fine-tuning:")
    show_samples()


def salvar_ponto(epoch, k, running, estado_lotes):
    if args.ponto_cada <= 0:
        return
    tmp = last_path.with_suffix(".tmp")
    acelerador.salvar({"assinatura": assinatura, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                       "scaler": scaler.state_dict(), "epoch": epoch, "k": k, "step": step, "running": running,
                       "tempo": time.time() - inicio_treino, "best_val": best_val, "bad_epochs": bad_epochs,
                       "total_steps": total_steps, "lotes": estado_lotes, "rng_python": random.getstate(),
                       "rng_torch": torch.get_rng_state(),
                       "rng_cuda": torch.cuda.get_rng_state() if device == "cuda" else None}, tmp, device)
    os.replace(tmp, last_path)

# O finetuned.pt é sobrescrito a cada melhora: antes, guarda o anterior em checkpoints/backups/ (os 3 últimos).
if best_path.exists() and not args.no_backup and not retomada:
    backups = out_dir / "backups"
    backups.mkdir(exist_ok=True)
    quando = time.strftime("%Y-%m-%d_%H%M", time.localtime(best_path.stat().st_mtime))
    shutil.copy2(best_path, backups / f"finetuned_{quando}.pt")
    for velho in sorted(backups.glob("finetuned_*.pt"))[:-3]:
        velho.unlink()
    print(f"Backup do finetuned.pt anterior: {backups / f'finetuned_{quando}.pt'}")
model.train()

inicio_treino, acabou_o_tempo = time.time() - ponto_tempo, False
ultimo_ponto = time.time()
for epoch in range(ponto_epoca, args.epochs + 1):
    retomando = retomada is not None and epoch == ponto_epoca
    # O estado do sorteio antes de montar os lotes da época: é o que permite remontá-los na retomada.
    estado_lotes = retomada["lotes"] if retomando and retomada["lotes"] else random.getstate()
    if epoch == 1:
        lotes = primeiros_lotes
    else:
        random.setstate(estado_lotes)
        lotes = epoch_batches()
    running, recente, n_recente, feitos_tokens, pular = 0.0, 0.0, 0, 0, 0
    if retomando:
        running, pular = ponto_running, min(ponto_k, len(lotes))
        random.setstate(retomada["rng_python"])
        torch.set_rng_state(retomada["rng_torch"])
        if device == "cuda" and retomada["rng_cuda"] is not None:
            torch.cuda.set_rng_state(retomada["rng_cuda"])
        retomada = None
    k = pular
    inicio = ultimo_aviso = time.time()
    for k, lote in enumerate(lotes[pular:], pular + 1):
        for group in optimizer.param_groups:
            group["lr"] = lr_at(step)
        valor = passo_do_lote(lote + replay_items(n_replay))
        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(optimizer)
        scaler.update()
        running += valor
        recente += valor
        n_recente += 1
        feitos_tokens += sum(len(inp) for inp, _ in lote)
        step += 1
        agora = time.time()
        acabou_o_tempo = bool(args.horas) and agora - inicio_treino > args.horas * 3600
        if agora - ultimo_aviso >= 120 or k == len(lotes) or acabou_o_tempo:
            vel = feitos_tokens / max(1e-6, agora - inicio)
            falta = (len(lotes) - k) * (agora - inicio) / (k - pular)
            print(f"  época {epoch}: {k}/{len(lotes)} lotes | loss {recente / n_recente:.4f} | "
                  f"{vel / 1000:.0f} mil tokens/s | faltam ~{falta / 60:.0f} min", flush=True)
            ultimo_aviso, recente, n_recente = agora, 0.0, 0
        if acabou_o_tempo:
            print(f"Limite de {args.horas:g} h: parado em {k} de {len(lotes)} lotes da época {epoch}; "
                  "validando e salvando.", flush=True)
            break
        if agora - ultimo_ponto >= args.ponto_cada * 60:
            salvar_ponto(epoch, k, running, estado_lotes)
            ultimo_ponto = time.time()

    syn_v, qa_v = validate(syn_val), validate(qa_val)
    know_v, sft_v, conv_v = validate(know_val), validate(sft_val), validate(conv_val)
    # Critério de parada: livros, escritos à mão e conversas contam igual (conversas: todas as respostas).
    partes = [v for v in (syn_v, qa_v, conv_v) if not math.isnan(v)]
    combined = sum(partes) / len(partes)
    note = ""
    if combined < best_val:
        best_val, bad_epochs, note = combined, 0, "  <- melhor, salvo"
        meta = {k: {"true": True, "false": False}.get(v.lower(), v)
                for k, v in (m.split("=", 1) for m in args.meta)}
        acelerador.salvar({"model": model.state_dict(), "config": cfg, "val_loss": combined,
                           "finetuned": True, **meta}, best_path, device)
    else:
        bad_epochs += 1
    print(f"\népoca {epoch} | treino {running / max(1, k):.4f} | val livros {syn_v:.4f} | "
          f"val pergeresp {qa_v:.4f}" + (f" | val conhecimento {know_v:.4f}" if know_val else "")
          + (f" | val SFT {sft_v:.4f}" if sft_val else "") + (f" | val conversa {conv_v:.4f}" if conv_val else "")
          + note, flush=True)
    show_samples()
    if acabou_o_tempo:
        break
    if bad_epochs >= args.patience:
        print("Early stopping.")
        break
    if epoch < args.epochs:  # a época terminou: a retomada começa na próxima
        salvar_ponto(epoch + 1, 0, 0.0, random.getstate())
        ultimo_ponto = time.time()

# Terminou: o ponto de retomada não serve mais (e ocupa 3 vezes o tamanho do modelo).
last_path.unlink(missing_ok=True)
last_path.with_suffix(".tmp").unlink(missing_ok=True)
print("=" * 40)
print(f"Fine-tuning concluído. Melhor val: {best_val:.4f} -> {best_path}")
print("Se ainda repetir o pergeresp: rode de novo com mais sintéticos (--synthetic 20000) ou --lr menor.")
print("Converse com: python chat.py")
