"""Testes do conversor de exportações do WhatsApp (tools/whatsapp.py), com conversas inventadas. Sem PyTorch.

    python tools/teste_whatsapp.py
"""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))

import whatsapp as W  # noqa: E402
from data_utils import WHATSAPP_MIDIA, WHATSAPP_PROXIMA  # noqa: E402

ANDROID = """17/11/2026 07:59 - As mensagens e as chamadas são protegidas com a criptografia de ponta a ponta.
17/11/2026 08:00 - Ana criou o grupo "Família"
17/11/2026 08:01 - Ana: bom dia gente!
17/11/2026 08:02 - Bruno: bom dia
tudo certo pro sábado?
17/11/2026 08:03 - Carla: <Mídia oculta>
17/11/2026 08:04 - Carla: Mensagem apagada
17/11/2026 08:05 - Ana: meu número novo é (11) 98765-4321 e o e-mail ana@exemplo.com
17/11/2026 08:06 - Bruno: olha https://exemplo.com/x?y=1 <Mensagem editada>
17/11/2026 08:07 - Carla: cpf 123.456.789-00
17/11/2026 08:08 - Ana: combinado então
17/11/2026 08:09 - Bruno: fechou
17/11/2026 08:10 - Carla: até sábado
17/11/2026 22:00 - Ana: boa noite
"""
IPHONE = "\n".join(f"‎[18/11/2026, 09:{m:02d}:05] {'Mãe' if m % 2 else 'Bruno'}: mensagem {m}" for m in range(12))
INGLES = "\n".join(f"11/20/26, {1 + m % 12}:{m:02d} PM - {'Eve' if m % 2 else 'Bruno'}: hi {m}" for m in range(12))
SEM_DATA = """Carolina Mendes: alguém vai no jogo amanhã?
Marcos: @Carolina vou sim, me liga xxxxx-xxxx
obs: levo a bola
Renato Dias: Marcos tu viu o placar de ontem?
Obs: é sério
Carolina Mendes: kkkk vi

Marcos: bom dia
Renato Dias: bom dia
Carolina Mendes: kkkk 6767676767 de 2023-2024
Marcos: anota 41 99876-5432
Renato Dias: anotado
"""


class TesteWhatsapp(unittest.TestCase):
    def test_android(self):
        msgs = W.analisar(ANDROID)
        self.assertEqual([m["nome"] for m in msgs][:3], ["Ana", "Bruno", "Carla"])  # sem os avisos do sistema
        self.assertEqual(msgs[1]["texto"], "bom dia\ntudo certo pro sábado?")      # várias linhas
        self.assertEqual(msgs[2]["texto"], WHATSAPP_MIDIA)
        self.assertNotIn("Mensagem apagada", [m["texto"] for m in msgs])
        texto = " ".join(m["texto"] for m in msgs)
        for cru in ("98765", "ana@exemplo", "https://", "123.456", "Mensagem editada"):
            self.assertNotIn(cru, texto)
        for marca in ("<telefone>", "<email>", "<link>", "<cpf>"):
            self.assertIn(marca, texto)

    def test_iphone_e_ingles(self):
        ip = W.analisar(IPHONE)
        self.assertEqual(len(ip), 12)
        self.assertEqual(ip[0]["nome"], "Bruno")
        self.assertEqual(ip[0]["quando"].day, 18)
        en = W.analisar(INGLES)
        self.assertEqual(len(en), 12)
        self.assertEqual((en[0]["quando"].month, en[0]["quando"].day, en[0]["quando"].hour), (11, 20, 13))  # 1 PM

    def test_sem_data(self):
        msgs = W.analisar(SEM_DATA)
        self.assertEqual([m["nome"] for m in msgs][:6],
                         ["Carolina Mendes", "Marcos", "Renato Dias", "Carolina Mendes", "Marcos", "Renato Dias"])
        self.assertEqual(msgs[1]["texto"], "@Carolina vou sim, me liga xxxxx-xxxx\nobs: levo a bola")  # várias linhas
        self.assertEqual(msgs[2]["texto"], "Marcos tu viu o placar de ontem?\nObs: é sério")
        self.assertEqual((msgs[1]["quando"] - msgs[0]["quando"]).total_seconds(), 60)
        self.assertGreaterEqual((msgs[4]["quando"] - msgs[3]["quando"]).days, 1)  # linha em branco = outro papo
        self.assertEqual(msgs[-3]["texto"], "kkkk 6767676767 de 2023-2024")  # não são telefones
        self.assertEqual(msgs[-2]["texto"], "anota <telefone>")
        exs, _ = W.exemplos(msgs, "Turma", True, lambda s: len(s) // 4, 512, horas=12)
        bom_dia = [p for i, p, r in exs if r == "bom dia" and msgs[i]["nome"] == "Renato Dias"][0]
        self.assertNotIn("placar", bom_dia)  # o papo anterior não entra no contexto

    def test_titulo(self):
        self.assertEqual(W.titulo_da_conversa("Conversa do WhatsApp com Família Silva"), "Família Silva")
        self.assertEqual(W.titulo_da_conversa("WhatsApp Chat with Eve (2)"), "Eve")

    def test_exemplos(self):
        msgs = W.analisar(ANDROID)
        exs, _ = W.exemplos(msgs, "Família", True, lambda s: len(s) // 4, 512, max_contexto=3, horas=12)
        respostas = [r for _, _, r in exs]
        self.assertNotIn(WHATSAPP_MIDIA, respostas)  # mídia nunca é alvo
        for i, prompt, resposta in exs:
            linhas = prompt.split("\n")
            self.assertTrue(linhas[0].startswith('WhatsApp, grupo "Família"'))
            self.assertEqual(linhas[-1], WHATSAPP_PROXIMA.strip())  # sem o nome: teclado unificado
            # no máximo 3 mensagens de contexto (uma mensagem de várias linhas ocupa várias linhas do prompt)
            self.assertLessEqual(sum(l.startswith("[") for l in linhas), 3)
        com_nome, _ = W.exemplos(msgs, "Família", True, lambda s: len(s) // 4, 512, max_contexto=3, com_nome=True)
        for i, prompt, _ in com_nome:
            self.assertEqual(prompt.split("\n")[-1], WHATSAPP_PROXIMA + msgs[i]["nome"])
        # "boa noite" (22:00) não vê as mensagens da manhã: são de mais de 12 h antes.
        ultimo = [p for i, p, r in exs if r == "boa noite"][0]
        self.assertEqual(len(ultimo.split("\n")), 2)
        # Janela pequena: o contexto é cortado, não o exemplo.
        curtos, pulados = W.exemplos(msgs, "Família", True, lambda s: len(s) // 4, 30, max_contexto=10)
        self.assertTrue(curtos)
        self.assertTrue(all(len(p) // 4 < 30 for _, p, _ in curtos))

    def test_linha_de_comando(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "entrada").mkdir()
            (d / "entrada" / "Conversa do WhatsApp com Família.txt").write_text(ANDROID * 3, encoding="utf-8")
            with zipfile.ZipFile(d / "entrada" / "Conversa do WhatsApp com Mãe.zip", "w") as z:
                z.writestr("_chat.txt", IPHONE)
            r = subprocess.run([sys.executable, str(AQUI / "whatsapp.py"), str(d / "entrada"), "--saida", str(d / "s"),
                                "--teste", "0.2"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            # Na tela, nenhum nome de pessoa ou de conversa (o registro do Colab pelo app é público).
            for nome in ("Ana", "Bruno", "Carla", "Família", "Mãe"):
                self.assertNotIn(nome, r.stdout)
            self.assertIn("Família", (d / "s" / "relatorio.txt").read_text(encoding="utf-8"))
            treino = [json.loads(l) for f in (d / "s" / "treino").glob("*.jsonl") for l in f.open()]
            teste = [json.loads(l) for f in (d / "s" / "teste").glob("*.jsonl") for l in f.open()]
            self.assertTrue(treino and teste)
            self.assertTrue(all(len(x) == 1 and len(x[0]) == 2 for x in treino))
            self.assertTrue(any("conversa com Mãe" in x[0][0] for x in treino))


if __name__ == "__main__":
    unittest.main(verbosity=2)
