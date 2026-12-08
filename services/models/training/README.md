# Qwen3 LoRA 监督微调（4 号）

用 3 号的 `atc-sft-v1.0` 数据微调 Qwen3-14B，训练、重载推理和服务化都在本目录。微调后的适配器挂到 vLLM，供网关菜单中的 `qwen3-14b-atc-sft` 调用。

| 文件 | 作用 |
|---|---|
| `train_sft.py` | LoRA 训练。只对回答部分计算损失，每轮在开发集上算损失，保留最低那一轮 |
| `eval_dev.py` | 重载基座或基座加适配器，逐条推理开发集，检查证据引用 |
| `serve_vllm.sh` | 启动 vLLM，同时提供原版与微调版 |
| `common.py` | 数据读取、Qwen3 模板拼接、数据版本记录 |

数据默认读取 `data/samples/data/` 下的 `train.messages.jsonl` 和 `dev.messages.jsonl`。模板按 `enable_thinking=False` 拼接，与网关调用时的参数一致。脚本会核对模板拼接结果，格式不一致时直接报错。

脚本兼容 transformers 4.56 及 5.x，并关闭 5.x 默认的 Hub 加速内核（`USE_HUB_KERNELS=NO`），运行时不访问 Hugging Face。CUDA 版 torch 在国内可从上海交大镜像下载，例如 `pip install torch==2.9.1+cu128 -f https://mirror.sjtu.edu.cn/pytorch-wheels/cu128/`。

**本机验证**：Windows、RTX 4060 8GB、torch 2.9.1+cu128、transformers 5.27、peft 0.22，以 Qwen3-0.6B 跑通下文步骤 1–2。10 条训练 3 步，开发集损失 0.650。重载适配器后两道开发题均引用参考证据，未出现证据外编号或思考块。

## 服务器上从头跑

以下路径以实验室服务器为例。模型和输出放在 `/private/atc_kb`，不放进仓库。

```bash
cd <仓库目录> && git pull && cd services/models/training
pip install -r requirements.txt          # torch 按 requirements.txt 的注释单独安装

BASE=/private/atc_kb/models/Qwen3-14B
OUT=/private/atc_kb/outputs

# 1. 试训：10 条训练、3 条开发，1 轮，验证读取、训练和保存
python train_sft.py --base-model $BASE --limit 10 --eval-limit 3 --epochs 1 --output $OUT/smoke
# 2. 重载试训适配器，推理 2 条开发题
python eval_dev.py --base-model $BASE --adapter $OUT/smoke/adapter --limit 2 --output $OUT/eval/smoke

# 3. 正式训练：61 条训练，25 条开发，3 轮
python train_sft.py --base-model $BASE --output $OUT/atc-sft-v1.0-r16
# 4. 微调前基线与微调后结果，同一开发集、同一解码参数
python eval_dev.py --base-model $BASE --output $OUT/eval/base
python eval_dev.py --base-model $BASE --adapter $OUT/atc-sft-v1.0-r16/adapter --output $OUT/eval/sft-v1.0-r16
```

正式训练结束后会打印每轮开发集损失和选中的检查点，完整记录在 `run_info.json`。其中包括基座路径、数据版本与摘要、样本编号、训练参数、逐步损失、环境版本和提交号。交接时引用这个文件。

## 启动推理服务

```bash
export ATC_VLLM_API_KEY=<自定一串密钥>
bash serve_vllm.sh $BASE $OUT/atc-sft-v1.0-r16/adapter
```

服务监听服务器本机 `127.0.0.1:8000`。本机打通 SSH 隧道，并把同一个密钥设为 `ATC_VLLM_API_KEY` 后，网关菜单中的两个 Qwen3-14B 选项会变为可用。启动方法见[网关说明](../README.md#配置密钥)。

## 已知限制

- `atc-sft-v1.0` 的训练划分不含 `ask_user` 样本，12 条追问题都在开发集。开发集中追问题的表现只作观察，不能说明训练提供过追问示范。
- `eval_dev.py` 的自动检查只覆盖格式与引用：是否引用了证据之外的编号、参考证据召回率和问号。结论是否正确需按 3 号的评分口径人工判断，或由 7 号评测。
