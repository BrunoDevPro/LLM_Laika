# Treinar no Kaggle (TPU v5e-8 e 2× T4)

Desde 06/12/2026 o Colab só liga a T4 (A100, L4 e TPU recebem 503/502, também no navegador). O Kaggle dá, de graça,
~20 h por semana de **TPU v5e-8** (8 chips) e ~30 h de **GPU (2× T4)**, mais 15 h com a conta do Colab ligada (45 h).
É preciso confirmar o telefone na conta do Kaggle para liberar os aceleradores.

Os notebooks ficam em `kaggle/`: **`dados.ipynb`** (baixa e tokeniza, sem acelerador) e **`treino_tpu.ipynb`**
(pré-treino na TPU ou nas GPUs). Todas as opções ficam na primeira célula de código (o Kaggle não mostra os campos
`#@param` do Colab).

## Passo a passo

1. **Importar os notebooks**: no Kaggle, **+ Create → New Notebook → File → Import Notebook** e escolha o arquivo
   (ou cole o link do GitHub do `.ipynb`). Deixe os dois **Private**.
2. **Dados** (uma vez): `dados.ipynb` com **Accelerator: None** e **Internet: On** → **Save Version → Save & Run All
   (Commit)**. Baixa Wikipédia, Carolina e ~5,7 bilhões de tokens do GigaVerbo (~2 h, ~0,9 milhão de
   tokens/s), treina o tokenizer de 24 mil e grava ~13 GB de tokens no Output. Não gasta cota de acelerador.
3. **Ensaio nas T4** (opcional, não gasta cota de TPU): `treino_tpu.ipynb`, **+ Add Input → Your Work → Notebooks →
   Dados**, **GPU T4 x2**, `MODO = "teste"`, rodar tudo. Confere o notebook, os tokens e o treino com 2 GPUs.
4. **Treino**: o mesmo notebook com **TPU v5e-8** e `MODO = "auto"`, **Save & Run All**. Ele instala versões que
   funcionam juntas, confere a TPU, faz um teste de poucos minutos com um modelo pequeno (se falhar, para cedo) e
   treina até o limite da sessão.
5. **Continuar**: adicione **este notebook** também como Input (a versão anterior) e rode de novo, sem mudar nada.
   Repita até terminar (12.400 passos ≈ 6,5 bilhões de tokens).

O notebook só baixa o repositório e roda `kaggle/rodar_tpu.py`: uma correção publicada enquanto a execução espera na
fila vale para ela.

## Cota da TPU acabou? Continuar nas 2× T4

É o mesmo notebook de treino: adicione os **Dados** e a **versão anterior** como Input e escolha **GPU T4 x2** (o
modo automático continua sozinho). O ponto de retomada serve nas duas máquinas, e dá para voltar à TPU depois. Nas T4 o micro-lote
cai para 2 e a sessão dura 11 h. Estimativa (não medida): ~5 mil tokens/s nas duas juntas, ou ~0,2 bilhão por sessão
de 11 h; as ~30–45 h semanais de GPU rendem ~0,5 a 0,8 bilhão dos 6,5 (8 a 12%).

## Fine-tuning

`kaggle/finetune.ipynb`: Input = o notebook de treino, **GPU T4 x2** (usa uma), Save & Run All. Baixa a Wikipédia e
o SFT, monta o índice e treina por até `HORAS` (o modelo é validado e salvo ao atingir). Sai em
`laika_chat/finetuned.pt`. Numa T4 só, um 500M vê relativamente poucos dados: os padrões são menores que os do Colab
(SFT 50 mil, 20 mil perguntas da Wikipédia, sem conhecimento, 1 época). **Não testado numa GPU de verdade.**

## Andamento

**Versions → (a versão rodando) → Logs**: `step N | train loss ... | ... tokens/s` a cada 100 passos e
`step N | val loss ...` a cada 250 (o melhor modelo é salvo nessas horas). Só o processo 0 escreve no registro.

## Resultado e Drive

O Output de cada versão fica no Kaggle (`laika_500m/`: `pretrain_best.pt` ~2 GB, `pretrain_last.pt` ~6 GB com o
otimizador, `tokenizer.json`). Para o Drive: abra a versão → **Output** → baixe os arquivos e envie ao Drive (o
Kaggle não grava direto no Drive). Para o fine-tuning, veja acima.

## Como funciona (código)

- `train.py --so-tokenizar` (tokeniza e para) e `--tokens-prontos DIR` (treina sem os textos: tokenizer.json e
  `tokens/` de outra máquina).
- Vários aceleradores: `torchrun` com um processo por acelerador (`WORLD_SIZE`), `DistributedDataParallel` com o
  backend `tpu_dist` (TorchTPU), `nccl` (GPUs) ou `gloo` (processador); a acumulação do preset é dividida entre os
  processos (os tokens por passo não mudam); só o processo 0 grava e escreve; a validação e a decisão de parar são
  médias entre os processos. Na TPU, a topologia vem de `python3 -m torch.tpu.distributed` (documentação do TorchTPU).
- `--horas H`: para depois de H horas e grava o `pretrain_last.pt`.
- Testado em CPU com 2 processos (`gloo`): treino, parada por tempo e retomada. **Não testado numa TPU nem em GPUs
  de verdade**. Em 29/12, o roteiro foi testado com o `torch_tpu` instalado (PyTorch 2.15, Python 3.12) e 2 a 8
  processos no processador. O `torch_tpu` 0.3.0 não importa com o PyTorch 2.16: por isso a versão é fixada. Na TPU,
  só o processo 0 lendo dados do acelerador trava os outros: o `train.py` traz os pesos em todos.
