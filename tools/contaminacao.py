"""Procura os textos dos benchmarks (tools/benchmark.py) dentro dos dados de treino.

  python tools/contaminacao.py --pastas data/wiki data/modern data/carolina data/gigaverbo data/books

De cada teste saem um ou dois trechos de ~60 caracteres (o fim e o meio do texto ou da pergunta), procurados em
todos os .txt das pastas, sem diferenciar maiúsculas nem espaços. Achar um trecho quer dizer que aquele exemplo
pode ter entrado no pré-treino; a contagem sai por conjunto. Precisa de pyahocorasick (pip install pyahocorasick).
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark import CONJUNTOS, ULTIMA_PALAVRA, carregar_conjunto, carregar_linhas, perguntas  # noqa: E402

TAMANHO = 60


def normalizar(texto):
    return re.sub(r"\s+", " ", texto.lower())


def trechos(texto):
    """O fim e o meio do texto (textos curtos vão inteiros; muito curtos ficam de fora, dariam falso positivo)."""
    t = normalizar(texto).strip()
    if len(t) < 30:
        return []
    if len(t) <= TAMANHO:
        return [t]
    meio = len(t) // 2
    return list(dict.fromkeys([t[-TAMANHO:], t[max(0, meio - TAMANHO // 2):meio + TAMANHO // 2]]))


def alvos(conjuntos):
    """{trecho: {(conjunto, número do exemplo)}} e {conjunto: total}."""
    mapa, totais = {}, {}
    for c in conjuntos:
        if c in ULTIMA_PALAVRA:
            textos = [t for t, _ in carregar_conjunto(c)]
        else:
            textos = [d["query"].removeprefix("Question: ").removesuffix("\nAnswer:")
                      for d in perguntas(c, carregar_linhas(c))]
        totais[c] = len(textos)
        for i, texto in enumerate(textos):
            for t in trechos(texto):
                mapa.setdefault(t, set()).add((c, i))
    return mapa, totais


def pedacos(arquivo, tamanho=1 << 22):
    """O arquivo em pedaços normalizados, com sobra para não perder um trecho na emenda."""
    sobra = ""
    with open(arquivo, encoding="utf-8", errors="replace") as f:
        while bloco := f.read(tamanho):
            texto = normalizar(sobra + bloco)
            yield texto
            sobra = texto[-2 * TAMANHO:]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pastas", nargs="+", required=True)
    ap.add_argument("--conjuntos", nargs="+", default=list(CONJUNTOS), choices=list(CONJUNTOS))
    ap.add_argument("--saida")
    args = ap.parse_args()
    import ahocorasick

    mapa, totais = alvos(args.conjuntos)
    automato = ahocorasick.Automaton()
    for t in mapa:
        automato.add_word(t, t)
    automato.make_automaton()

    arquivos = [f for p in args.pastas for f in sorted(Path(p).glob("*.txt"))]
    tamanho = sum(f.stat().st_size for f in arquivos)
    print(f"Procurando {len(mapa)} trechos em {len(arquivos)} arquivos ({tamanho / 1e9:.1f} GB)...", flush=True)
    achados, lido = {}, 0
    inicio = aviso = time.time()
    for arquivo in arquivos:
        for texto in pedacos(arquivo):
            for _, trecho in automato.iter(texto):
                for exemplo in mapa[trecho]:
                    achados.setdefault(exemplo, (trecho, str(arquivo)))
        lido += arquivo.stat().st_size
        if time.time() - aviso > 120:
            aviso = time.time()
            falta = (aviso - inicio) * (tamanho - lido) / max(1, lido)
            print(f"  {lido / 1e9:.1f} de {tamanho / 1e9:.1f} GB | faltam ~{falta / 60:.0f} min", flush=True)

    print("\nExemplos dos testes encontrados nos dados de treino:")
    resumo = {}
    for c, total in totais.items():
        n = sum(1 for conjunto, _ in achados if conjunto == c)
        resumo[c] = {"achados": n, "total": total}
        print(f"  {c:<10} {n} de {total} ({100 * n / max(1, total):.2f}%)")
    for (c, _), (trecho, arquivo) in list(achados.items())[:8]:
        print(f"    ex. {c}: \"{trecho}\" em {Path(arquivo).name}")
    if args.saida:
        Path(args.saida).parent.mkdir(parents=True, exist_ok=True)
        Path(args.saida).write_text(json.dumps({"pastas": args.pastas, "gigabytes": round(tamanho / 1e9, 2),
                                                "resumo": resumo}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
