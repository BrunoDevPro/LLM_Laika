"""Utilitários de dados que não dependem de torch (fáceis de testar)."""

import re
import zlib
from pathlib import Path

USER_TOKEN = "<|user|>"
ASSISTANT_TOKEN = "<|assistant|>"
END_TOKEN = "<|end|>"
EOT_TOKEN = "<|endoftext|>"
PAD_TOKEN = "[PAD]"
UNK_TOKEN = "[UNK]"
SPECIAL_TOKENS = [PAD_TOKEN, UNK_TOKEN, USER_TOKEN, ASSISTANT_TOKEN, END_TOKEN, EOT_TOKEN]

_START = re.compile(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", re.S | re.I)
_END = re.compile(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK", re.I)


def clean_gutenberg(text):
    """Remove cabeçalho/rodapé do Project Gutenberg e normaliza quebras de linha."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")

    start = _START.search(text)
    if start:
        text = text[start.end():]
    end = _END.search(text)
    if end:
        text = text[:end.start()]

    # Gutenberg quebra linhas em ~70 colunas: junta linhas soltas dentro do
    # parágrafo e mantém só as linhas em branco como separador.
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_qa_text(text):
    """Lê '<|user|> pergunta <|assistant|> resposta <|end|>' e devolve exemplos prontos."""
    examples = []
    for block in text.split(END_TOKEN):
        block = block.strip()
        if not block or USER_TOKEN not in block or ASSISTANT_TOKEN not in block:
            continue
        user_part, answer = block.split(ASSISTANT_TOKEN, 1)
        # Só o que vem depois do último <|user|>: ignora comentários (# ...) antes dele.
        question = user_part.rsplit(USER_TOKEN, 1)[-1].strip()
        answer = answer.strip()
        if not question or not answer:
            continue
        examples.append(f"{USER_TOKEN} {question} {ASSISTANT_TOKEN} {answer} {END_TOKEN}")
    return examples


def load_qa_examples(qa_dir):
    examples = []
    for path in sorted(Path(qa_dir).glob("*.txt")):
        found = parse_qa_text(path.read_text(encoding="utf-8"))
        print(f"  {path.name}: {len(found)} exemplos")
        examples.extend(found)
    return examples


# ---------- Exemplos sintéticos gerados a partir dos livros ----------

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")
_STRIP = ".,;:!?…—–-\"'«»()[]“”‘’"


def _good_sentence(sentence):
    words = sentence.split()
    if not 5 <= len(words) <= 40:
        return False
    chars = sentence.replace(" ", "")
    if sum(c.isalpha() for c in chars) < 0.75 * len(chars):
        return False  # números, índices, tabelas
    if sentence.isupper() or sentence[-1] not in ".!?…":
        return False
    return True


def book_paragraphs(text):
    """Divide o livro em parágrafos, cada um como lista de frases 'boas'."""
    paragraphs = []
    for block in text.split("\n\n"):
        sentences = [s.strip() for s in _SENTENCE_SPLIT.split(block.strip())]
        sentences = [s for s in sentences if _good_sentence(s)]
        if sentences:
            paragraphs.append(sentences)
    return paragraphs


def _content_words(sentence):
    words = []
    for raw in sentence.split()[1:]:
        word = raw.strip(_STRIP)
        if len(word) >= 5 and word.isalpha() and word.islower():
            words.append(word)
    return words


def chat_turn(question, answer):
    """Uma troca no formato do chat. Uma conversa é uma sequência delas separadas por espaço."""
    return f"{USER_TOKEN} {question} {ASSISTANT_TOKEN} {answer} {END_TOKEN}"


MAX_HISTORY = 5  # trocas anteriores que o chat pode pôr no prompt ("memória de IA"), com janela < 1024
# Com janela >= 1024 (os modelos de 100M+), o histórico entra em TODA mensagem, não só nas de seguimento
# (follows_up): "Qual é o nome do meu cachorro?" não parece seguimento, mas depende de algo dito antes. O histórico
# tem uma reserva de tokens que o Contexto do RAG não pode tomar.
MAX_HISTORY_GRANDE = 8
JANELA_HISTORICO_SEMPRE = 1024
RESERVA_HISTORICO = 500


def history_always(block_size):
    """Com janela grande, o histórico vai em toda mensagem (o modelo aprende a ignorá-lo quando não importa)."""
    return block_size >= JANELA_HISTORICO_SEMPRE


def max_history(block_size):
    return MAX_HISTORY_GRANDE if history_always(block_size) else MAX_HISTORY


def history_reserve(block_size):
    """Tokens da janela guardados para as trocas mais recentes antes de encaixar o Contexto do RAG."""
    return min(RESERVA_HISTORICO, block_size // 4) if history_always(block_size) else 0


SUMMARY_REQUESTS = ["Resuma o texto: {}", "Resuma: {}", "Faça um resumo do texto: {}",
                    "Qual é a ideia principal deste texto? {}", "Resuma em uma frase: {}"]


def extractive_summary(sentences):
    """Escolhe a(s) frase(s) mais representativa(s) do parágrafo (resumo extrativo).

    Cada frase ganha pontos pelas palavras que ela compartilha com o resto do texto;
    a primeira frase ganha um pequeno bônus, porque costuma apresentar o assunto.
    """
    from collections import Counter

    bags = [{w.lower().strip(_STRIP) for w in s.split() if len(w.strip(_STRIP)) >= 4}
            for s in sentences]
    freq = Counter(w for bag in bags for w in bag)
    scores = []
    for i, bag in enumerate(bags):
        shared = sum(freq[w] - 1 for w in bag)  # palavras que aparecem em outras frases
        score = shared / (len(bag) + 3) + (0.3 if i == 0 else 0.0)
        scores.append((score, i))
    keep = 2 if len(sentences) >= 5 else 1
    chosen = sorted(i for _, i in sorted(scores, reverse=True)[:keep])
    return " ".join(sentences[i] for i in chosen)


def summary_examples(texts, n, seed=0, min_words=40, max_words=90):
    """'Resuma o texto: <parágrafo>' -> resumo extrativo, a partir dos livros."""
    import random

    rng = random.Random(seed)
    candidates = []
    for text in texts:
        for para in book_paragraphs(text):
            words = sum(len(s.split()) for s in para)
            if 3 <= len(para) <= 6 and min_words <= words <= max_words:
                candidates.append(para)
    rng.shuffle(candidates)
    return [chat_turn(rng.choice(SUMMARY_REQUESTS).format(" ".join(p)), extractive_summary(p))
            for p in candidates[:n]]


# ---------- Wikipédia ----------

_PAREN = re.compile(r"\s*\([^()]*\)")
_WIKI_STOP = ("Ver também", "Referências", "Ligações externas", "Bibliografia", "Notas",
              "Fontes", "Leitura adicional")


def clean_wiki(text, max_paragraphs=8):
    """Fica só com os parágrafos de prosa do começo do artigo (sem títulos e listas)."""
    paragraphs = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if len(line) < 40 and line.startswith(_WIKI_STOP):
            break
        if len(line) < 60 or line[-1] not in ".!?…":
            continue
        paragraphs.append(re.sub(r"\s+", " ", line))
        if len(paragraphs) >= max_paragraphs:
            break
    return paragraphs


def wiki_definition(title, first_paragraph):
    """Transforma a 1ª frase de um artigo em 'O que é X?' / 'Quem foi X?'."""
    title = _PAREN.sub("", title).strip()
    if not title or title.startswith("Lista") or len(title) > 50:
        return None
    first = _SENTENCE_SPLIT.split(first_paragraph, 1)[0]
    has_dates = bool(re.search(r"\([^()]*\d{3,4}[^()]*\)", first))
    sentence = re.sub(r"\s+", " ", _PAREN.sub("", first)).strip()
    sentence = sentence.replace(" ,", ",")
    if "(" in sentence or ")" in sentence or not sentence.endswith("."):
        return None
    if not 5 <= len(sentence.split()) <= 40:
        return None
    match = re.match(r"^(?:(o|a|os|as)\s+)?" + re.escape(title.lower()) + r",?\s+(é|foi|são|foram)\s",
                     sentence.lower())
    if not match:
        return None
    article, verb = match.groups()
    subject = f"{article} {title}" if article else title
    if verb == "é":
        question = f"Quem é {subject}?" if has_dates else f"O que é {subject}?"
    elif verb == "foi":
        question = f"Quem foi {subject}?" if has_dates else f"O que foi {subject}?"
    else:
        question = f"O que são {subject}?" if verb == "são" else f"O que foram {subject}?"
    return chat_turn(question, sentence)


# ---------- Leitura com contexto, a partir dos trechos da Wikipédia ----------
# Perguntas como as do chat ("Onde X nasceu?", "O que X inventou?") com o trecho do artigo como
# Contexto e a frase que responde como resposta: ensina o modelo a responder com o contexto, sem
# copiar a pergunta nem inventar. Uma parte vem com o trecho de OUTRO artigo e a resposta "não sei".

_YEAR = r"\b(?:1\d{3}|20\d{2})\b"
_MONTHS = r"(?:janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
_EVENT = (r"\b(?:ocorreu|ocorrida|ocorrido|aconteceu|teve lugar|teve início|começou|iniciou-se|terminou|"
          r"foi assinad[oa]|foi proclamad[oa]|foi realizad[oa]|foi travad[oa]|foi declarad[oa])\b")
_READING = [
    (re.compile(r"\bnasceu (?:em|no|na) [A-ZÁÉÍÓÚÂÊÔÃÕ]"), ["Onde {x} nasceu?", "Onde nasceu {x}?"]),
    (re.compile(r"\bnasceu\b.*" + _YEAR), ["Quando {x} nasceu?", "Em que ano {x} nasceu?"]),
    (re.compile(r"\b(?:morreu|faleceu)\b.*" + _YEAR), ["Quando {x} morreu?", "Em que ano {x} morreu?"]),
    # Acontecimentos ("A queda de Constantinopla ocorreu em 29 de maio de 1453"): com dia e mês, e só com o ano.
    (re.compile(_EVENT + r".*\b\d{1,2}º? de " + _MONTHS + r" de " + _YEAR, re.IGNORECASE),
     ["Quando aconteceu {xa}?", "Em que mês foi {xa}?", "{Xa} foi em que mês?", "Em que dia foi {xa}?",
      "Quando foi {xa}?", "{Xa} aconteceu em que data?"]),
    (re.compile(_EVENT + r".*" + _YEAR, re.IGNORECASE),
     ["Quando aconteceu {xa}?", "Em que ano foi {xa}?", "{Xa} aconteceu em que ano?", "Quando foi {xa}?"]),
    (re.compile(r"\b(?:liderad[oa]s?|comandad[oa]s?|chefiad[oa]s?|conduzid[oa]s?) por\b"),
     ["Quem liderou {xa}?", "Quem comandou {xa}?", "Quem estava à frente de {xa}?"]),
    (re.compile(r"\b(?:fica|está situad[oa]|está localizad[oa]|situa-se|localiza-se)\b"),
     ["Onde fica {x}?", "Em que lugar fica {x}?"]),
    (re.compile(r"\b(fundad[oa]|criad[oa]|inaugurad[oa]|construíd[oa])\s+em\b.*" + _YEAR),
     ["Quando {x} foi {v}?"]),
    # 1.12: o que se pergunta sobre uma pessoa ("Quantos idiomas Fernando Pessoa falava?"): a resposta é a frase
    # do trecho que traz o fato, com os nomes (dos idiomas, dos prêmios, dos times...).
    (re.compile(r"\b(?:falava|fala|falou|dominava|domina|escrevia)\b[^.]*\b(?:idiomas|línguas|inglês|francês|alemão|"
                r"espanhol|italiano|latim|grego|russo|japonês)\b"),
     ["Quantos idiomas {x} falava?", "Que línguas {x} falava?", "Quais idiomas {x} falava?"]),
    (re.compile(r"\b(?:estudou|formou-se|graduou-se|licenciou-se|doutorou-se|cursou)\b"),
     ["O que {x} estudou?", "Onde {x} estudou?"]),
    (re.compile(r"\b(?:casou-se|casou|casad[oa]) com\b"), ["Com quem {x} se casou?", "{x} foi casado com quem?"]),
    (re.compile(r"\b(?:teve|tem|tiveram) (?:\w+ )?(?:filhos|filhas|filho|filha)\b"),
     ["Quantos filhos {x} teve?", "{x} teve filhos?"]),
    (re.compile(r"\b(?:recebeu|ganhou|venceu|conquistou) (?:\w+ )?(?:prêmio|prémio|prêmios|medalha|medalhas|oscar|óscar|"
                r"grammy|nobel|troféu|títulos)\b", re.IGNORECASE),
     ["Que prêmios {x} ganhou?", "{x} ganhou algum prêmio?", "Quais prêmios {x} recebeu?"]),
    (re.compile(r"\b(?:jogou|joga|atuou|atua) (?:pelo|pela|pelos|pelas)\b"),
     ["Em que times {x} jogou?", "Por quais clubes {x} jogou?"]),
    (re.compile(r"\b(?:tocava|toca|tocou)\b"), ["Que instrumento {x} tocava?", "{x} tocava o quê?"]),
    (re.compile(r"\b(?:filh[oa]) d[eoa]s? [A-ZÁÉÍÓÚ]"), ["Quem eram os pais de {x}?", "{x} era filho de quem?"]),
    (re.compile(r"\b(inventou|criou|desenvolveu|projetou|construiu|escreveu|compôs|pintou|dirigiu|descobriu|"
                r"fundou|gravou|publicou|venceu|conquistou)\b"), ["O que {x} {v}?"]),
    (re.compile(r"\b[\d.]+ habitantes\b"), ["Quantos habitantes tem {x}?", "Qual é a população de {x}?"]),
    (re.compile(r"\b(conhecid[oa]|famos[oa]) (?:por|pel[oa]s?)\b"), ["Pelo que {x} é {v}?"]),
]
_PRONOUN = re.compile(r"^(?:Ele|Ela)\s+")
_ABOUT = re.compile(r"^(?:Ele|Ela|O município|A cidade|O país|O estado|A ilha|O rio|A espécie)\b")
NOT_IN_CONTEXT = "O trecho que encontrei não fala sobre isso, então não sei responder com certeza."


def _reading_pairs(title, text, pos):
    """(pergunta, resposta) que o próprio trecho responde."""
    x = _PAREN.sub("", title).strip()
    if not x or len(x) > 50 or x.startswith("Lista"):
        return []
    pairs = []
    if pos == 0:
        definition = wiki_definition(title, text)
        if definition:
            pairs.append(split_example(definition))
    name_words = set(content_words(x))
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = re.sub(r"\s+", " ", _PAREN.sub("", sentence)).strip().replace(" ,", ",")
        if not sentence.endswith(".") or not 6 <= len(sentence.split()) <= 45:
            continue
        about = _ABOUT.match(sentence) or name_words & set(content_words(sentence))
        if not about:
            continue
        for pattern, forms in _READING:
            m = pattern.search(sentence)
            if m:
                verb = m.group(1) if m.groups() else ""
                answer = _PRONOUN.sub(x + " ", sentence, count=1)
                # Com o artigo da frase, quando ela começa pelo assunto: "a queda de Constantinopla".
                art = re.match(r"(O|A|Os|As) " + re.escape(x) + r"\b", sentence, re.IGNORECASE)
                xa = (art.group(0)[0].lower() + art.group(0)[1:]) if art else x
                forma = forms[zlib.crc32(sentence.encode()) % len(forms)]  # varia a forma, sempre igual por frase
                pairs.append((forma.format(x=x, v=verb, xa=xa, Xa=xa[0].upper() + xa[1:]), answer))
                break
    return pairs


def compound_question(x, pairs):
    """Duas perguntas em uma ("Quem foi X e o que ele escreveu?") com as duas respostas juntas, ou None.

    pairs: [(pergunta, resposta)] do mesmo assunto. A 2ª pergunta troca o nome por "ele"/"ela" quando é uma pessoa
    (alguma pergunta "Quem foi/é" ou "nasceu") e o nome não está no fim ("onde nasceu ele" fica de fora)."""
    pessoa = any(q.startswith(("Quem foi", "Quem é")) or re.search(
        r"nasceu|morreu|idiomas|línguas|estudou|se casou|filhos|prêmio|jogou|tocava|pais de|escreveu|pintou|compôs", q)
        for q, _ in pairs)
    ela = any(re.search(r"\b(?:é|foi) uma\b", a) for _, a in pairs)
    first = pairs[0]
    for q2, a2 in pairs[1:]:
        if q2 == first[0] or a2 == first[1] or q2.rstrip("?").endswith(x):
            continue
        if pessoa:
            q2 = q2.replace(x, "ela" if ela else "ele")
        q2 = q2[0].lower() + q2[1:] if not q2.startswith(x) else q2
        return f"{first[0].rstrip('?')} e {q2}", f"{first[1]} {a2}"
    return None


def reading_examples(passages, n, chunks=1, seed=0, negative_share=0.1):
    """Até n exemplos 'Contexto: <trecho> / Pergunta: ...' a partir de [(título, trecho, posição)].

    chunks > 1 (modelos com janela de 512+): às vezes junta outro trecho do mesmo artigo, como o chat
    faz. Uma fração (negative_share) usa o trecho de outro artigo e responde que não sabe.
    """
    import random

    rng = random.Random(seed)
    by_title = {}
    for title, text, pos in passages:
        by_title.setdefault(title, []).append(text)
    found = [(title, text, q, a) for title, text, pos in passages for q, a in _reading_pairs(title, text, pos)]
    rng.shuffle(found)
    titles = list(by_title)
    examples = []
    # 1.12: ~10% com duas perguntas em uma ("Quem foi X e o que ele escreveu?"; antes só a 1ª era respondida).
    by_found = {}
    for title, text, question, answer in found:
        by_found.setdefault((title, text), []).append((question, answer))
    compounds = [(t, x, c) for (t, x), ps in by_found.items() if len(ps) >= 2
                 for c in [compound_question(_PAREN.sub("", t).strip(), ps)] if c]
    rng.shuffle(compounds)
    for title, text, (question, answer) in compounds[:n // 10]:
        examples.append(chat_turn(rag_question(question, text), answer))
    for title, text, question, answer in found[:n - len(examples)]:
        if len(titles) > 1 and rng.random() < negative_share:
            other = rng.choice(titles)
            if other != title:
                examples.append(chat_turn(rag_question(question, rng.choice(by_title[other])), NOT_IN_CONTEXT))
                continue
        context = [text]
        siblings = [t for t in by_title[title] if t != text]
        if chunks > 1 and siblings and rng.random() < 0.5:
            context.insert(rng.randint(0, 1), rng.choice(siblings))
        examples.append(chat_turn(rag_question(question, " ".join(context)), answer))
    return examples


# ---------- Conhecimento sem contexto (o fine-tuning como fonte de fatos) ----------
# O modelo pequeno só guarda um fato se o vê muitas vezes, de jeitos diferentes. Para os artigos mais
# importantes da Wikipédia (que o modelo já leu no pré-treino), cada fato vira várias perguntas SEM o
# Contexto, com a frase do artigo como resposta; e "Fale sobre X." responde com o começo do artigo.

KNOWLEDGE_WRAPS = ["{q}", "Você sabe {ql}", "Me diga: {ql}", "Responda: {q}", "Pergunta rápida: {ql}",
                   "Uma dúvida: {ql}"]
KNOWLEDGE_ABOUT = ["Fale sobre {x}.", "Me fale sobre {x}.", "O que você sabe sobre {x}?", "Me conte sobre {x}.",
                   "Fale um pouco sobre {x}.", "Quero saber sobre {x}."]


def _lead(text, max_words=80):
    """O começo do texto, em frases inteiras, até ~max_words palavras (sem parênteses)."""
    out, n = [], 0
    for sentence in _SENTENCE_SPLIT.split(re.sub(r"\s+", " ", _PAREN.sub("", text)).replace(" ,", ",")):
        words = len(sentence.split())
        if out and n + words > max_words:
            break
        out.append(sentence.strip())
        n += words
    return " ".join(out).strip()


# Homônimos: navios, filmes, novelas, clubes... com o nome de um assunto famoso ("Santos Dumont (cruzador)",
# "Bom Dia" é uma telenovela, "A Via Láctea" é um filme). Sem Contexto, ensinavam "Quem foi Santos Dumont?" ->
# "foi um cruzador pesado". Ficam fora do conhecimento (no RAG e na leitura com Contexto continuam).
_HOMONIMO = re.compile(
    r"\b(?:é|foi|são|foram|era) (?:um|uma|uns|umas) (?:[\wÀ-ÿ-]+ ){0,3}?(?:filme|telefilme|documentário|telenovela|"
    r"novela|minissérie|série|seriado|sitcom|programa|reality|desenho|anime|mangá|álbum|single|canção|música|"
    r"jogo|videojogo|navio|cruzador|couraçado|encouraçado|contratorpedeiro|fragata|submarino|corveta|clube|time|"
    r"equipe|agremiação|banda|grupo|dupla|emissora|canal|rádio|revista|jornal|periódico|livro|romance|peça|"
    r"ópera|episódio|personagem|estação|rodovia|partido|empresa|marca|escola de samba|torneio|edição)\b",
    re.IGNORECASE)


def homonym_article(title, text):
    """Artigo com título desambiguado ("X (navio)") ou de obra, veículo ou organização (ver _HOMONIMO)."""
    return "(" in title or bool(_HOMONIMO.search(_lead(text)[:200]))


def knowledge_examples(articles, forms=4):
    """Exemplos sem Contexto para [(título, [trechos do artigo])]: cada fato em `forms` perguntas diferentes.

    Os fatos são os mesmos das perguntas de leitura (_reading_pairs: definição, onde nasceu, quando foi
    fundada, o que inventou...), mais "Fale sobre X." com o começo do artigo.
    """
    examples = []
    for title, texts in articles:
        x = _PAREN.sub("", title).strip()
        if not texts or not x or len(x) > 50 or x.startswith("Lista") or homonym_article(title, texts[0]):
            continue
        facts, seen = [], set()
        for pos, text in enumerate(texts):
            for q, a in _reading_pairs(title, text, pos):
                if a not in seen:
                    seen.add(a)
                    facts.append((q, a))
        for q, a in facts:
            variants = list(dict.fromkeys(w.format(q=q, ql=q[0].lower() + q[1:]) for w in KNOWLEDGE_WRAPS))
            examples += [chat_turn(v, a) for v in variants[:forms]]
        both = compound_question(x, facts) if len(facts) >= 2 else None
        if both:
            examples.append(chat_turn(*both))
        lead = _lead(texts[0])
        if len(lead.split()) >= 12 and lead.endswith("."):
            examples += [chat_turn(f.format(x=x), lead) for f in KNOWLEDGE_ABOUT[:forms]]
    return examples


def synthetic_examples(book_texts, n, seed=0, summary_texts=None, summary_share=0.0):
    """Cria pares pergunta/resposta cujas respostas saem dos próprios livros.

    Isso ensina o modelo a responder usando o que aprendeu no pré-treino, em vez
    de devolver sempre alguma resposta decorada do pergeresp. Uma parte
    (summary_share, desligada por padrão) são pedidos de resumo extrativo com trechos de summary_texts:
    eles ensinavam que resumir é copiar uma frase do texto.
    """
    import random

    rng = random.Random(seed)
    n_summary = int(n * summary_share)
    summaries = summary_examples(summary_texts if summary_texts is not None else book_texts,
                                 n_summary, seed=seed) if n_summary > 0 else []
    n -= len(summaries)

    paragraphs = [p for text in book_texts for p in book_paragraphs(text)]
    multi = [p for p in paragraphs if len(p) >= 2]
    if not paragraphs:
        return summaries

    examples, seen = list(summaries), set(summaries)
    target = len(examples) + n
    attempts = 0
    while len(examples) < target and attempts < n * 10:
        attempts += 1
        kind = rng.random()

        if kind < 0.4 and multi:
            para = rng.choice(multi)
            i = rng.randrange(len(para) - 1)
            answer = para[i + 1]
            if i + 2 < len(para) and rng.random() < 0.4:
                answer += " " + para[i + 2]
            question = rng.choice([
                "Continue o texto: {}", "Continue: {}", "O que vem depois de: {}",
                "Escreva a continuação: {}",
            ]).format(para[i])

        elif kind < 0.75:
            sentence = rng.choice(rng.choice(paragraphs))
            words = _content_words(sentence)
            if not words:
                continue
            word = rng.choice(words)
            answer = sentence
            question = rng.choice([
                "Escreva uma frase com a palavra {}.", "Use a palavra \"{}\" em uma frase.",
                "Crie uma frase com {}.", "Me dê um exemplo de frase com a palavra {}.",
            ]).format(word)

        else:
            sentence = rng.choice(rng.choice(paragraphs))
            words = sentence.split()
            cut = rng.randint(3, max(3, len(words) - 3))
            answer = " ".join(words[cut:])
            question = rng.choice([
                "Complete a frase: {}", "Termine a frase: {}", "Complete: {}",
            ]).format(" ".join(words[:cut]))

        example = chat_turn(question, answer)
        if example not in seen:
            seen.add(example)
            examples.append(example)
    return examples


# ---------- RAG: formato do contexto e escolha das palavras de busca ----------

import unicodedata

_STOPWORDS = set("""
a o os as um uma uns umas de do da dos das em no na nos nas por pelo pela pelos pelas para pra pro com sem sob
sobre ate e ou mas nem que quem qual quais quanto quantos quanta quantas como onde aonde quando porque se nao sim
ja tambem muito muita muitos muitas mais menos tao tanto ser foi era sao eram sera estar esta estao estava ter tem
tinha ha haver fazer faz fez isso isto esse essa este aquele aquela aquilo ele ela eles elas eu tu voce voces vos
me te lhe meu minha meus minhas seu sua seus suas teu tua nosso nossa dele dela algum alguma alguns algumas todo
toda todos todas outro outra cada seja sejam pode podem posso sabe saber diga fale explique defina significa
significado conte fala diz dizer existe existem coisa coisas entao assim aqui ali favor obrigado obrigada ola oi
tipo vez vezes ano anos dia dias hoje ontem amanha agora sempre nunca qualquer cujo cuja onde
fica ficam ficou funciona funcionam acontece aconteceu chama chamado chamada serve servem
""".split())
_PERSONAL = {"voce", "voces", "seu", "sua", "seus", "suas", "teu", "tua", "te", "laika", "eu", "meu", "minha",
             "meus", "minhas", "mim", "comigo", "contigo"}
_INSTRUCTIONS = {"corrija", "complete", "termine", "resuma", "continue", "escreva", "crie", "use", "cite",
                 "conjugue", "passe", "transforme", "separe", "traduza", "classifique", "calcule", "conte",
                 "faca", "leia", "vamos", "apresente"}
# Conversa e pedidos de criação ou de ajuste não vão para a busca ("Estou triste hoje" achava um artigo).
_CRIACAO = re.compile(r"\b(?:um|uma|outro|outra) (?:historia|historinha|conto|fabula|poema|poesia|piada|rima|letra)\b")
_VERBOS_CRIAR = {"conte", "conta", "contar", "escreva", "escreve", "escrever", "invente", "inventa", "inventar",
                 "crie", "cria", "criar", "faca", "faz", "fazer", "componha"}
_AJUSTE = {"deixe", "deixa", "mude", "troque", "coloque", "tire", "aumente", "diminua", "encurte", "reescreva",
           "refaca"}
_PODE_AJUSTAR = {"encurtar", "mudar", "repetir", "continuar", "aumentar", "reescrever", "trocar", "tirar", "melhorar"}
_PRIMEIRA_PESSOA = {"estou", "to", "tou", "sinto", "sou", "tenho", "vou", "quero", "queria", "gosto", "adoro", "amo",
                    "odeio", "acho", "preciso", "fiquei", "fui", "acordei", "estava", "tava"}
_PERGUNTANDO = {"saber", "sobre", "que", "quem", "qual", "quais", "onde", "quando", "como", "quanto", "quantos",
                "quantas"}
MAX_CONTEXT_WORDS = 80
# "Laika" é o nome da IA (pessoal), mas também da cadela do Sputnik 2: com estas palavras, é a cadela.
_LAIKA_CADELA = {"cadela", "cadelinha", "cachorra", "cachorrinha", "cao", "sputnik", "espaco", "espacial",
                 "sovietica", "sovietico", "sovieticos", "uniao", "1957", "orbita", "foguete", "nave",
                 "cosmonauta", "astronauta", "animal", "russa", "russia", "moscou"}
# "Você sabe o que é um vulcão?": o começo educado não torna a pergunta pessoal.
_POLITE = re.compile(r"^\s*(?:(?:voce|vc|tu)\s+(?:sabe|sabes|conhece|conheces|lembra)(?:\s+(?:me\s+)?(?:dizer|explicar|falar))?"
                     r"|(?:(?:voce|vc)\s+)?(?:pode|poderia|consegue)\s+(?:me\s+)?(?:dizer|explicar|falar|contar))\b")


def normalize(text):
    """Minúsculas e sem acentos (para comparar palavras)."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def word_tokens(text):
    return re.findall(r"[a-z0-9]+", normalize(text))


def content_words(text):
    """Palavras que valem para a busca: sem stopwords, com 3+ letras (ou anos/números longos)."""
    seen, words = set(), []
    for word in word_tokens(text):
        if word in _STOPWORDS or word in seen:
            continue
        if (word.isalpha() and len(word) >= 3) or (word.isdigit() and len(word) >= 3):
            seen.add(word)
            words.append(word)
    return words


# "Faça um texto sobre X", "Me conte sobre X", "O que você sabe a respeito de X?": o assunto é X.
_TOPIC = re.compile(r"(?:^|\s)(?:sobre|a respeito d[eoa]s?|acerca d[eoa]s?)\s+(.+)$", re.IGNORECASE)


def request_topic(question):
    """O assunto de um pedido como "Faça um texto sobre planárias." ("planárias"), ou None."""
    m = _TOPIC.search(question.strip())
    if not m:
        return None
    topic = m.group(1).strip(" .!?;:")
    return topic if content_words(topic) else None


_NAME_STRIP = ".,;:!?¿¡\"'()[]«»“”‘’"
_NAME_LINKS = {"de", "da", "do", "dos", "das", "e"}


def question_name(question):
    """O nome próprio mais longo da pergunta ("Santos Dumont" em "O que Santos Dumont inventou?"), ou None.

    Palavras com maiúscula que não são stopwords, ligadas por "de/da/do/dos/das/e". A primeira palavra
    da frase só conta se a seguinte também for nome (senão "Compare..." viraria nome).
    """
    words = question.split()
    flags = []
    for raw in words:
        word = raw.strip(_NAME_STRIP)
        flags.append(bool(word) and word[0].isupper() and normalize(word) not in _STOPWORDS)
    if len(flags) > 1 and not flags[1]:
        flags[0] = False
    elif len(flags) == 1:
        flags[0] = False
    runs, run, links = [], [], []
    for raw, is_name in zip(words, flags):
        word = raw.strip(_NAME_STRIP)
        if is_name:
            run += links + [word]
            links = []
        elif run and word in _NAME_LINKS:
            links.append(word)
        else:
            if run:
                runs.append(run)
            run, links = [], []
        if run and raw.rstrip(_NAME_STRIP) != raw:  # pontuação depois da palavra fecha o nome
            runs.append(run)
            run, links = [], []
    if run:
        runs.append(run)
    if not runs:
        return None
    name = " ".join(max(runs, key=len))
    return name if content_words(name) else None


# Gatilho de resposta longa: "O que é a pedra? Explique melhor." / "Resposta longa: o que é a rocha?".
# O fine-tuning ensina uma resposta bem mais detalhada; a busca do RAG e a memória ignoram o gatilho.
LONG_TRIGGER = "Resposta longa."
_LONG_TRIGGERS = re.compile(r"\b(?:explique melhor|explica melhor|resposta longa|responda com detalhes)\b[.:!,]?",
                            re.IGNORECASE)


def without_trigger(question):
    """A pergunta sem o gatilho de resposta longa (se sobrar nada, como em "Explique melhor.", fica igual)."""
    rest = re.sub(r"\s+", " ", _LONG_TRIGGERS.sub(" ", question)).strip(" ,")
    return rest if content_words(rest) or len(rest) > 3 else question


def wants_long(question):
    return bool(_LONG_TRIGGERS.search(question))


# Palavras que só fazem sentido com a mensagem anterior ("isso", "ele", "o mesmo"...). Ficam de fora
# "este/esta", que no celular muitas vezes é "está" sem acento.
_FOLLOW_WORDS = set("""
isso isto disso disto nisso nisto esse essa esses essas desse dessa desses dessas nesse nessa nesses nessas
aquilo aquele aquela aqueles aquelas daquilo daquele daquela naquilo naquele naquela
ele ela eles elas dele dela deles delas nele nela neles nelas
mesmo mesma anterior disse falou falamos falando mencionou perguntei respondeu
continue continua continuar prossiga repita repete repetir novamente
""".split())
_FOLLOW_STARTS = {"e", "mas", "entao", "tambem"}
_FOLLOW_PHRASES = ["explique melhor", "explica melhor", "fale mais", "conte mais", "diga mais", "mais detalhes",
                   "outro exemplo", "outra vez", "de novo", "nao entendi", "o que voce quis dizer",
                   "resposta longa", "responda com detalhes"]  # o gatilho sozinho ("Resposta longa.") pede mais da anterior
# Perguntas curtas só com palavras "genéricas" dependem da anterior: "Foi em que mês?", "Em que ano?", "Quem era o
# líder?", "Qual foi o motivo?" (sem o assunto, só fazem sentido com a mensagem de antes).
_FOLLOW_GENERIC = set("""
mes meses dia dias ano anos data datas seculo seculos hora horas epoca periodo exatamente lider lideres chefe
responsavel responsaveis motivo motivos causa causas razao culpa culpado autor autores rei rainha presidente
imperador governante comandante resultado consequencia consequencias certeza exato direito governava governavam reinava comandava mandava liderou
""".split())
# Mensagens sociais curtas: não precisam do histórico (e com ele o modelo tende a repetir a resposta anterior).
_SOCIAL = set("""
oi ola ei opa obrigado obrigada valeu tchau ate logo bom boa dia tarde noite tudo bem beleza ok certo legal
show otimo sim nao kkk kkkk haha blz
""".split())


def generic_follow_up(question):
    """Curta e só com palavras genéricas: "Foi em que mês?", "Quem era o líder?", "Qual foi o motivo?".
    Depende da conversa anterior e não vale buscar no RAG (acharia o artigo "Mês"). Definições ("O que é um
    século?") ficam de fora."""
    words = [w.strip(_NAME_STRIP) for w in normalize(question).split()]
    words = [w for w in words if w]
    if not words or len(words) > 6 or " ".join(words[:3]) in ("o que e", "o que sao", "o que significa"):
        return False
    conteudo = content_words(question)
    return bool(conteudo) and all(w in _FOLLOW_GENERIC for w in conteudo)


def follows_up(question):
    """A mensagem depende da conversa anterior? ("E da Itália?", "Por quê?", "Quem foi ele?").

    A memória de IA só põe o histórico no prompt nesses casos: numa pergunta que se basta
    ("O que é um vulcão?"), as trocas anteriores só atrapalhavam o modelo pequeno, que às
    vezes repetia a resposta de antes.
    """
    words = [w.strip(_NAME_STRIP) for w in normalize(question).split()]
    words = [w for w in words if w]
    if not words:
        return False
    if words[0] in _FOLLOW_STARTS and not (len(words) > 1 and words[1] == "ai"):  # "E aí?" é cumprimento
        return True
    if any(w in _FOLLOW_WORDS for w in words):
        return True
    junto = " " + " ".join(words) + " "
    if any(f" {f} " in junto for f in _FOLLOW_PHRASES):
        return True
    conteudo = content_words(question)
    if generic_follow_up(question):
        return True
    # Bem curta e sem assunto próprio: "Por quê?", "Como assim?", "Quando?", "Explique melhor."
    return len(words) <= 2 and not conteudo and not all(w in _SOCIAL for w in words)


def rag_queries(question):
    """O que procurar no RAG, em ordem: o assunto, nos pedidos "... sobre X", ou a pergunta inteira; e, se
    não achar nada com confiança, só o nome próprio ("O que Santos Dumont inventou?", "sobre a cadela Laika")."""
    topic = request_topic(question)
    queries = [topic] if topic else [question]
    name = question_name(topic or question)
    if name and content_words(name) != content_words(queries[0]):
        queries.append(name)
    return queries


def rag_chunks(block_size):
    """Quantos trechos do RAG cabem no prompt: 1 com janela de 256, 2 com 512, 4 com 1024, 6 com 2048."""
    return min(6, max(1, block_size // 256))


def personal_words(text):
    """As palavras pessoais do texto (você, meu, Laika...), sem o começo educado ("Você sabe...") e sem
    "laika" quando o assunto é a cadela ("Quem foi a cadela Laika?")."""
    words = word_tokens(_POLITE.sub(" ", normalize(text)))
    found = _PERSONAL & set(words)
    if "laika" in found and _LAIKA_CADELA & set(words):
        found.discard("laika")
    return found


# Cumprimentos e despedidas não vão para o RAG: "Bom dia!" achava a novela "Bom Dia" e "Tchau!", um filme.
_SOCIAL_RAG = _SOCIAL | set("laika ate mais amanha adeus falou abraco abracos pra para voce tambem muito e ai ola".split())


def social_message(question):
    """Só cumprimento, agradecimento ou despedida ("Bom dia!", "Oi, tudo bem?", "Tchau, Laika!")."""
    words = [w.strip(_NAME_STRIP) for w in normalize(question).split()]
    words = [w for w in words if w]
    return bool(words) and len(words) <= 6 and all(w in _SOCIAL_RAG for w in words)


_SUMMARY = re.compile(r"\bresum|\bideia principal|\bpontos principais")


def wants_summary(question):
    """Pedido de resumo de um texto que veio na própria mensagem: a geração evita copiar o texto (chat.generate)."""
    return len(question.split()) > 30 and bool(_SUMMARY.search(normalize(question)))


# Contas simples respondidas sem o modelo ("Quanto é 7 + 5?"): o modelo de 100M errava todas.
_CONTA = re.compile(r"^(?:quanto (?:e|da|sao)|calcule|qual (?:e|eh) o resultado de|resolva)?\s*"
                    r"(-?\d+(?:[.,]\d+)?)\s*(\+|-|x|\*|×|÷|/|:|mais|menos|vezes|dividido por)\s*"
                    r"(-?\d+(?:[.,]\d+)?)\s*[?.!=]*$")
_OPERADOR = {"+": "+", "mais": "+", "-": "-", "menos": "-", "x": "×", "*": "×", "×": "×", "vezes": "×",
             "÷": "÷", "/": "÷", ":": "÷", "dividido por": "÷"}


def _numero(d):
    """Decimal -> texto com vírgula, sem zeros sobrando (3.50 -> "3,5")."""
    from decimal import Decimal
    t = format(d.normalize() if d != d.to_integral_value() else d.to_integral_value(), "f")
    return ("0" if t in ("-0", "") else t).replace(".", ",")


def direct_math(question):
    """Resposta pronta de uma conta com dois números ("7 + 5 = 12."), ou None. Igual ao Texto.contaDireta."""
    from decimal import Decimal, ROUND_HALF_UP
    m = _CONTA.match(" ".join(normalize(question).split()))
    if not m:
        return None
    a, b = (Decimal(x.replace(",", ".")) for x in (m.group(1), m.group(3)))
    op = _OPERADOR[m.group(2)]
    if op == "÷" and b == 0:
        return "Não dá para dividir por zero."
    r = {"+": a + b, "-": a - b, "×": a * b}.get(op)
    if r is None:
        r = (a / b).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if abs(r) >= Decimal(10) ** 15:
        return None
    return f"{_numero(a)} {op} {_numero(b)} = {_numero(r)}."


# Definições e perguntas de fato ("O que é saudade?", "Onde fica...") continuam indo para o RAG.
_PERGUNTA_DE_FATO = re.compile(r"^(?:o que (?:e|sao|significa)|quem (?:e|foi|sao|foram)|qual (?:e|foi)|onde|quando|"
                               r"quant[oa]s?)\b")


def about_previous(question, previous_answer):
    """Pergunta sobre o que a própria Laika acabou de dizer ("Estou com saudade." -> "Está com saudades de
    quem?"): o assunto não está na Wikipédia. Só perguntas curtas, sem nome próprio, que não peçam uma definição
    e cujas palavras já estavam todas na resposta anterior. Igual ao Texto.sobreAResposta."""
    from rag import _stem  # o rag importa este módulo
    if not previous_answer or len(question.split()) > 8 or question_name(question):
        return False
    if _PERGUNTA_DE_FATO.match(" ".join(word_tokens(question))):
        return False
    words = content_words(question)
    said = {_stem(w) for w in content_words(previous_answer)}
    return 0 < len(words) <= 2 and all(_stem(w) in said for w in words)


def wants_rag(question, previous_answer=None):
    """Decide se vale procurar contexto nos textos para esta pergunta.

    Não usa RAG para conversa e perguntas sobre a Laika ou o usuário (pronomes pessoais),
    para pedidos de tarefa ("Corrija...", "Resuma...", "Calcule..."), para mensagens que já
    trazem um texto longo e para contas sem palavras. Pedidos de texto sobre um assunto
    ("Faça um texto sobre X", "Me conte sobre X") usam o RAG com o assunto, se ele não for
    pessoal ("Fale sobre você").
    """
    if "Contexto:" in question or len(question.split()) > 40 or social_message(question):
        return False
    words = [w for w in (normalize(p).strip(",.!?:;\"'()") for p in question.split()) if w]
    if _CRIACAO.search(" ".join(words)) and _VERBOS_CRIAR.intersection(words):
        return False  # "Conte uma história sobre um dragão" (mas "Me conte a história do Brasil" busca)
    topic = request_topic(question)
    if topic is not None:
        return not personal_words(topic)
    if about_previous(question, previous_answer):
        return False
    if not _PERGUNTANDO.intersection(words):
        start = [w for w in words if w not in ("agora", "mas", "e", "entao")]
        if start and (start[0] in _AJUSTE or (start[0] in ("pode", "poderia") and _PODE_AJUSTAR.intersection(start[1:3]))):
            return False  # "Agora deixe o final mais feliz", "Pode encurtar?"
        if _PRIMEIRA_PESSOA.intersection(words[:3]):
            return False  # "Estou triste hoje", "Tenho um cachorro"
    first_words = [w.lower().strip(",.!?:;") for w in question.strip().split()[:2]]
    if first_words and first_words[0] == "me":  # "Me conte...", "Me dê..."
        first_words = first_words[1:]
    if first_words and (first_words[0] == "dê" or normalize(first_words[0]) in _INSTRUCTIONS):
        return False
    if personal_words(question) or generic_follow_up(question):
        return False
    return bool(content_words(question))


# ---------- WhatsApp (sugestões de mensagem; tools/whatsapp.py) ----------
# O modelo vê o nome do grupo ou do contato, as últimas mensagens (quem escreveu e o quê) e de quem é a próxima
# mensagem, e escreve a mensagem dessa pessoa. No treino, todas as pessoas da conversa viram alvo (o modelo aprende o
# jeito de cada uma); no app, a próxima é sempre a do usuário, e o que ele já digitou vai depois do <|assistant|>.
# Um app que monte o prompt precisa usar exatamente este texto.
WHATSAPP_MIDIA = "<mídia>"
WHATSAPP_PROXIMA = "Próxima mensagem: "


def whatsapp_prompt(chat, grupo, mensagens, falante=None):
    """Texto da mensagem do usuário no modo WhatsApp. mensagens: [(nome, texto), ...], da mais antiga para a mais
    nova. Ex.:
        WhatsApp, grupo "Família"
        [Ana] bom dia gente
        [Bruno] bom dia!
        Próxima mensagem:
    Desde 07/12 o padrão é sem o nome de quem escreve a próxima (teclado unificado: o modelo prevê a próxima mensagem
    da conversa, de quem for). Com falante, "Próxima mensagem: Ana" (o formato dos primeiros treinos).
    """
    cabecalho = f'WhatsApp, grupo "{chat}"' if grupo else f"WhatsApp, conversa com {chat}"
    ultima = WHATSAPP_PROXIMA + falante if falante else WHATSAPP_PROXIMA.strip()
    linhas = [cabecalho] + [f"[{nome}] {texto}" for nome, texto in mensagens] + [ultima]
    return "\n".join(linhas)


def rag_question(question, context):
    """Formato usado no fine-tuning e no chat quando há contexto."""
    return f"Contexto: {context}\nPergunta: {question}"


def fit_context(count_tokens, question, context, budget, max_words=MAX_CONTEXT_WORDS, min_words=12):
    """Corta o contexto (em palavras) até a pergunta com contexto caber em `budget` tokens.

    count_tokens(texto_da_pergunta) -> nº de tokens. Devolve o texto da pergunta com contexto,
    ou None se nem um contexto curto couber.
    """
    words = context.split()
    n = min(len(words), max_words)
    while n >= min_words:
        snippet = " ".join(words[:n]) + ("..." if n < len(words) else "")
        text = rag_question(question, snippet)
        if count_tokens(text) <= budget:
            return text
        n -= 10
    return None


def split_example(example):
    """'<|user|> P <|assistant|> R <|end|>' -> (P, R). Numa conversa, devolve a última troca."""
    _, question, answer = split_conversation(example)
    return question, answer


def split_conversation(example):
    """Conversa -> (trocas anteriores como texto, ou "", última pergunta, última resposta)."""
    cut = example.rfind(USER_TOKEN)
    history, last = example[:cut].strip(), example[cut:]
    user_part, answer = last.split(ASSISTANT_TOKEN, 1)
    question = user_part.replace(USER_TOKEN, "").strip()
    return history, question, answer.replace(END_TOKEN, "").strip()
