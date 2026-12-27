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
    except Exception:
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


def abrir_retomada(caminho, limite=3e9):
    """torch.load de um ponto de retomada no processador. Os grandes (o de 500M tem ~6 GB, mais que a folga de RAM da
    máquina da T4) são copiados para o disco local e lidos aos poucos (mmap), sem ocupar a memória inteira."""
    caminho = str(caminho)
    if os.path.getsize(caminho) < limite:
        return torch.load(caminho, map_location="cpu", weights_only=False)
    with tempfile.NamedTemporaryFile(suffix=".pt", delete=False) as t:
        local = t.name
    try:
        shutil.copyfile(caminho, local)
        return torch.load(local, map_location="cpu", weights_only=False, mmap=True)
    finally:
        os.unlink(local)  # no Linux, o mapeamento continua válido depois de apagar


def salvar(obj, caminho, device):
    """torch.save; na TPU, com os tensores trazidos para o processador antes."""
    torch.save(para_cpu(obj) if device == "tpu" else obj, caminho)
