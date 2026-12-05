#!/usr/bin/env bash
# v4 actor server: SWE-Lego-Qwen3-8B in vLLM (OpenAI API on :8000), for rollout generation.
# Usage: [MODEL=dir NAME=served-name] serve_vllm_v4.sh [quantization=fp8] [max_len=49152] [gpu_util=0.92]
# Actor 1 by default; actor 3: MODEL=/home/user/models/Qwen3-8B-vllm NAME=actor3.
set -euo pipefail
source /home/user/.venvs/pilot-vllm/bin/activate
export CUDA_HOME=/home/user/.venvs/pilot-vllm/lib/python3.12/site-packages/nvidia/cu13
export PATH="$CUDA_HOME/bin:/home/user/.venvs/pilot-vllm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/lib/wsl/lib"
export PYTHONUNBUFFERED=1
# No host C++ compiler: FlashInfer JIT kernels cannot be built. Attention runs on the Triton
# backend (FP8 KV supported); sampling uses vLLM's PyTorch sampler.
export VLLM_USE_FLASHINFER_SAMPLER=0
QUANT="${1:-fp8}"
MAX_LEN="${2:-49152}"
GPU_UTIL="${3:-0.92}"
exec vllm serve "${MODEL:-/home/user/models/SWE-Lego-Qwen3-8B-vllm}" \
  --served-model-name "${NAME:-actor1}" \
  --quantization "$QUANT" \
  --kv-cache-dtype fp8 \
  --max-model-len "$MAX_LEN" \
  --gpu-memory-utilization "$GPU_UTIL" \
  --enable-prefix-caching \
  --kv-offloading-backend native --kv-offloading-size "${KV_OFFLOAD_GB:-10}" \
  --attention-backend TRITON_ATTN \
  --max-num-seqs 8 \
  --max-logprobs 20 \
  --generation-config vllm \
  --host 127.0.0.1 --port 8000
