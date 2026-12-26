"""Gera muitos arquivos com o gerar.py, 5 de cada vez, até o custo somado chegar ao teto.

    python lote.py <pasta de saída> <teto em US$> [categorias a deixar de fora, ex.: curiosidades]

As categorias entram na proporção do que falta; cada chamada recebe temas e um jeito de pedir próprios.
"""
import collections
import concurrent.futures as cf
import math
import random
import re
import subprocess
import sys
from pathlib import Path

import validar_dados as v

PASTA = Path(__file__).resolve().parent
TEMAS = """trabalho em escritório, comércio de bairro, escola, faculdade, cozinha, feira, supermercado, padaria,
jardim e horta, plantas em apartamento, cachorros, gatos, pássaros e peixes, ônibus e metrô, bicicleta, carro e
oficina, viagem de carro, viagem de avião, praia, campo e sítio, montanha, chuva e frio, calor, festas de aniversário,
casamento, fim de ano, festa junina, mudança de casa, reforma, limpeza, roupas e costura, consertos em casa,
vizinhos, condomínio, família com crianças, avós, irmãos, amizades, namoro, emprego novo, entrevista, aposentadoria,
estudos e provas, leitura, cinema, música, futebol, caminhada e corrida, natação, dança, artesanato, fotografia,
jogos de tabuleiro, biblioteca, parque, museu, feira de ciências, voluntariado, banco e contas, internet e celular,
saúde leve e sono, dentista, salão de beleza, restaurante, entregas, correio, clima de cidade pequena, centro da
cidade, rio e pesca, céu e estrelas, profissões manuais, hospital, fazenda, mercado de usados""".replace("\n", " ")
TEMAS = [t.strip() for t in TEMAS.split(",")]
JEITOS = ["muitos pedidos indiretos (\"Eu queria...\", \"Será que...\")", "muitos pedidos com contexto pessoal",
          "muitos pedidos curtos e diretos", "pedidos com restrições (tom, tamanho, público)",
          "mensagens que começam contando uma situação", "perguntas que começam pelo assunto, não pelo verbo"]
FICHA = """Ficha da Laika (siga sempre): modelo de linguagem pequeno, treinado do zero em português com livros,
Wikipédia e exemplos escritos; programa sem corpo. Criada pelo seu desenvolvedor, sem nome. Nome: homenagem à
cadela Laika (3 de novembro de 1957, Sputnik 2, primeiro animal a dar a volta na Terra). Roda no celular ou
computador, sem internet. Fala no feminino. Sem idade, não mora, não come, não dorme, não sente como pessoas.
Cor azul; animal cachorro; assunto espaço; planeta Terra; não ouve música, mas conversa sobre músicas; sem time;
gato se chamaria Sputnik e cachorro Cometa; viajaria à Lua; superpoder: falar todas as línguas; primavera; pão de
queijo; histórias de viagens ao espaço; gosta de conversar, responder e escrever textos curtos. Pode errar. Não é
nenhuma outra IA."""
CATEGORIA = {
    "escrita": "Textos prontos: {sub}.",
    "diaadia": "A pessoa conta algo da vida e a Laika conversa sobre aquilo.",
    "pedidos": "Ajuda prática: receitas, rotina, presentes, viagem, estudo, casa, dinheiro, plantas, animais.",
    "curiosidades": "Curiosidades ('por que...') com explicação curta e certa.",
    "mundo": "Perguntas simples sobre animais, corpo, natureza, casa, cidade, profissões e objetos.",
    "imaginacao": "Hipóteses e fantasia sobre o mundo ou sobre quem pergunta, nunca sobre a Laika.",
    "sentimentos": "Tristeza, ansiedade, saudade, alegria, conquistas. Acolher sem diagnóstico; em risco, CVV 188.",
    "simnao": "Sim ou não, metade de cada, só fatos certos e conhecidos.",
    "laika": "Perguntas sobre a própria Laika, variadas.\n" + FICHA,
    "brincadeiras": "Charadas com resposta, piadas leves, adivinhas, jogos de palavras, 'me conte algo engraçado'.",
    "ia": "Sobre a conversa e IA em geral: como aprendeu, se erra, o que é modelo de linguagem, por que demora.",
    "naosei": "Coisas impossíveis de saber (futuro, dados pessoais, notícias, clima de agora): diz que não sabe, "
              "por quê e onde procurar.",
}
SUBTIPOS = ["reescritas (o pedido traz o texto) e mensagens", "reescritas (o pedido traz o texto)",
            "histórias curtas e descrições", "frases, bilhetes e avisos", "cartas, e-mails e títulos ou legendas",
            "mensagens para várias ocasiões"]
CONVERSA = ("Famílias: 37% escrita com ajustes, 23% seguimento de pergunta, 19% pedidos práticos com ajustes, "
            "7% dia a dia e memória, 7% imaginação continuada (nunca sobre a Laika), 6% mudança de assunto e volta, "
            "1% apoio.")


def plano(fora=()):
    """Lista de (prefixo do arquivo, texto da categoria), na proporção do que falta."""
    feito = collections.Counter()
    for f in PASTA.glob("*.jsonl"):
        feito[re.sub(r"_\d\d\.jsonl", "", f.name)] += len(f.read_text(encoding="utf-8").splitlines())
    metas = {f"mensagens_{c}": n for c, n in v.CATEGORIAS.items()}
    metas.update({f"conversas_{n}trocas": m for n, m in v.CONVERSAS.items()})
    falta = {k: max(0, m - feito[k]) for k, m in metas.items() if k.split("_")[-1] not in fora}
    chamadas = []
    for k, n in falta.items():
        texto = CONVERSA if k.startswith("conversas") else CATEGORIA[k.split("_")[1]]
        rende = 64 if ("4trocas" in k or "5trocas" in k) else 92  # itens aproveitados por chamada
        for i in range(min(max(1, round(n / sum(falta.values()) * 140)), math.ceil(n / rende))):  # sem passar da meta
            chamadas.append((k, texto.replace("{sub}", SUBTIPOS[i % len(SUBTIPOS)]), (i + 0.5) / max(1, n)))
    # intercaladas, para que o corte pelo teto mantenha a proporção
    ordem = collections.defaultdict(list)
    for c in chamadas:
        ordem[c[0]].append(c)
    fila = sorted((( (i + 0.5) / len(l), k, t) for k, l in ordem.items() for i, (_, t, _) in enumerate(l)))
    return [(k, t) for _, k, t in fila]


def main():
    saida, teto = Path(sys.argv[1]), float(sys.argv[2])
    saida.mkdir(parents=True, exist_ok=True)
    sorte = random.Random(1)
    numero = {p: max(int(f.stem[-2:]) for f in PASTA.glob(p + "_*.jsonl"))
              for p in {f.name.rsplit("_", 1)[0] for f in PASTA.glob("*.jsonl")}}

    def custo():
        tsv = saida / "uso.tsv"
        return sum(float(l.split("\t")[7]) for l in tsv.read_text().splitlines()) if tsv.exists() else 0.0

    def uma(prefixo, texto):
        numero[prefixo] = numero.get(prefixo, 0) + 1
        nome = f"{prefixo}_{numero[prefixo]:02d}.jsonl"
        pedido = f"{texto} Temas deste lote: {', '.join(sorte.sample(TEMAS, 6))}. Inclua {sorte.choice(JEITOS)}."
        quantos = 70 if "4trocas" in prefixo or "5trocas" in prefixo else 100
        return nome, [sys.executable, str(PASTA / "gerar.py"), nome, str(quantos), pedido,
                      "--modelo", "sonnet", "--saida", str(saida)]

    fila, falhas = plano(sys.argv[3:]), 0
    with cf.ThreadPoolExecutor(5) as pool:
        ativas = {}
        while fila or ativas:
            while fila and len(ativas) < 5 and custo() + 0.2 * (len(ativas) + 1) <= teto and falhas < 6:
                nome, cmd = uma(*fila.pop(0))
                ativas[pool.submit(subprocess.run, cmd, capture_output=True, text=True, timeout=900)] = nome
            if not ativas:
                break
            prontas, _ = cf.wait(ativas, return_when=cf.FIRST_COMPLETED)
            for p in prontas:
                nome = ativas.pop(p)
                erro = p.exception() or p.result().returncode
                falhas = falhas + 1 if erro else 0
                msg = str(p.exception()) if p.exception() else (p.result().stdout + p.result().stderr)
                print(f"{nome} | custo somado {custo():.2f} | {msg.strip()[-110:]}", flush=True)
    print(f"fim: custo {custo():.2f}, falhas seguidas {falhas}, chamadas que sobraram no plano {len(fila)}")


if __name__ == "__main__":
    main()
