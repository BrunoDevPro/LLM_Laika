"""Zip do modelo do WhatsApp para a aba WhatsApp do app (célula 8 do colab.ipynb).

    python tools/exportar_whatsapp.py --checkpoints checkpoints --conversas data/whatsapp/conversas.json \
        --eu Rafael --nome "Laika WhatsApp" --saida /content/laika_pacote.zip

O zip tem, nesta ordem:
    laika_whatsapp.json  primeiro: é por ele que o app reconhece o zip (Pacote.tipo) e o instala na aba WhatsApp, não
                         nas versões do chat; o publicar.yml se recusa a publicar um zip com ele
    modelo.bin           o finetuned.pt no formato do app (LAIKA001/002, float16, igual ao exportar_modelo.py)
    tokenizer.txt        o tokenizer no formato do app

O laika_whatsapp.json leva os nomes das conversas e das pessoas (os da exportação, já anonimizada), o seu nome e a
janela, para a aba sugerir as pessoas ao escrever.
"""
import argparse
import json
import sys
import tempfile
import time
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "android"))
sys.path.insert(0, str(RAIZ))

MARCA = "laika_whatsapp.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checkpoints", default="checkpoints")
    ap.add_argument("--conversas", default="data/whatsapp/conversas.json")
    ap.add_argument("--eu", default="", help="o seu nome nas conversas (a aba começa escrevendo como você)")
    ap.add_argument("--nome", default="Laika WhatsApp")
    ap.add_argument("--saida", default="laika_pacote.zip")
    args = ap.parse_args()

    import torch
    from exportar_modelo import export_tokenizer, export_weights

    ck = Path(args.checkpoints)
    ft = ck / "finetuned.pt"
    if not ft.exists():
        raise SystemExit(f"Falta {ft}: treine antes (TREINAR = True na célula 8).")
    dados = torch.load(ft, map_location="cpu", weights_only=False)
    conversas = json.loads(Path(args.conversas).read_text(encoding="utf-8")) if Path(args.conversas).exists() else []
    # Como o prompt terminava no treino deste modelo (a célula 8 guarda depois de treinar): "Próxima mensagem:"
    # sozinho (teclado unificado, desde 07/12) ou com o nome de quem escreve (os modelos de antes, sem o arquivo).
    formato = ck / "whatsapp_formato.json"
    nome_no_prompt = json.loads(formato.read_text())["nome_no_prompt"] if formato.exists() else True
    info = {"formato": 1, "nome": args.nome, "data": time.strftime("%d/%m/%Y"), "eu": args.eu.strip(),
            "nome_no_prompt": nome_no_prompt, "conversas": conversas, "contexto": dados["config"]["block_size"],
            "val_loss": dados.get("val_loss")}
    with tempfile.TemporaryDirectory() as tmp:
        modelo, tokenizer = Path(tmp) / "modelo.bin", Path(tmp) / "tokenizer.txt"
        export_weights(ft, modelo)
        export_tokenizer(ck / "tokenizer.json", tokenizer)
        with zipfile.ZipFile(args.saida, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr(MARCA, json.dumps(info, ensure_ascii=False, indent=1))  # primeiro: o app olha a 1ª entrada
            z.write(modelo, "modelo.bin")
            z.write(tokenizer, "tokenizer.txt")
    pessoas = sum(len(c.get("pessoas", [])) for c in conversas)
    print(f"Pronto: {Path(args.saida).stat().st_size / 2**20:.0f} MB em {args.saida} ({len(conversas)} conversa(s), "
          f"{pessoas} pessoa(s)).")


if __name__ == "__main__":
    main()
