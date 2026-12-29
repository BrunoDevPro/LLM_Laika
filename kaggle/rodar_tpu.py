"""Pré-treino no Kaggle, chamado pelo treino_tpu.ipynb.

O notebook só baixa o repositório e roda este arquivo: como ele é baixado no COMEÇO de cada execução, uma correção feita
enquanto a execução espera na fila já vale para ela (o notebook na fila não pode mais ser mudado).

Ordem: instala versões que funcionam juntas e confere o acelerador -> teste de poucos minutos com um modelo pequeno,
passando por tudo o que o treino usa (vários processos, recálculo das camadas, salvar, parar e continuar) -> treino.
Uma falha cedo custa minutos de cota, não a execução inteira; uma falha tarde não perde o que foi salvo.
"""
import glob
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

CODIGO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INICIO = float(os.environ.get("LAIKA_INICIO") or time.time())
MODO = os.environ.get("LAIKA_MODO", "auto")  # auto | do_zero | continuar | teste
PRESET = os.environ.get("LAIKA_PRESET", "colab_500m")
HORAS = float(os.environ.get("LAIKA_HORAS") or 0)
MICRO_LOTE = int(os.environ.get("LAIKA_MICRO_LOTE") or 0)
PASSOS = int(os.environ.get("LAIKA_PASSOS") or 0)
ENTRADA = os.environ.get("LAIKA_ENTRADA", "/kaggle/input")
TRABALHO = os.environ.get("LAIKA_TRABALHO", "/kaggle/working")
SIMULAR = int(os.environ.get("LAIKA_SIMULAR") or 0)  # testes no PC: N processos no processador, sem instalar nada
TEMPORARIO = os.environ.get("LAIKA_TEMP", "/tmp")


def falar(texto):
    print(f"[laika {(time.time() - INICIO) / 60:5.1f} min] {texto}", flush=True)


def matar_arvore(raiz):
    """Encerra o processo e TODOS os descendentes: o torchrun põe cada processo de treino num grupo próprio, então
    matar só o grupo dele deixaria o treino vivo, preso ao acelerador."""
    filhos = {}
    for st in glob.glob("/proc/[0-9]*/stat"):
        try:
            with open(st) as f:
                texto = f.read()
        except OSError:
            continue
        pid, pai = int(st.split("/")[2]), int(texto.rsplit(")", 1)[1].split()[1])
        filhos.setdefault(pai, []).append(pid)
    todos, fila = [], [raiz]
    while fila:
        pid = fila.pop()
        todos.append(pid)
        fila += filhos.get(pid, [])
    for pid in todos:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def rodar(comando, silencio_max=1200, ambiente=None):
    """Roda mostrando a saída; devolve o código de saída. Sem nenhuma linha por silencio_max segundos, encerra o grupo
    de processos (um chip esperando outro para sempre gastaria a sessão inteira e perderia a saída)."""
    print("$", " ".join(comando), flush=True)
    p = subprocess.Popen(comando, cwd=CODIGO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                         env=dict(os.environ, PYTHONUNBUFFERED="1", **(ambiente or {})))
    ultimo = [time.time()]

    def ler():
        while pedaco := p.stdout.read1(65536):
            ultimo[0] = time.time()
            sys.stdout.write(pedaco.decode("utf-8", "replace"))
            sys.stdout.flush()

    leitor = threading.Thread(target=ler, daemon=True)
    leitor.start()
    try:
        while p.poll() is None:
            time.sleep(1)
            if time.time() - ultimo[0] > silencio_max:
                falar(f"Sem saída há {silencio_max // 60} min: encerrando.")
                matar_arvore(p.pid)
                p.wait()
    finally:
        if p.poll() is None:  # interrompido: não deixar processos presos ao acelerador
            matar_arvore(p.pid)
    leitor.join(timeout=10)
    return p.returncode


def saida_de(comando):
    r = subprocess.run(comando, cwd=CODIGO, capture_output=True, text=True, timeout=900)
    return r.returncode, r.stdout, r.stderr


def tem_tpu():
    return bool(glob.glob("/dev/vfio/[0-9]*") or glob.glob("/dev/accel*") or os.environ.get("TPU_ACCELERATOR_TYPE"))


def preparar_tpu():
    """Instala versões de torch e torch_tpu que funcionam juntas e confere que a TPU responde. O torch_tpu 0.3.0 só
    tem peças até o PyTorch 2.15: sem fixar, o pip trazia o 2.16 e a importação falhava."""
    conferir = [sys.executable, "-c", "import torch, torch_tpu; import torch.tpu.distributed; "
                "x = (torch.ones(8, device='tpu') * 2).sum().item(); assert x == 16; "
                "print('torch', torch.__version__, '| TPU', torch.tpu.get_device_properties().name)"]
    for versoes in (["torch==2.15.*", "torch_tpu==0.3.0"], ["torch==2.14.*", "torch_tpu==0.3.0"],
                    ["torch==2.15.*", "torch_tpu==0.2.2"]):
        falar(f"Instalando {' '.join(versoes)}...")
        rodar([sys.executable, "-m", "pip", "install", "-q", *versoes,
               "--extra-index-url", "https://download.pytorch.org/whl/cpu"])
        # O mais novo abaixo da 1.0 (que removeu o trainers): lê qualquer tokenizer.json gravado antes.
        rodar([sys.executable, "-m", "pip", "install", "-q", "-U", "tokenizers<1"])
        codigo, saida, erro = saida_de(conferir)
        if codigo == 0:
            falar("Acelerador conferido: " + saida.strip().splitlines()[-1])
            return
        falar(f"Essas versões não funcionaram: {erro.strip().splitlines()[-1][:300] if erro.strip() else codigo}")
    raise SystemExit("Nenhuma combinação de torch e torch_tpu funcionou. Mande este registro para o Claude.")


_DA_TPU = set()  # variáveis que ambiente_tpu() criou (para renovar antes de cada lançamento)


def ambiente_tpu():
    """As variáveis que o torchrun precisa na TPU (topologia, portas e quantos chips)."""
    for nome in _DA_TPU:  # com elas definidas, o módulo devolveria as mesmas portas
        os.environ.pop(nome, None)
    antes = set(os.environ)
    codigo, saida, erro = saida_de([sys.executable, "-m", "torch.tpu.distributed"])
    if codigo != 0:
        raise SystemExit("torch.tpu.distributed falhou:\n" + erro[-2000:])
    for linha in saida.splitlines():
        nome, igual, valor = linha.strip().partition("=")
        if igual and nome.isidentifier():
            os.environ[nome] = valor.strip('"')
    if "WORLD_SIZE" not in os.environ:
        raise SystemExit("torch.tpu.distributed não disse quantos chips há:\n" + saida)
    n = int(os.environ.pop("WORLD_SIZE"))
    _DA_TPU.update(set(os.environ) - antes)
    falar(f"{n} chips. Topologia {os.environ.get('TORCH_TPU_TOPOLOGY')}")
    return n


def treino(processos, extras, silencio_max, ambiente=None):
    if _DA_TPU:  # TPU: portas novas a cada lançamento (as do anterior podem ainda estar ocupadas), depois de uma folga
        time.sleep(20)
        processos = ambiente_tpu()
    base = ["train.py", *extras]
    if processos > 1:
        comando = [sys.executable, "-m", "torch.distributed.run", "--standalone", f"--nproc_per_node={processos}", *base]
    else:
        comando = [sys.executable, *base]
    return rodar(comando, silencio_max, ambiente)


def teste_rapido(processos, dados, extras):
    """Um modelo pequeno por poucos passos: treina, salva, para por tempo, continua e termina. Devolve o ambiente que
    funcionou (com o recálculo das camadas, como no modelo grande, ou sem) ou para tudo."""
    pasta = os.path.join(TEMPORARIO, "laika_teste")
    for recalcular in ("1", "0"):
        shutil.rmtree(pasta, ignore_errors=True)
        ambiente = {"LAIKA_RECALCULAR": recalcular}
        # Sem dropout e com RoPE, como o modelo grande (um preset com dropout testaria outro caminho).
        comuns = ["--preset", "sob_medida", "--parametros-milhoes", "2", "--batch-size", "8", "--accum", "8",
                  "--tokens-prontos", dados, "--out", pasta, "--max-steps", "30", "--eval-every", "10",
                  "--eval-iters", "2", *extras]
        falar(f"TESTE RÁPIDO (recálculo das camadas: {'sim' if recalcular == '1' else 'não'}): treinar e parar")
        ok = treino(processos, comuns + ["--horas", "0.000001"], 1200, ambiente) == 0
        ok = ok and os.path.exists(os.path.join(pasta, "pretrain_last.pt"))
        if ok:
            falar("TESTE RÁPIDO: continuar do ponto salvo até o fim")
            ok = treino(processos, comuns + ["--resume"], 1200, ambiente) == 0
            ok = ok and os.path.exists(os.path.join(pasta, "pretrain_best.pt"))
        if ok:
            falar("TESTE RÁPIDO passou.")
            shutil.rmtree(pasta, ignore_errors=True)
            return ambiente
        falar("TESTE RÁPIDO falhou (o erro está acima).")
    raise SystemExit("O teste rápido falhou nas duas formas: não vou gastar a cota. Mande este registro para o Claude.")


def achar_dados():
    for t in glob.glob(f"{ENTRADA}/**/tokenizer.json", recursive=True):
        if os.path.isdir(os.path.join(os.path.dirname(t), "tokens")):
            return os.path.dirname(t)
    raise SystemExit("Não achei os tokens: + Add Input → Your Work → Notebooks → o notebook Dados.")


def achar(nome):
    achados = glob.glob(f"{ENTRADA}/**/laika_500m/{nome}", recursive=True)
    return max(achados, key=os.path.getmtime) if achados else None


def main():
    if not SIMULAR:
        falar(f"Disco livre em {TRABALHO}: {shutil.disk_usage(TRABALHO).free / 1e9:.0f} GB")
    dados = achar_dados()
    falar(f"Tokens de {dados}")
    saida = os.path.join(TRABALHO, "laika_500m")
    os.makedirs(saida, exist_ok=True)

    modo, ultimo = MODO, achar("pretrain_last.pt")
    if modo == "auto":
        if ultimo:
            modo = "continuar"
        elif achar("terminado.txt"):
            falar("A versão adicionada como Input já terminou o pré-treino: nada a fazer. Para treinar do zero de "
                  "novo, use MODO = \"do_zero\".")
            return
        else:
            modo = "do_zero"
    falar(f"MODO = {modo}")
    if modo == "continuar":
        if not ultimo and not os.path.exists(f"{saida}/pretrain_last.pt"):
            raise SystemExit("MODO = continuar, mas não achei pretrain_last.pt: + Add Input → este notebook "
                             "(a versão anterior).")
        if ultimo:
            origem = os.path.dirname(ultimo)
            for nome in ("pretrain_last.pt", "pretrain_best.pt", "tokenizer.json"):
                if os.path.exists(f"{origem}/{nome}"):
                    falar(f"Copiando {nome} da versão anterior...")
                    shutil.copy(f"{origem}/{nome}", f"{saida}/{nome}")

    if SIMULAR:
        processos, tpu, gpus, limite = SIMULAR, False, 0, 8.4
    elif tem_tpu():
        preparar_tpu()
        processos, tpu, gpus, limite = ambiente_tpu(), True, 0, 8.4  # a sessão de TPU acaba em 9 h; salvar leva minutos
    else:
        rodar([sys.executable, "-m", "pip", "install", "-q", "tokenizers<1"])
        _, n, _ = saida_de([sys.executable, "-c", "import torch; print(torch.cuda.device_count())"])
        gpus = int(n.strip() or 0)
        if not gpus:
            raise SystemExit("Sem TPU nem GPU: ligue o acelerador em Session options → Accelerator.")
        processos, tpu, limite = gpus, False, 11.4  # GPU: 12 h
        falar(f"{gpus} GPU(s)")

    extras = ["--compile"] if gpus else []
    if not SIMULAR:
        os.environ["LAIKA_EXIGIR"] = "tpu" if tpu else "cuda"
    ambiente = teste_rapido(processos, dados, extras)
    if modo == "teste":
        falar("Teste de velocidade no modelo grande...")
    # A T4 tem 16 GB: 4 exemplos de 2048 tokens não cabem num modelo de 500M (a TPU já reduz sozinha).
    micros = [MICRO_LOTE] if MICRO_LOTE else [2, 1] if gpus else [0, 1]
    for tentativa, micro in enumerate(micros):
        restante = limite - (time.time() - INICIO) / 3600
        cmd = ["--preset", PRESET, "--tokens-prontos", dados, "--out", saida, *extras]
        cmd += ["--micro-lote", str(micro)] if micro else []
        if modo == "teste":
            # Nas T4 cada passo do 500M leva mais de um minuto: poucos passos (a velocidade sai no passo 10).
            cmd += ["--max-steps", "12" if gpus else "110", "--eval-every", "100000", "--eval-iters", "4"]
        else:
            # nunca 0: para o train.py, --horas 0 é "sem limite"
            cmd += ["--horas", f"{max(0.000001, min(HORAS or restante, restante)):.6f}"]
            cmd += ["--max-steps", str(PASSOS)] if PASSOS else []
            cmd += ["--resume"] if modo == "continuar" or os.path.exists(f"{saida}/pretrain_last.pt") else []
        falar(f"TREINO (tentativa {tentativa + 1}, micro-lote {micro or 'automático'}, {restante:.1f} h de sessão)")
        comecou = time.time()
        codigo = treino(processos, cmd, 5400, ambiente)  # 90 min sem saída: travou (mesmo lento, sai algo antes)
        if codigo == 0:
            break
        cedo = time.time() - comecou < 1800
        if not cedo or tentativa + 1 == len(micros):
            break
        falar("Falhou logo no começo: tentando com um lote menor, sem esperar outra fila.")

    for f in sorted(glob.glob(f"{saida}/*")):
        print(f"{os.path.getsize(f) / 1e9:8.2f} GB  {f}")
    salvo = os.path.exists(f"{saida}/pretrain_last.pt")  # só o melhor do passo 0 não serve para nada
    if codigo != 0:
        falar("O TREINO PAROU COM ERRO (acima).")
        # Com algo salvo, a execução termina "com sucesso" para o Kaggle guardar o Output.
        if not salvo or modo == "teste":
            raise SystemExit(1)
        falar("O que foi salvo fica no Output: adicione esta versão como Input e rode de novo para continuar.")
    elif modo == "teste":
        falar("Teste pronto: a velocidade é a última linha 'step ... | tokens/s' acima.")
    elif os.path.exists(f"{saida}/pretrain_last.pt"):
        falar("Parou no limite de tempo. Para continuar: + Add Input → este notebook (esta versão) e rode de novo.")
    else:
        with open(f"{saida}/terminado.txt", "w") as f:  # o modo automático não recomeça um treino terminado
            f.write("ok\n")
        falar("Pré-treino terminado: pretrain_best.pt e tokenizer.json no Output.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # o finally de rodar() encerra o treino junto
    main()
