#!/usr/bin/env bash
# 在实验室服务器上启动 vLLM，同一服务提供原版与微调版，名称与 services/models/models.toml 一致：
#   qwen3-14b          原版基座
#   qwen3-14b-atc-sft  基座 + LoRA 适配器
#
# 用法：
#   export ATC_VLLM_API_KEY=<自定一串密钥>      # 本机网关用同一个值
#   bash serve_vllm.sh /private/atc_kb/models/Qwen3-14B /private/atc_kb/outputs/atc-sft-v1.0-r16/adapter
#
# 只监听服务器本机 127.0.0.1:8000，组员经 SSH 隧道访问：
#   ssh -N -L 8000:localhost:8000 root@<SSH 地址> -p <SSH 端口>
# 训练与推理不能同时占用这张卡，训练结束后再启动。
set -euo pipefail

BASE_MODEL="${1:?第一个参数：基座模型目录}"
ADAPTER="${2:?第二个参数：LoRA 适配器目录}"
PORT="${PORT:-8000}"
: "${ATC_VLLM_API_KEY:?请先 export ATC_VLLM_API_KEY}"

LORA_RANK=$(python -c "import json,sys;print(json.load(open(sys.argv[1]))['r'])" "$ADAPTER/adapter_config.json")

exec vllm serve "$BASE_MODEL" \
  --served-model-name qwen3-14b \
  --enable-lora \
  --max-lora-rank "$LORA_RANK" \
  --lora-modules "qwen3-14b-atc-sft=$ADAPTER" \
  --host 127.0.0.1 \
  --port "$PORT" \
  --api-key "$ATC_VLLM_API_KEY" \
  --dtype bfloat16 \
  --max-model-len 8192 \
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION:-0.85}"
