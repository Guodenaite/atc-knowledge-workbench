#!/usr/bin/env bash
# 在实验室服务器上启动 vLLM，同一服务提供原版与微调版，名称与 services/models/models.toml 一致：
#   qwen3-14b          原版基座
#   qwen3-14b-atc-sft  基座 + LoRA 适配器（当前版本）
# 旧版适配器可经 EXTRA_LORA 一并挂上，供 7 号按名称对比，例如 qwen3-14b-atc-sft-v1.0。
#
# 用法：
#   export ATC_VLLM_API_KEY=<自定一串密钥>      # 本机网关用同一个值
#   bash serve_vllm.sh <基座目录> <当前适配器目录>
#   EXTRA_LORA="qwen3-14b-atc-sft-v1.0=<v1.0 适配器目录>" bash serve_vllm.sh <基座目录> <当前适配器目录>
# EXTRA_LORA 可写多个“名称=目录”，以空格分隔。
# 第三个参数起原样传给 vllm serve，例如追加 --enforce-eager。
#
# 只监听服务器本机 127.0.0.1:8000，组员用只能转发端口的 atcguest 账号经 SSH 隧道访问（见 README「给组员开隧道权限」）：
#   ssh -N -L 8000:127.0.0.1:8000 -i ~/.ssh/atc_lab atcguest@<SSH 地址> -p <SSH 端口>
# 训练与推理不能同时占用这张卡，训练结束后再启动。
#
# KV 缓存固定为 8 GiB（约 5 万 token，可同时容纳 6 个以上 8192 长度的请求），可用 KV_CACHE_MEMORY（字节）覆盖。
# 不用 --gpu-memory-utilization：vLLM 0.34 会把上限内的剩余显存全部扩给 KV 缓存，
# 在 HAMi 虚拟化的 4090 48GB 上，无论设 0.85、0.92 还是不设，第一次生成都报 "CUDA out of memory ... 0 bytes allowed"。
# 不要设 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True：HAMi 不支持 cuMemAddressReserve，
# 引擎初始化时即报 CUDA_ERROR_INVALID_VALUE。
# 采样默认不用 FlashInfer：它首次运行要用 ninja 和 nvcc 现场编译算子，
# 在本地盘新建的 vLLM 环境中编译失败，引擎初始化即退出（CalledProcessError: ninja ... cached_ops/sampling）。
set -euo pipefail
export VLLM_USE_FLASHINFER_SAMPLER="${VLLM_USE_FLASHINFER_SAMPLER:-0}"

BASE_MODEL="${1:?第一个参数：基座模型目录}"
ADAPTER="${2:?第二个参数：LoRA 适配器目录}"
PORT="${PORT:-8000}"
: "${ATC_VLLM_API_KEY:?请先 export ATC_VLLM_API_KEY}"

read -r -a EXTRA <<< "${EXTRA_LORA:-}"
LORA_MODULES=("qwen3-14b-atc-sft=$ADAPTER" "${EXTRA[@]}")
ADAPTER_DIRS=()
for m in "${LORA_MODULES[@]}"; do ADAPTER_DIRS+=("${m#*=}"); done
# 取各适配器中最大的秩
LORA_RANK=$(python -c "import json,sys;print(max(json.load(open(d+'/adapter_config.json'))['r'] for d in sys.argv[1:]))" "${ADAPTER_DIRS[@]}")

exec vllm serve "$BASE_MODEL" \
  --served-model-name qwen3-14b \
  --enable-lora \
  --max-lora-rank "$LORA_RANK" \
  --max-loras "${#LORA_MODULES[@]}" \
  --lora-modules "${LORA_MODULES[@]}" \
  --host 127.0.0.1 \
  --port "$PORT" \
  --api-key "$ATC_VLLM_API_KEY" \
  --dtype bfloat16 \
  --max-model-len 8192 \
  --kv-cache-memory "${KV_CACHE_MEMORY:-8589934592}" \
  --max-num-seqs "${MAX_NUM_SEQS:-16}" \
  "${@:3}"
