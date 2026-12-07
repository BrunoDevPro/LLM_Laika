"""Avaliação offline das sugestões de mensagem do WhatsApp (os exemplos de teste de tools/whatsapp.py).

    python tools/avaliar_whatsapp.py --checkpoints checkpoints --teste data/whatsapp/teste --eu "Seu nome"

Para cada mensagem de teste (o fim de cada conversa, que o fine-tuning não viu), o modelo recebe o mesmo prompt do
treino e, como no app, o começo da mensagem que a pessoa já "digitou" (--prefixos: 0, 1 e 3 palavras). A geração é
gulosa (sempre o token mais provável) e para no fim da mensagem. Mede, com o resto da mensagem verdadeira:
  palavra   a próxima palavra sugerida é a que a pessoa escreveu
  entre 3   a próxima palavra está entre as 3 palavras sugeridas (como os botões do app e de um teclado)
  3 palavras as próximas três batem (só nas mensagens que ainda têm três palavras)
  inteira   o resto inteiro da mensagem bate
As palavras são comparadas sem maiúsculas, acentos e pontuação. --eu mede também só as mensagens dessa pessoa (o que
o app vai sugerir); --base avalia o pré-treino, sem o fine-tuning, para comparar.

Privacidade: na tela, só números (no Colab pelo app, o registro da célula vai para o GitHub Actions, que é público).
Os exemplos (prompt, resposta certa e sugerida) vão para checkpoints/avaliacao/whatsapp_<data>.json, no Drive.
"""

import argparse
import json
import random
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import torch  # noqa: E402

from chat import load  # noqa: E402
from data_utils import ASSISTANT_TOKEN, END_TOKEN, EOT_TOKEN, PAD_TOKEN, USER_TOKEN, WHATSAPP_PROXIMA  # noqa: E402


def palavras(texto):
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [w for w in (p.strip(".,;:!?…\"'()[]") for p in t.split()) if w]


@torch.no_grad()
def completar(model, tok, prompt, prefixo, device, max_novos):
    """A mensagem inteira sugerida (o prefixo já digitado + a continuação gulosa até o <|end|>)."""
    texto = f"{USER_TOKEN} {prompt} {ASSISTANT_TOKEN}" + (f" {prefixo}" if prefixo else "")
    ids = tok.encode(texto).ids
    inicio = len(ids) - ids[::-1].index(tok.token_to_id(ASSISTANT_TOKEN))  # logo depois do <|assistant|>
    fim = tok.token_to_id(END_TOKEN)
    proibidos = [tok.token_to_id(t) for t in (USER_TOKEN, ASSISTANT_TOKEN, PAD_TOKEN, EOT_TOKEN)]
    # No primeiro token de uma sugestão, nem o fim nem o espaço sozinho ("Ġ"): depois do <|assistant|>, o espaço solto
    # é o token mais provável (no treino ele vem antes do <|end|>, em " <|end|>"), e a escolha gulosa terminava logo
    # depois dele, com a sugestão vazia. Um app que sugira mensagens precisa da mesma regra.
    nunca_primeiro = [fim, tok.token_to_id("Ġ")]
    past, feitos = None, 0
    for passo in range(max_novos):
        if len(ids) >= model.block_size:
            break
        logits, past = model.forward_cached(torch.tensor([ids[feitos:]], device=device), past)
        feitos = len(ids)
        logits = logits[0].float()
        for t in proibidos + (nunca_primeiro if passo == 0 else []):
            if t is not None:
                logits[t] = -float("inf")
        prox = int(logits.argmax())
        if prox == fim:
            break
        ids.append(prox)
        # A mensagem acabou e o modelo começou a de outra pessoa ("\n[Ana] ..."): para (o app faz o mesmo).
        if "\n[" in tok.decode(ids[max(inicio, len(ids) - 3):]):
            break
    texto = tok.decode(ids[inicio:])
    return texto.split("\n[")[0].strip()


class Vocab:
    """Por token: começa uma palavra nova (o texto começa com espaço) ou tem quebra de linha (como o core/Whatsapp)."""

    def __init__(self, tok, n):
        textos = [tok.decode([t]) for t in range(n)]
        self.comeca = torch.tensor([bool(s) and s[0].isspace() for s in textos])
        self.quebra = torch.tensor(["\n" in s for s in textos])
        self.fim, self.espaco = tok.token_to_id(END_TOKEN), tok.token_to_id("Ġ")
        self.proibidos = [i for i in (tok.token_to_id(t) for t in (USER_TOKEN, ASSISTANT_TOKEN, PAD_TOKEN, EOT_TOKEN,
                                                                     "[UNK]")) if i is not None]


@torch.no_grad()
def tres_palavras(model, tok, voc, prompt, prefixo, device, max_tokens=6):
    """As 3 palavras que o app mostra depois do que já foi digitado (palavras inteiras): os 3 tokens mais prováveis
    que começam uma palavra, cada um completado (guloso) até o fim da palavra. Igual ao core/Whatsapp do app."""
    ids = tok.encode(f"{USER_TOKEN} {prompt} {ASSISTANT_TOKEN}" + (f" {prefixo}" if prefixo else "")).ids
    if len(ids) >= model.block_size:
        return []
    logits, past = model.forward_cached(torch.tensor([ids], device=device), None)
    l = logits[0].float().cpu()
    l[voc.proibidos + [voc.fim, voc.espaco]] = -float("inf")
    l[~voc.comeca[:len(l)] | voc.quebra[:len(l)]] = -float("inf")
    saida = []
    for c in torch.topk(l, 3).indices.tolist():
        if l[c] == -float("inf"):
            continue
        seq, p = [c], past
        for _ in range(max_tokens - 1):
            if len(ids) + len(seq) >= model.block_size:
                break
            lk, p = model.forward_cached(torch.tensor([[seq[-1]]], device=device), p)
            lk = lk[0].float().cpu()
            lk[voc.proibidos] = -float("inf")
            prox = int(lk.argmax())
            if prox == voc.fim or voc.comeca[prox] or voc.quebra[prox]:
                break
            seq.append(prox)
        palavra = tok.decode(seq).strip()
        if palavra and "\ufffd" not in palavra:
            saida.append(palavra)
    return saida


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoints", default="checkpoints")
    ap.add_argument("--teste", default="data/whatsapp/teste")
    ap.add_argument("--base", action="store_true", help="avalia o pré-treino (pretrain_best.pt), sem o fine-tuning")
    ap.add_argument("--eu", default="", help="seu nome como aparece na exportação: mede também só as suas mensagens")
    ap.add_argument("--n", type=int, default=600, help="mensagens de teste avaliadas (sorteadas)")
    ap.add_argument("--prefixos", default="0,1,3", help="palavras já digitadas antes de pedir a sugestão")
    ap.add_argument("--max-novos", type=int, default=24, help="tokens gerados no máximo por sugestão")
    ap.add_argument("--amostras", type=int, default=40, help="exemplos guardados no arquivo (não na tela)")
    ap.add_argument("--semente", type=int, default=0)
    args = ap.parse_args()

    exemplos = []
    for f in sorted(Path(args.teste).glob("*.jsonl")):
        for linha in f.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                dados = json.loads(linha)
                prompt, resposta = dados[0]
                # Quem escreveu: no teste novo vem à parte (o prompt não tem mais o nome); nos antigos, no prompt.
                falante = (dados[1].get("falante") if len(dados) > 1 else
                           prompt.rsplit("\n", 1)[-1].removeprefix(WHATSAPP_PROXIMA))
                exemplos.append((prompt, resposta, falante))
    if not exemplos:
        raise SystemExit(f"Nenhum exemplo de teste em {args.teste}: rode tools/whatsapp.py antes.")
    random.Random(args.semente).shuffle(exemplos)
    meus = [e for e in exemplos if args.eu and e[2] == args.eu]
    grupos = {"todas as pessoas": exemplos[:args.n]}
    if args.eu:
        if not meus:
            print("Aviso: nenhuma mensagem de teste com o nome dado em --eu (confira como ele aparece na exportação).")
        else:
            grupos["só as suas"] = meus[:args.n]

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, tok = load(args.checkpoints, args.base, device)
    voc = Vocab(tok, tok.get_vocab_size())
    prefixos = [int(p) for p in args.prefixos.split(",") if p.strip()]
    resultado = {"modelo": "pretrain_best.pt" if args.base else "finetuned.pt", "data": time.strftime("%Y-%m-%d %H:%M"),
                 "prefixos": prefixos, "grupos": {}, "amostras": []}
    inicio = time.time()
    for nome_grupo, lista in grupos.items():
        print(f"\n{nome_grupo}: {len(lista)} mensagens de teste ({resultado['modelo']})")
        resultado["grupos"][nome_grupo] = {}
        for k in prefixos:
            conta = {"n": 0, "palavra": 0, "entre3": 0, "n3": 0, "tres": 0, "inteira": 0, "vazia": 0}
            for prompt, resposta, falante in lista:
                certas = palavras(resposta)
                if len(certas) <= k:
                    continue
                prefixo = " ".join(resposta.split()[:k])
                sugerida = completar(model, tok, prompt, prefixo, device, args.max_novos)
                previstas = palavras(sugerida)[k:]
                resto = certas[k:]
                conta["n"] += 1
                conta["vazia"] += not previstas
                conta["palavra"] += bool(previstas) and previstas[0] == resto[0]
                botoes = [palavras(w)[:1] for w in tres_palavras(model, tok, voc, prompt, prefixo, device)]
                conta["entre3"] += [resto[0]] in botoes
                if len(resto) >= 3:
                    conta["n3"] += 1
                    conta["tres"] += previstas[:3] == resto[:3]
                conta["inteira"] += previstas == resto
                if len(resultado["amostras"]) < args.amostras and nome_grupo == "todas as pessoas":
                    resultado["amostras"].append({"prompt": prompt, "digitado": prefixo, "certa": resposta,
                                                  "sugerida": sugerida})
            n = max(1, conta["n"])
            linha = {"mensagens": conta["n"], "palavra": conta["palavra"] / n, "entre_3": conta["entre3"] / n,
                     "tres_palavras": conta["tres"] / max(1, conta["n3"]), "inteira": conta["inteira"] / n,
                     "sem_sugestao": conta["vazia"] / n}
            resultado["grupos"][nome_grupo][f"{k} palavras digitadas"] = linha
            print(f"  {k} palavra(s) digitada(s): próxima palavra {100 * linha['palavra']:.1f}% | entre as 3 "
                  f"{100 * linha['entre_3']:.1f}% | próximas 3 "
                  f"{100 * linha['tres_palavras']:.1f}% | resto inteiro {100 * linha['inteira']:.1f}% "
                  f"({conta['n']} mensagens)", flush=True)
    pasta = Path(args.checkpoints) / "avaliacao"
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"whatsapp_{time.strftime('%Y-%m-%d_%H%M')}{'_base' if args.base else ''}.json"
    arquivo.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{time.time() - inicio:.0f} s. Números e {len(resultado['amostras'])} exemplos em {arquivo} "
          "(os exemplos só no arquivo, não aqui).")


if __name__ == "__main__":
    main()
