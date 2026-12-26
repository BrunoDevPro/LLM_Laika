"""Confere os arquivos de mensagens e conversas novas da Laika antes da entrega.

    python validar_dados.py <pasta com os .jsonl>            (durante a geração: aprova lotes parciais)
    python validar_dados.py <pasta com os .jsonl> --final    (entrega: também exige todas as metas cumpridas)

Cada linha de cada .jsonl é uma lista JSON de 1 a 5 trocas [pergunta, resposta]:
    [["Pergunta 1", "Resposta 1"], ["Pergunta 2", "Resposta 2"]]

Nomes dos arquivos:
    mensagens_<categoria>_NN.jsonl   -> só itens de 1 troca
    conversas_<N>trocas_NN.jsonl     -> só itens de N trocas (N = 2, 3, 4 ou 5)

Termina com "APROVADO" ou com a lista de problemas (e código de saída 1).
"""

import collections
import json
import os
import random
import re
import sys
import unicodedata
from pathlib import Path

CATEGORIAS = {
    "escrita": 8600, "diaadia": 3500, "pedidos": 3000, "curiosidades": 3000, "mundo": 3000,
    "imaginacao": 2000, "sentimentos": 1500, "simnao": 1500, "laika": 1000, "brincadeiras": 1000,
    "ia": 500, "naosei": 1000,
}
CONVERSAS = {2: 4300, 3: 3300, 4: 2100, 5: 1100}

MAX_PALAVRAS_PERGUNTA = 80
MAX_PALAVRAS_PERGUNTA_COM_TEXTO = 220   # pedidos de reescrever/resumir trazem o texto junto
MAX_PALAVRAS_RESPOSTA = 180
MAX_PALAVRAS_CONVERSA = 1000
MAX_ABERTURA = 0.01      # nenhuma abertura (3 primeiras palavras da resposta) em mais de 1% das respostas
MAX_ABERTURA_CAT = 0.03  # nem em mais de 3% das respostas de uma categoria
MIN_DISTINCT2 = 0.40     # pares de palavras distintos numa amostra de 5.000 respostas
# A mesma pergunta de seguimento ("Pode fazer mais curto?") pode repetir até 200 vezes: as mensagens do usuário não
# entram na perda do treino (só as respostas), então repetir pedidos não causa decoreba. Respostas: sempre únicas.
MAX_PERGUNTA_SEGUIMENTO = 200
CONTEXTO = re.compile(r"^\s*contexto\s*:", re.I)  # o formato do RAG ("Contexto: ...") não pode abrir um texto

PROIBIDAS = [
    "chatgpt", "openai", "gpt", "gemini", "claude", "anthropic", "copilot", "llama", "qwen", "mistral",
    "bard", "alexa", "siri", "madeira", "areia",
]
FRASES_PROIBIDAS = [
    "legal vou lembrar do seu time", "que bom em que posso ajudar hoje", "oi tudo bem com voce",
    "o mar azul vem me chamar", "sem problema corrigido", "tudo bem vou lembrar do jeito certo",
    "entendi anotei a correcao", "otima pergunta", "excelente pergunta", "boa pergunta",
    "como modelo de linguagem nao", "como uma ia nao", "espero ter ajudado",
]
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️]")
MARKDOWN = re.compile(r"(\*\*|__|^#|```|^\s*[-*] \*\*)", re.M)


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s).split())


def palavras(s):
    return len(s.split())


# Tamanho natural: conversa, sim ou não e curiosidade têm 1 a 3 frases, a maioria com 1 ou 2; 4 ou 5 só quando a
# pergunta pede explicação ou passo a passo
CURTAS = {"diaadia", "curiosidades", "mundo", "imaginacao", "sentimentos", "simnao", "laika", "ia", "naosei"}
PEDE_EXPLICACAO = re.compile(r"\b(expli\w*|passo|como|por que)\b")
MAX_COM_3_OU_MAIS = 0.50
MIN_RESPOSTAS_TAMANHO = 50
MAX_INICIO_PEDIDO = 0.02         # as mesmas 3 primeiras palavras em no máximo 2% dos pedidos (primeira mensagem)
MIN_PEDIDOS_INICIO = 200
MAX_SIMNAO_REPETE = 0.50         # a maioria das respostas de sim ou não não repete a pergunta
LISTA_PROIBIDA = Path(__file__).with_name("perguntas_proibidas.txt")  # perguntas de data/avaliacao
VAZIAS = set("a o as os um uma de da do das dos e em no na nos nas que se ou por para com ao aos".split())


def n_frases(s):
    """Frases de uma resposta: fins de frase, e cada linha conta pelo menos uma."""
    return sum(max(1, len(re.findall(r'[.!?…]+(?=\s|$|["”\'])', l))) for l in s.split("\n") if l.strip())


def significativas(s):
    return {w for w in norm(s).split() if w not in VAZIAS}


def main(pasta, final=False):
    pasta = Path(pasta)
    erros, avisos = [], []
    por_cat = collections.Counter()
    por_trocas = collections.Counter()
    primeiras, respostas, seguimentos = {}, {}, collections.Counter()
    aberturas, aberturas_cat = collections.Counter(), collections.defaultdict(collections.Counter)
    simnao = collections.Counter()
    todas = []
    tamanhos = collections.defaultdict(collections.Counter)
    inicios = collections.Counter()
    sn_perguntas, sn_repete = [], 0
    avaliacao = {norm(l) for l in LISTA_PROIBIDA.read_text(encoding="utf-8").splitlines() if l.strip()}

    arquivos = sorted(pasta.glob("*.jsonl"))
    if not arquivos:
        print("Nenhum .jsonl em", pasta)
        sys.exit(1)
    for arq in arquivos:
        m1 = re.fullmatch(r"mensagens_([a-z]+)_(\d{2})\.jsonl", arq.name)
        m2 = re.fullmatch(r"conversas_([2-5])trocas_(\d{2})\.jsonl", arq.name)
        if not (m1 or m2):
            erros.append(f"{arq.name}: nome fora do padrão")
            continue
        cat = m1.group(1) if m1 else None
        if m1 and cat not in CATEGORIAS:
            erros.append(f"{arq.name}: categoria desconhecida '{cat}'")
            continue
        n_esperado = 1 if m1 else int(m2.group(1))
        for num, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
            onde = f"{arq.name}:{num}"
            if not linha.strip():
                erros.append(f"{onde}: linha vazia")
                continue
            try:
                item = json.loads(linha)
            except ValueError as e:
                erros.append(f"{onde}: JSON inválido ({e})")
                continue
            if (not isinstance(item, list) or len(item) != n_esperado
                    or not all(isinstance(t, list) and len(t) == 2 and all(isinstance(x, str) and x.strip()
                                                                            for x in t) for t in item)):
                erros.append(f"{onde}: precisa ser uma lista de {n_esperado} troca(s) [pergunta, resposta]")
                continue
            if m1:
                por_cat[cat] += 1
            else:
                por_trocas[n_esperado] += 1
            total = 0
            for i, (q, a) in enumerate(item):
                total += palavras(q) + palavras(a)
                for txt, papel in ((q, "pergunta"), (a, "resposta")):
                    if "<|" in txt:
                        erros.append(f"{onde}: {papel} com token especial")
                    if CONTEXTO.match(txt):
                        erros.append(f"{onde}: {papel} começando com 'Contexto:' (formato do RAG)")
                    if EMOJI.search(txt):
                        erros.append(f"{onde}: {papel} com emoji")
                    if MARKDOWN.search(txt):
                        erros.append(f"{onde}: {papel} com markdown (negrito, títulos, código)")
                    if txt != txt.strip() or "  " in txt:
                        erros.append(f"{onde}: {papel} com espaços sobrando")
                    n = norm(txt)
                    for p in PROIBIDAS:
                        if re.search(rf"\b{p}\b", n):
                            erros.append(f"{onde}: {papel} com palavra proibida '{p}'")
                    for f in FRASES_PROIBIDAS:
                        if f in n:
                            erros.append(f"{onde}: {papel} com frase proibida '{f}'")
                limite_q = MAX_PALAVRAS_PERGUNTA_COM_TEXTO if ("\n" in q or palavras(q) > 60) else MAX_PALAVRAS_PERGUNTA
                if palavras(q) > limite_q:
                    erros.append(f"{onde}: pergunta com {palavras(q)} palavras (máx. {limite_q})")
                if palavras(a) > MAX_PALAVRAS_RESPOSTA:
                    erros.append(f"{onde}: resposta com {palavras(a)} palavras (máx. {MAX_PALAVRAS_RESPOSTA})")
                nq, na = norm(q), norm(a)
                tamanhos[cat or f"conversas{n_esperado}"][n_frases(a)] += 1
                if nq in avaliacao:
                    erros.append(f"{onde}: pergunta igual a uma de data/avaliacao")
                if i == 0:
                    inicios[" ".join(nq.split()[:3])] += 1
                if "terceira pessoa" in nq:
                    if na.startswith("a pessoa"):
                        erros.append(f"{onde}: terceira pessoa com 'A pessoa'")
                    if not re.search(r"[^.!?:\n\s]\s+[A-ZÀ-Ú][a-zà-ú]+", q):
                        erros.append(f"{onde}: terceira pessoa sem dizer o nome de quem é")
                if cat in CURTAS and n_frases(a) > 3 and not PEDE_EXPLICACAO.search(nq):
                    erros.append(f"{onde}: {n_frases(a)} frases sem a pergunta pedir explicação (máx. 3)")
                if re.search(r"\bobrigado\b" if cat != "escrita" else r"\bobrigad[oa]\b", na) and "obrigad" not in nq:
                    erros.append(f"{onde}: 'obrigado/obrigada' sem pista de gênero (use 'agradeço')")
                if cat == "escrita":
                    dados = " ".join(x for x, _ in item[:i + 1])
                    sem_lista = re.sub(r"(?m)^\s*\d+[.)]\s+", "", a)
                    novos = set(re.findall(r"\d+", sem_lista)) - set(re.findall(r"\d+", dados))
                    if novos:
                        erros.append(f"{onde}: número que o pedido não deu ({', '.join(sorted(novos))})")
                if cat == "simnao":
                    sq = significativas(q)
                    sn_perguntas.append((onde, sq))
                    sn_repete += len(sq & significativas(a)) >= 0.8 * len(sq)
                    if re.match(r"\s*não\b[^.!?]*, e não\b", a, re.I):
                        erros.append(f"{onde}: sim ou não no molde 'Não, X é A, e não B'")
                if i == 0:
                    if nq in primeiras:
                        erros.append(f"{onde}: primeira mensagem repetida (igual a {primeiras[nq]})")
                    primeiras.setdefault(nq, onde)
                else:
                    seguimentos[nq] += 1
                if na in respostas:
                    erros.append(f"{onde}: resposta repetida (igual a {respostas[na]})")
                respostas.setdefault(na, onde)
                ab = " ".join(na.split()[:3])
                aberturas[ab] += 1
                aberturas_cat[cat or f"conversas{n_esperado}"][ab] += 1
                todas.append(a)
                if cat == "simnao":
                    primeira = na.split()[0] if na else ""
                    if primeira not in ("sim", "nao"):
                        erros.append(f"{onde}: sim ou não precisa começar com 'Sim' ou 'Não'")
                    simnao[primeira] += 1
            if total > MAX_PALAVRAS_CONVERSA:
                erros.append(f"{onde}: conversa com {total} palavras (máx. {MAX_PALAVRAS_CONVERSA})")

    for q, n in seguimentos.items():
        if n > MAX_PERGUNTA_SEGUIMENTO:
            erros.append(f"pergunta de seguimento '{q}' repetida {n} vezes (máx. {MAX_PERGUNTA_SEGUIMENTO})")
    for c, t in tamanhos.items():
        tot = sum(t.values())
        if c in CURTAS and tot >= MIN_RESPOSTAS_TAMANHO:
            longas = sum(n for f, n in t.items() if f >= 3)
            if longas / tot > MAX_COM_3_OU_MAIS:
                erros.append(f"{c}: {100 * longas / tot:.0f}% das respostas com 3 frases ou mais (a maioria: 1 ou 2)")
    pedidos = sum(inicios.values())
    if pedidos >= MIN_PEDIDOS_INICIO:
        for ab, n in inicios.most_common():
            if n / pedidos <= MAX_INICIO_PEDIDO:
                break
            erros.append(f"pedidos começando com '{ab}': {100 * n / pedidos:.1f}% (máx. 2%)")
    if len(sn_perguntas) >= 30 and sn_repete / len(sn_perguntas) > MAX_SIMNAO_REPETE:
        erros.append(f"simnao: {100 * sn_repete / len(sn_perguntas):.0f}% das respostas repetem a pergunta")
    for i, (onde, a) in enumerate(sn_perguntas):
        for outra, b in sn_perguntas[:i]:
            if len(a & b) >= 0.6 * max(1, len(a | b)):
                erros.append(f"{onde}: par espelhado com {outra}")
                break
    n_resp = max(1, len(todas))
    for ab, n in aberturas.most_common(5) if n_resp >= 1000 else []:  # com poucas respostas, % não diz nada
        if n / n_resp > MAX_ABERTURA:
            erros.append(f"abertura '{ab}' em {100 * n / n_resp:.1f}% das respostas (máx. {100 * MAX_ABERTURA:.0f}%)")
    for cat, c in aberturas_cat.items():
        tot = sum(c.values())
        if tot >= 300:
            ab, n = c.most_common(1)[0]
            if n / tot > MAX_ABERTURA_CAT:
                erros.append(f"{cat}: abertura '{ab}' em {100 * n / tot:.1f}% (máx. {100 * MAX_ABERTURA_CAT:.0f}%)")
    if simnao:
        s = simnao["sim"] / max(1, sum(simnao.values()))
        if not 0.4 <= s <= 0.6:
            erros.append(f"simnao: {100 * s:.0f}% começam com 'Sim' (precisa ficar entre 40% e 60%)")
    amostra = random.Random(0).sample(todas, min(5000, len(todas)))
    pares = [tuple(w[i:i + 2]) for r in amostra for w in [norm(r).split()] for i in range(len(w) - 1)]
    d2 = len(set(pares)) / max(1, len(pares))
    if len(todas) >= 1000 and d2 < MIN_DISTINCT2:
        erros.append(f"distinct-2 = {d2:.3f} (mínimo {MIN_DISTINCT2})")

    print("Mensagens por categoria (feito / meta):")
    for cat, meta in CATEGORIAS.items():
        marca = "" if por_cat[cat] >= meta else "   <- falta"
        print(f"  {cat:13s} {por_cat[cat]:6d} / {meta}{marca}")
        if por_cat[cat] < meta:
            avisos.append(f"{cat}: {por_cat[cat]} de {meta}")
    print("Conversas por número de trocas (feito / meta):")
    for n, meta in CONVERSAS.items():
        marca = "" if por_trocas[n] >= meta else "   <- falta"
        print(f"  {n} trocas      {por_trocas[n]:6d} / {meta}{marca}")
        if por_trocas[n] < meta:
            avisos.append(f"conversas de {n} trocas: {por_trocas[n]} de {meta}")
    print(f"Respostas: {len(todas)} | distinct-2 (amostra de 5 mil): {d2:.3f} | "
          f"aberturas mais comuns: {', '.join(f'{a!r} {100 * n / n_resp:.2f}%' for a, n in aberturas.most_common(3))}")
    if simnao:
        print(f"Sim ou não: {simnao['sim']} começam com Sim, {simnao['nao']} com Não")

    if final and avisos:
        erros += [f"meta não cumprida: {a}" for a in avisos]
    if erros:
        print(f"\n{len(erros)} PROBLEMA(S):")
        for e in erros[:int(os.environ.get("MAX_ERROS", 200))]:
            print("  -", e)
        if len(erros) > 200:
            print(f"  ... e mais {len(erros) - 200}")
        sys.exit(1)
    if avisos:
        print("\nLOTE APROVADO (formato e variedade ok; para a entrega, rode com --final; ainda faltam: "
              + "; ".join(avisos) + ")")
    else:
        print("\nAPROVADO")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--final"]
    main(args[0] if args else ".", final="--final" in sys.argv[1:])
