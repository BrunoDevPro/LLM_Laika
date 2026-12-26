"""Junta um lote novo aos dados da pasta: limpa os itens fora das regras e regrava com até 2.000 linhas por arquivo.

    python juntar.py <pasta do lote novo>
"""
import collections
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent


def ordem(f):
    nome, n = f.stem.rsplit("_", 1)
    return nome, int(n)


def main():
    novo = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for f in list(PASTA.glob("*.jsonl")) + list(novo.glob("*.jsonl")):
            if (t / f.name).exists():
                sys.exit(f"nome repetido: {f.name}")
            shutil.copy(f, t / f.name)
        antes = sum(len(f.read_text(encoding="utf-8").splitlines()) for f in t.glob("*.jsonl"))
        r = subprocess.run([sys.executable, str(PASTA / "limpar.py"), str(t)], capture_output=True, text=True)
        if "APROVADO" not in r.stdout:
            sys.exit("a limpeza não aprovou o lote:\n" + (r.stdout + r.stderr)[-1500:])
        grupos = collections.defaultdict(list)
        for f in sorted(t.glob("*.jsonl"), key=ordem):
            grupos[ordem(f)[0]] += f.read_text(encoding="utf-8").splitlines()
        for f in PASTA.glob("*.jsonl"):
            f.unlink()
        for p, linhas in grupos.items():
            for i in range(0, len(linhas), 2000):
                (PASTA / f"{p}_{i // 2000 + 1:02d}.jsonl").write_text(
                    "".join(x + "\n" for x in linhas[i:i + 2000]), encoding="utf-8", newline="\n")
        total = sum(len(x) for x in grupos.values())
        print(f"antes {antes}, depois {total} (tirados {antes - total})")
        print(next((l for l in r.stdout.splitlines() if l.startswith("Respostas:")), ""))


if __name__ == "__main__":
    main()
