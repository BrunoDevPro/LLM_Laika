"""Converte exportações do WhatsApp ("Exportar conversa", sem mídia) em exemplos de fine-tuning.

    python tools/whatsapp.py <pasta com as exportações> --saida data/whatsapp --checkpoints checkpoints

Lê os .txt (e .zip com o .txt dentro) da pasta, no formato do Android ("17/11/2026 21:10 - Ana: oi") ou do iPhone
("[17/11/2026, 21:10:05] Ana: oi"), em português ou inglês, ou já anonimizados sem data ("Ana: oi", uma linha em
branco quando o papo muda; ver analisar_sem_data), e grava:
  saida/treino/whatsapp_NN.jsonl   exemplos de treino, uma lista [[prompt, resposta]] por linha (o finetune.py lê
                                   como as conversas de data/qa: python finetune.py --qa saida/treino ...)
  saida/teste/whatsapp_NN.jsonl    o fim de cada conversa (a fração --teste final), para tools/avaliar_whatsapp.py
  saida/relatorio.txt              o que veio de cada arquivo (nomes das conversas e das pessoas, contagens)
Cada mensagem de texto vira um exemplo: o prompt tem o nome do grupo ou do contato, as mensagens anteriores (até
--max-contexto, das últimas --horas horas, cortadas para caber na janela) e "Próxima mensagem: <pessoa>"; a resposta é
o que essa pessoa escreveu (data_utils.whatsapp_prompt). Todas as pessoas viram alvo, para o modelo aprender como a
conversa funciona e o jeito de cada uma; no app, a próxima é sempre a do usuário.

Privacidade:
- telefones, e-mails, CPFs e links viram <telefone>, <email>, <cpf> e <link>; mensagens apagadas e avisos do sistema
  saem; mídias viram <mídia> no contexto e nunca são alvo. Os nomes ficam (o modelo precisa saber quem fala).
- na tela, só números ("conversa 1: 25.312 mensagens..."): no Colab pelo app, o que a célula imprime vai para o registro
  do GitHub Actions, que é público. Os nomes ficam no relatorio.txt, na pasta de saída (no Drive).
- data/whatsapp está no .gitignore: as conversas não vão para o Git.
"""

import argparse
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from data_utils import WHATSAPP_MIDIA, chat_turn, whatsapp_prompt  # noqa: E402

# Começo de uma mensagem: data e hora (Android: "17/11/2026 21:10 - ", "11/17/26, 9:10 PM - "; iPhone:
# "[17/11/2026, 21:10:05] "). O resto é "Nome: texto" ou um aviso do sistema (sem "Nome: ").
INICIO = re.compile(r"^\[?(\d{1,2})[/.](\d{1,2})[/.](\d{2,4}),?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp]\.?\s?[Mm]\.?)?\]?"
                    r"\s*(?:-\s+)?(.*)$")
INVISIVEIS = re.compile("[‎‏‪-‮⁦-⁩﻿]")
MIDIA = re.compile(r"^<?(m[ií]dia oculta|arquivo de m[ií]dia oculto|media omitted|imagem (ocultada|omitida)|"
                   r"[áa]udio (ocultado|omitido)|v[íi]deo (ocultado|omitido)|figurinha (ocultada|omitida)|"
                   r"sticker omitted|gif (ocultado|omitido)|documento (ocultado|omitido)|image omitted|"
                   r"audio omitted|video omitted|document omitted|gif omitted|contact card omitted|"
                   r"cart[ãa]o de contato omitido)>?$|\(arquivo anexado\)$", re.I)
APAGADA = re.compile(r"^(mensagem apagada|esta mensagem foi apagada|voc[êe] apagou esta mensagem|"
                     r"this message was deleted|you deleted this message|null)\.?$", re.I)
EDITADA = re.compile(r"\s*<(mensagem editada|esta mensagem foi editada|this message was edited)>\s*$", re.I)
LINK = re.compile(r"(https?://|www\.)\S+", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
TELEFONE = re.compile(r"(?<![\w@<])\+?\d[\d\s().-]{7,}\d")
MENCAO_NUMERO = re.compile(r"@\d{8,}")


ANOS = re.compile(r"^(19|20)\d\d\s*[-/]\s*(19|20)\d\d$")


def parece_telefone(trecho):
    """8 ou mais algarismos, menos períodos de anos ("2023-2024") e números de brincadeira com 1 ou 2 algarismos
    repetidos ("55555555", "6767676767", "666 666 666")."""
    digitos = [c for c in trecho if c.isdigit()]
    return len(digitos) >= 8 and not ANOS.match(trecho.strip()) and len(set(digitos)) > 2


def limpar(texto):
    """Texto da mensagem já limpo, WHATSAPP_MIDIA, ou None (apagada ou vazia)."""
    texto = INVISIVEIS.sub("", texto).replace(" ", " ").replace("\xa0", " ")
    texto = EDITADA.sub("", texto).strip()
    if MIDIA.search(texto):
        return WHATSAPP_MIDIA
    if APAGADA.match(texto):
        return None
    texto = LINK.sub("<link>", texto)
    texto = EMAIL.sub("<email>", texto)
    texto = CPF.sub("<cpf>", texto)
    texto = MENCAO_NUMERO.sub("@<telefone>", texto)
    texto = TELEFONE.sub(lambda m: "<telefone>" if parece_telefone(m.group(0)) else m.group(0), texto)
    linhas = [" ".join(l.split()) for l in texto.split("\n")]
    return "\n".join(l for l in linhas if l).strip() or None


def ler_arquivos(entrada):
    """(nome do arquivo, texto) de cada .txt da pasta (ou do arquivo dado), inclusive os de dentro de .zip."""
    entrada = Path(entrada)
    caminhos = [entrada] if entrada.is_file() else sorted(entrada.iterdir())
    for p in caminhos:
        if p.suffix.lower() == ".txt":
            yield p.stem, p.read_text(encoding="utf-8", errors="replace")
        elif p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for nome in z.namelist():
                    if nome.lower().endswith(".txt"):
                        texto = io.TextIOWrapper(z.open(nome), encoding="utf-8", errors="replace").read()
                        # O iPhone chama o arquivo de dentro de "_chat.txt": o nome da conversa fica no do .zip.
                        yield (p.stem if Path(nome).stem.lower() == "_chat" else Path(nome).stem), texto


def titulo_da_conversa(nome_arquivo):
    """"Conversa do WhatsApp com Família" -> "Família" (também os nomes em inglês)."""
    nome = INVISIVEIS.sub("", nome_arquivo).strip()
    for padrao in (r"^conversa do whatsapp com\s+", r"^whatsapp chat with\s+", r"^whatsapp chat\s*-\s*",
                   r"^conversa do whatsapp\s*-\s*"):
        nome = re.sub(padrao, "", nome, flags=re.I)
    return re.sub(r"\s*\(\d+\)$", "", nome).strip() or nome_arquivo


REMETENTE = re.compile(r"^([^\W\d_][^:\n]{0,39}): (.*)$")
# Começos de linha com ": " que não são pessoas ("Obs: leva o bolo", dentro de uma mensagem de várias linhas).
NAO_PESSOA = {"obs", "ps", "p.s", "ok", "nota", "atenção", "atencao", "importante", "lembrete", "aviso", "dica", "data",
              "hora", "horário", "horario", "local", "endereço", "endereco", "valor", "preço", "preco", "total", "pix",
              "link", "pergunta", "resposta", "detalhe", "update", "edit", "tema", "assunto", "motivo", "onde",
              "quando", "quem", "resumo", "spoiler", "lista", "cardápio", "cardapio", "ingredientes", "regras"}


def analisar_sem_data(texto):
    """Conversa anonimizada, sem data e hora: "Nome: mensagem" por linha, as linhas seguintes sem "Nome: " continuam a
    mensagem, e uma linha em branco separa os papos. Como o conversor usa o horário para saber quais mensagens são do
    mesmo papo (--horas), cada mensagem ganha um horário inventado: 1 minuto depois da anterior, e 1 dia depois quando
    vem depois de uma linha em branco. Um remetente é um nome com maiúscula que começa pelo menos três linhas ("obs:"
    ou "Obs:" numa mensagem de várias linhas não vira pessoa: NAO_PESSOA). As pessoas encontradas vão para o relatório."""
    linhas = INVISIVEIS.sub("", texto).replace("\r\n", "\n").split("\n")
    contagem = {}
    for linha in linhas:
        m = REMETENTE.match(linha)
        if m:
            contagem[m.group(1).strip()] = contagem.get(m.group(1).strip(), 0) + 1
    pessoas = {n for n, c in contagem.items()
               if c >= 3 and len(n.split()) <= 4 and n[0].isupper() and n.lower() not in NAO_PESSOA}
    quando, brutas, pausa = datetime(2000, 1, 1), [], False
    for linha in linhas:
        m = REMETENTE.match(linha)
        if m and m.group(1).strip() in pessoas:
            quando = quando + (timedelta(days=1) if pausa else timedelta(minutes=1))
            brutas.append([quando, m.group(1).strip(), m.group(2)])
            pausa = False
        elif not linha.strip():
            pausa = True
        elif brutas:
            brutas[-1][2] += "\n" + linha  # mensagem de várias linhas
    mensagens = []
    for quando, nome, corpo in brutas:
        corpo = limpar(corpo)
        if corpo:
            mensagens.append({"quando": quando, "nome": nome, "texto": corpo})
    return mensagens


def analisar(texto):
    """Mensagens [{quando, nome, texto}] na ordem do arquivo, sem os avisos do sistema e as apagadas."""
    brutas = []
    for linha in INVISIVEIS.sub("", texto).replace("\r\n", "\n").split("\n"):
        m = INICIO.match(linha)
        if m:
            brutas.append([m.groups(), m.group(8)])
        elif brutas:
            brutas[-1][1] += "\n" + linha  # mensagem de várias linhas
    if len(brutas) < 0.1 * sum(1 for l in texto.split("\n") if l.strip()):
        return analisar_sem_data(texto)  # quase nenhuma linha com data: a conversa anonimizada, sem data
    # Dia/mês ou mês/dia? Um valor acima de 12 decide; sem pista, o brasileiro (dia primeiro).
    dia_primeiro = not any(int(g[1]) > 12 for g, _ in brutas) or any(int(g[0]) > 12 for g, _ in brutas)
    mensagens = []
    for g, resto in brutas:
        if ": " not in resto:
            continue  # aviso do sistema ("Ana entrou usando o link", "As mensagens são protegidas...")
        nome, corpo = resto.split(": ", 1)
        nome = nome.strip()
        if not nome or len(nome) > 50:
            continue
        dia, mes = (int(g[0]), int(g[1])) if dia_primeiro else (int(g[1]), int(g[0]))
        ano = int(g[2]) + (2000 if int(g[2]) < 100 else 0)
        hora = int(g[3])
        if g[6]:  # 12 h: "9:10 PM"
            hora = hora % 12 + (12 if g[6].lower().startswith("p") else 0)
        try:
            quando = datetime(ano, mes, dia, hora, int(g[4]), int(g[5] or 0))
        except ValueError:
            continue
        corpo = limpar(corpo)
        if corpo:
            mensagens.append({"quando": quando, "nome": nome, "texto": corpo})
    return mensagens


def exemplos(mensagens, chat, grupo, contar, janela, max_contexto=15, horas=12.0, max_palavras=120, so=frozenset(),
             com_nome=False):
    """(índice da mensagem alvo, prompt, resposta) de cada mensagem que pode ser alvo, e quantas ficaram de fora por
    não caber na janela."""
    saida, pulados = [], 0
    for i, alvo in enumerate(mensagens):
        if (alvo["texto"] in (WHATSAPP_MIDIA, "<link>") or len(alvo["texto"].split()) > max_palavras
                or (so and alvo["nome"] not in so)):
            continue
        antes = [m for m in mensagens[max(0, i - max_contexto):i]
                 if (alvo["quando"] - m["quando"]).total_seconds() <= horas * 3600]
        while True:  # tira as mais antigas até o exemplo inteiro caber na janela
            prompt = whatsapp_prompt(chat, grupo, [(m["nome"], m["texto"]) for m in antes],
                                     alvo["nome"] if com_nome else None)
            cabe = contar(chat_turn(prompt, alvo["texto"])) <= janela
            if cabe or not antes:
                break
            antes = antes[1:]
        if cabe:
            saida.append((i, prompt, alvo["texto"]))
        else:
            pulados += 1
    return saida, pulados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("entrada", help="pasta (ou arquivo) com as exportações .txt/.zip")
    ap.add_argument("--saida", default="data/whatsapp")
    ap.add_argument("--checkpoints", default=None,
                    help="pasta com tokenizer.json e pretrain_best.pt: conta os tokens de verdade e usa a janela do "
                         "modelo (sem ela, estima ~3,5 caracteres por token e usa --janela)")
    ap.add_argument("--janela", type=int, default=512, help="janela do modelo, se não houver pretrain_best.pt")
    ap.add_argument("--max-contexto", type=int, default=15, help="mensagens anteriores no prompt (no máximo)")
    ap.add_argument("--horas", type=float, default=12, help="só mensagens anteriores das últimas N horas")
    ap.add_argument("--max-palavras", type=int, default=120, help="mensagens mais longas não viram alvo")
    ap.add_argument("--teste", type=float, default=0.1, help="fração final de cada conversa separada para teste")
    ap.add_argument("--so", default="", help="só estas pessoas viram alvo (nomes separados por vírgula)")
    ap.add_argument("--com-nome", action="store_true",
                    help="o prompt diz quem escreve a próxima (\"Próxima mensagem: Ana\"); sem isso, o modelo prevê a "
                         "próxima mensagem da conversa, de quem for (teclado unificado, o padrão desde 07/12)")
    args = ap.parse_args()

    contar, janela = None, args.janela
    if args.checkpoints:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(str(Path(args.checkpoints) / "tokenizer.json"))
        contar = lambda s: len(tok.encode(s).ids)  # noqa: E731
        pt = Path(args.checkpoints) / "pretrain_best.pt"
        if pt.exists():
            import torch
            janela = torch.load(pt, map_location="cpu", weights_only=False)["config"]["block_size"]
    if contar is None:
        contar = lambda s: int(len(s) / 3.5) + 1  # noqa: E731
    so = frozenset(n.strip() for n in args.so.split(",") if n.strip())

    saida = Path(args.saida)
    for sub in ("treino", "teste"):
        (saida / sub).mkdir(parents=True, exist_ok=True)
        for velho in (saida / sub).glob("whatsapp_*.jsonl"):
            velho.unlink()
    relatorio, total, n_conversa = [], {"treino": 0, "teste": 0, "pulados": 0}, 0
    conversas = []  # para o app (tools/exportar_whatsapp.py): nome da conversa, se é grupo e as pessoas
    print(f"Janela de {janela} tokens{' (contados com o tokenizer)' if args.checkpoints else ' (tokens estimados)'}")
    for nome_arquivo, texto in ler_arquivos(args.entrada):
        mensagens = analisar(texto)
        if len(mensagens) < 10:
            print(f"  um arquivo com {len(mensagens)} mensagens ficou de fora (não parece uma exportação do WhatsApp)")
            relatorio.append(f"{nome_arquivo}: {len(mensagens)} mensagens, fora")
            continue
        n_conversa += 1
        chat = titulo_da_conversa(nome_arquivo)
        pessoas = {}
        for m in mensagens:
            pessoas[m["nome"]] = pessoas.get(m["nome"], 0) + 1
        grupo = len(pessoas) > 2
        exs, pulados = exemplos(mensagens, chat, grupo, contar, janela, args.max_contexto, args.horas,
                                args.max_palavras, so, args.com_nome)
        corte = int(len(mensagens) * (1 - args.teste))  # o fim da conversa fica para o teste
        n = {"treino": 0, "teste": 0}
        for parte in n:
            with open(saida / parte / f"whatsapp_{n_conversa:02d}.jsonl", "w", encoding="utf-8") as f:
                for i, prompt, resposta in exs:
                    if (i < corte) == (parte == "treino"):
                        # No teste, também quem escreveu (a avaliação separa as suas mensagens com --eu).
                        linha = [[prompt, resposta]] + ([{"falante": mensagens[i]["nome"]}] if parte == "teste" else [])
                        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
                        n[parte] += 1
        total["treino"] += n["treino"]
        total["teste"] += n["teste"]
        total["pulados"] += pulados
        conversas.append({"chat": chat, "grupo": grupo,
                          "pessoas": [p for p, _ in sorted(pessoas.items(), key=lambda x: -x[1])]})
        tipo = "grupo" if grupo else "conversa individual"
        print(f"  conversa {n_conversa} ({tipo}): {len(mensagens):,} mensagens de {len(pessoas)} pessoas -> "
              f"{n['treino']:,} exemplos de treino, {n['teste']:,} de teste, {pulados} longos demais")
        relatorio.append(f"conversa {n_conversa} = {chat} ({tipo}, arquivo {nome_arquivo}): {len(mensagens)} mensagens; "
                         f"treino {n['treino']}, teste {n['teste']}, longos demais {pulados}; mensagens por pessoa: "
                         + ", ".join(f"{p} {c}" for p, c in sorted(pessoas.items(), key=lambda x: -x[1])))
    (saida / "relatorio.txt").write_text("\n".join(relatorio) + "\n", encoding="utf-8")
    (saida / "conversas.json").write_text(json.dumps(conversas, ensure_ascii=False, indent=1), encoding="utf-8")
    # O formato do prompt destes exemplos: a célula 8 copia para checkpoints/ depois do treino, e o app usa o mesmo.
    (saida / "formato.json").write_text(json.dumps({"nome_no_prompt": args.com_nome}), encoding="utf-8")
    print(f"Total: {total['treino']:,} exemplos de treino e {total['teste']:,} de teste ({total['pulados']} longos demais "
          f"para a janela). Nomes e detalhes em {saida / 'relatorio.txt'}.")
    if not total["treino"]:
        raise SystemExit(f"Nenhum exemplo: confira se há exportações .txt ou .zip do WhatsApp em {args.entrada}")


if __name__ == "__main__":
    main()
