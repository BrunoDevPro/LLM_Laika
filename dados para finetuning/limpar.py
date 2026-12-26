"""Tira os itens que descumprem as regras, até o validador aprovar. Não gasta o plano.

    python limpar.py <pasta com os .jsonl>
"""
import collections
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import validar_dados as v


def main():
    pasta = Path(sys.argv[1])
    motivos = collections.Counter()
    for volta in range(30):
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("validar_dados.py")), str(pasta)],
                           capture_output=True, text=True, env={**os.environ, "MAX_ERROS": "1000000"})
        erros = re.findall(r"^  - (.+)$", r.stdout, re.M)
        if not erros:
            break
        itens = {f.name: f.read_text(encoding="utf-8").splitlines() for f in sorted(pasta.glob("*.jsonl"))}
        fora = set()
        for e in erros:
            m = re.match(r"([\w]+\.jsonl):(\d+): (.+)", e)
            if m:
                fora.add((m.group(1), int(m.group(2)) - 1))
                motivos[re.sub(r" \(.*|\d+", "", m.group(3))[:60]] += 1
        for e in erros:  # regras de proporção: corta o excesso
            m = re.match(r"(?:(\w+): )?abertura '(.*)' em", e)
            p = re.match(r"pedidos começando com '(.*)':", e)
            t = re.match(r"(\w+): \d+% das respostas com 3 frases ou mais", e)
            if not (m or p or t):
                continue
            achados, total = [], 0
            for nome, linhas in itens.items():
                cat = nome.split("_")[1] if nome.startswith("mensagens") else "conversas" + nome.split("_")[1][0]
                grupo = (m and m.group(1)) or (t and t.group(1))
                if grupo and cat != grupo:
                    continue
                for n, linha in enumerate(linhas):
                    item = json.loads(linha)
                    trocas = item[:1] if p else item
                    total += len(trocas)
                    for q, a in trocas:
                        if (p and " ".join(v.norm(q).split()[:3]) == p.group(1)
                                or m and " ".join(v.norm(a).split()[:3]) == m.group(2)
                                or t and v.n_frases(a) >= 3):
                            achados.append((nome, n))
                            break
            limite = 0.45 if t else 0.009 if p is None and not m.group(1) else 0.018 if p else 0.027
            sobra = achados[int(limite * total):]
            fora.update(sobra)
            motivos["excesso de " + ("3 frases ou mais" if t else "mesmo começo")] += len(sobra)
        if not fora:
            print("problemas que a limpeza não resolve:", erros[:10])
            break
        for nome, linhas in itens.items():
            boas = [l for n, l in enumerate(linhas) if (nome, n) not in fora]
            if len(boas) != len(linhas):
                (pasta / nome).write_text("".join(l + "\n" for l in boas), encoding="utf-8", newline="\n")
    print("tirados por motivo:", dict(motivos.most_common(14)))
    print("\n".join(r.stdout.splitlines()[-40:]))


if __name__ == "__main__":
    main()
