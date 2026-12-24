"""Gera um arquivo de dados com uma única chamada enxuta ao Claude Code.

    python gerar.py mensagens_escrita_03.jsonl 200 "60% reescritas e 40% mensagens; temas: escola, trabalho"

Sem ferramentas, sem CLAUDE.md, sem MCP e sem skills: o modelo só recebe as instruções e devolve as linhas.
A conferência é o validar_dados.py, rodado depois (não gasta o plano). Os tokens de cada chamada vão para uso.tsv.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PASTA = Path(__file__).resolve().parent
SISTEMA = "Você escreve dados de treino em português do Brasil. Responda só com as linhas JSON pedidas."


def itens(texto, trocas):
    """Linhas do texto que são itens válidos (uma lista de `trocas` pares de textos)."""
    bons = []
    for linha in texto.splitlines():
        try:
            item = json.loads(linha.strip().rstrip(","))
        except ValueError:
            continue
        if (isinstance(item, list) and len(item) == trocas
                and all(isinstance(t, list) and len(t) == 2 and all(isinstance(x, str) for x in t) for t in item)):
            bons.append(json.dumps(item, ensure_ascii=False))
    return bons


def main():
    p = argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("quantos", type=int)
    p.add_argument("pedido", help="o que este lote deve cobrir")
    p.add_argument("--modelo", default="haiku")
    p.add_argument("--saida", default=str(PASTA))
    p.add_argument("--mostrar", action="store_true", help="só mostra o pedido, sem chamar o modelo")
    a = p.parse_args()
    m = re.fullmatch(r"(?:mensagens_[a-z]+|conversas_([2-5])trocas)_\d{2}\.jsonl", a.arquivo)
    if not m:
        sys.exit("nome de arquivo fora do padrão")
    trocas = int(m.group(1) or 1)
    destino = Path(a.saida) / a.arquivo
    if destino.exists():
        sys.exit(f"{destino} já existe")
    prompt = (f"{(PASTA / 'instrucoes.md').read_text(encoding='utf-8')}\n"
              f"Perguntas reservadas:\n{(PASTA / 'perguntas_proibidas.txt').read_text(encoding='utf-8')}\n"
              f"Escreva {a.quantos} itens de {trocas} troca(s) para o arquivo {a.arquivo}. {a.pedido}\n"
              "Um item JSON por linha, sem numeração, sem comentários e sem cercas de código.")
    if a.mostrar:
        print(prompt)
        return
    cmd = ["claude", "-p", "--model", a.modelo, "--system-prompt", SISTEMA, "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json"]
    with tempfile.TemporaryDirectory() as vazia:  # fora do repositório: nenhum CLAUDE.md é lido
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=vazia,
                           env={**os.environ, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "32000"})
    try:
        saida = json.loads(r.stdout)
    except ValueError:
        sys.exit(f"o claude falhou: {(r.stderr or r.stdout)[-800:]}")
    if r.returncode or saida.get("is_error"):
        sys.exit(f"o claude falhou: {str(saida.get('result'))[-800:]}")
    bons = itens(saida.get("result", ""), trocas)
    if not bons:
        sys.exit("nenhum item válido na resposta")
    destino.write_text("\n".join(bons) + "\n", encoding="utf-8", newline="\n")
    u = saida.get("usage", {})
    linha = [a.arquivo, a.modelo, len(bons)] + [u.get(k, 0) for k in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
    linha += [saida.get("total_cost_usd", 0), round(saida.get("duration_ms", 0) / 1000), saida.get("num_turns", 0)]
    with open(Path(a.saida) / "uso.tsv", "a", encoding="utf-8") as f:
        f.write("\t".join(map(str, linha)) + "\n")
    print(f"{len(bons)} de {a.quantos} itens em {destino}; tokens: {linha[3:]}")


if __name__ == "__main__":
    main()
