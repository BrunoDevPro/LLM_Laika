"""Escolha do acelerador: GPU (CUDA), TPU (TorchTPU) ou processador.

A TPU v6e-1 / v5e-1 do Colab roda o PyTorch pelo TorchTPU (pacote `torch_tpu`, que substituiu o PyTorch/XLA):
instalado, ele registra o dispositivo "tpu" no próprio torch, e o código de treino é o mesmo da GPU (modo
eager, bf16 nativo, sem GradScaler). A célula 1 do colab.ipynb instala o pacote quando a máquina é uma TPU.

Ainda não testado numa TPU de verdade (o ambiente de desenvolvimento não tem uma): rode um treino curto antes.
"""
import os
import shutil
import tempfile

import torch


def tpu_disponivel():
    """True se o TorchTPU está instalado e há uma TPU na máquina."""
    if os.environ.get("LAIKA_SEM_TPU"):
        return False
    try:
        import torch_tpu  # noqa: F401  (registra o dispositivo "tpu"; com o autoload do torch, já veio)
    except ImportError:
        if not hasattr(torch, "tpu"):
            return False
    try:
        torch.zeros(1, device="tpu")
        return True
    except Exception as e:
        print(f"Há o pacote da TPU, mas ela não respondeu: {e!r}", flush=True)
        return False


def escolher():
    """'cuda', 'tpu' ou 'cpu', nessa ordem de preferência."""
    if torch.cuda.is_available():
        return "cuda"
    if tpu_disponivel():
        return "tpu"
    return "cpu"


def usa_bf16(device):
    """bf16 na TPU e nas GPUs que o suportam (A100, L4, H100); a T4 fica no fp16 com GradScaler."""
    if device == "tpu":
        return True
    # is_bf16_supported() responde True na T4 nas versões novas do PyTorch, mas ali o bf16 é imitado por software
    # (~4x mais lento): só vale a partir das GPUs que fazem a conta no chip (Ampere, capacidade 8.0).
    return device == "cuda" and torch.cuda.get_device_capability()[0] >= 8


def nome(device):
    """Nome para o registro: 'cuda (NVIDIA A100...)', 'tpu (TPU v6e)' ou 'cpu'."""
    try:
        if device == "cuda":
            return f"cuda ({torch.cuda.get_device_name(0)})"
        if device == "tpu":
            return f"tpu ({torch.tpu.get_device_properties().name})"
    except Exception:
        pass
    return device


def map_location(device):
    """Onde abrir um checkpoint: na TPU, abre no processador e o load_state_dict copia para a TPU."""
    return "cpu" if device == "tpu" else device


def para_cpu(obj):
    """Cópia no processador (tensores, dicts, listas), para salvar com torch.save fora da TPU."""
    if torch.is_tensor(obj):
        return obj.detach().cpu()
    if isinstance(obj, dict):
        return {k: para_cpu(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(para_cpu(v) for v in obj)
    return obj


def abrir_retomada(caminho):
    """torch.load de um ponto de retomada no processador, lendo aos poucos (mmap): o de 500M tem ~6 GB, mais que a folga
    de RAM da máquina da T4. No Google Drive, um arquivo grande é antes copiado para o disco local; fora dele (Kaggle,
    PC) é lido do próprio lugar, porque os 8 processos da TPU fariam 8 cópias (~48 GB) e o disco não aguentaria."""
    caminho = str(caminho)
    if not (os.path.realpath(caminho).startswith("/content/drive") and os.path.getsize(caminho) >= 3e9):
        return torch.load(caminho, map_location="cpu", weights_only=False, mmap=True)
    with tempfile.NamedTemporaryFile(suffix=".pt", delete=False) as t:
        local = t.name
    try:
        shutil.copyfile(caminho, local)
        return torch.load(local, map_location="cpu", weights_only=False, mmap=True)
    finally:
        os.unlink(local)  # no Linux, o mapeamento continua válido depois de apagar


def carregar_otimizador(optimizer, estado):
    """optimizer.load_state_dict mantendo o jeito de atualizar desta máquina. O estado salvo traz as opções de quando
    foi gravado e elas substituiriam as atuais: um ponto de GPU (fused=True) continuado na TPU tentaria o AdamW
    fundido, que lá não existe."""
    grupos = [dict(salvo, fused=atual.get("fused"), foreach=atual.get("foreach"))
              for salvo, atual in zip(estado["param_groups"], optimizer.param_groups, strict=True)]
    optimizer.load_state_dict({**estado, "param_groups": grupos})


def salvar(obj, caminho, device):
    """torch.save; na TPU, com os tensores trazidos para o processador antes."""
    torch.save(para_cpu(obj) if device == "tpu" else obj, caminho)
