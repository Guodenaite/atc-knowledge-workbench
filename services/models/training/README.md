# Qwen3 LoRA 监督微调（4 号）

用 3 号的 `atc-sft` 数据（当前 v1.1）微调 Qwen3-14B，训练、重载推理和服务化都在本目录。微调后的适配器挂到 vLLM，供网关菜单中的 `qwen3-14b-atc-sft` 调用。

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

## 服务器实测 · atc-sft-v1.0-r16

2026-12-08 在实验室服务器上按上文步骤 1–4 跑完。逐项记录见 [`results/atc-sft-v1.0-r16/`](results/atc-sft-v1.0-r16/)：`run_info.json` 为训练记录，`eval-base/` 与 `eval-sft/` 各含 `summary.json` 汇总和 `outputs.jsonl` 逐条回答。适配器权重留在服务器 `/private/atc_kb/outputs/atc-sft-v1.0-r16/adapter`，不进仓库。

| 项目 | 内容 |
|---|---|
| 基座 | Qwen3-14B（ModelScope `Qwen/Qwen3-14B`），bf16 |
| 数据 | `atc-sft-v1.0`，快照 `atc-role1-full-20261208-v2`，训练 61 条、开发 25 条 |
| 训练 | LoRA r=16、alpha=32，学习率 1e-4，有效批量 4，3 轮共 48 步，代码提交 `bb3cf66` |
| 选中检查点 | 第 2 轮（`checkpoint-32`） |
| 环境 | RTX 4090 48GB（HAMi 虚拟化），torch 2.15.0+cu132，transformers 5.17，peft 0.18.1；推理 vLLM 0.34.0 |

各轮开发集损失：第 1 轮 1.1956，第 2 轮 **1.1766**，第 3 轮 1.1774。第 2 轮后基本持平，未见过拟合。下降幅度小，一是训练只有 61 条；二是开发集 25 条中 12 条为追问题，训练集里没有这类样本。

开发集对比使用同一开发集、贪心解码、`enable_thinking=False`、最多 1024 个新 token：

| 指标 | 原版 | 微调版 |
|---|---|---|
| 引用了证据之外的编号 | 0 | 0 |
| 输出含思考块 | 0 | 0 |
| 参考证据平均召回 | 1.0 | 1.0 |
| 追问题（12 条）中未引用证据 | 4 | 0 |
| 追问题（12 条）中含问号 | 1 | 12 |
| 直接回答题（12 条）中含问号 | 0 | 12 |

开发题已在提示中给出证据原文，所以原版也能做到不编号、全召回，这几项自动指标区分不出两者。能确认的变化是：追问题中，原版有 4 条完全没有引用证据，微调版全部引用。“含问号”不能用来判断是否追问，因为 3 号的 61 条训练答案都含问号，微调版学到的是这个格式。追问是否到位，需对照 `eval-base/outputs.jsonl` 与 `eval-sft/outputs.jsonl` 中 `expected_action` 为 `ask_user` 的条目人工判断。

## 服务器实测 · atc-sft-v1.1-r16

2026-12-09 在实验室服务器上训练。网络盘卡顿，环境、模型、代码与输出均放在本地盘 `/root/atc`（见[网络盘卡顿时改用本地盘](#网络盘卡顿时改用本地盘)）。代码目录是复制件，不是 git 仓库，所以 `run_info.json` 的 `git_commit` 为空；训练与评测脚本自 `bb3cf66` 起没有改动。逐项记录见 [`results/atc-sft-v1.1-r16/`](results/atc-sft-v1.1-r16/)。适配器在服务器 `/root/atc/outputs/atc-sft-v1.1-r16/adapter`，存档于 `/private/atc_kb/outputs/atc-sft-v1.1-r16/`，不进仓库。

| 项目 | 内容 |
|---|---|
| 数据 | `atc-sft-v1.1`，快照 `atc-role1-full-20261208-v2`，训练 101 条、开发 25 条；开发集 `dev.messages.jsonl` 与 v1.0 相同（sha256 `b542dd73…`） |
| 训练 | 参数与 v1.0 相同，3 轮共 78 步、预热 8 步，用时 6 分钟 |
| 选中检查点 | 第 3 轮（`checkpoint-78`） |
| 环境 | Python 3.12.16，torch 2.15.0+cu132，transformers 5.17.0，peft 0.18.1；推理 vLLM 0.34.0 |

各轮开发集损失：第 1 轮 0.9952，第 2 轮 0.7935，第 3 轮 **0.7866**。v1.0 最低为 1.1766。开发集相同，两者可以直接比较。第 2、3 轮基本持平，训练集损失已降到 0.2–0.3，再加轮数收益不大。

3 号的标准答案中，追问题（12 条）只说明缺什么、请用户补充，不引用证据编号；直接回答题全部引用编号；所有答案都含问号。因此“含问号”区分不出几版，“追问题未引用编号”越多越接近标准答案。原版基座与开发集均未变，沿用 v1.0 的 `eval-base/`。

| 指标（开发集 25 条） | 原版 | v1.0 | v1.1 |
|---|---|---|---|
| 开发集损失 | — | 1.1766 | **0.7866** |
| 引用了证据之外的编号 / 输出含思考块 | 0 / 0 | 0 / 0 | 0 / 0 |
| 直接回答题（12 条）引用证据 | 12 | 12 | 12 |
| 追问题（12 条）不引用编号（标准答案为 12） | 4 | 0 | 5 |
| 追问题（12 条）向用户索要信息（人工初判） | 8 | 0 | **11** |
| 非追问题中出现“请补充” | 0 | 0 | 0 |

人工初判由 4 号逐条阅读 `outputs.jsonl` 得出，判断标准是回答是否说明缺少哪些信息并请用户补充，待 7 号复核。

- v1.0 训练集没有追问样本，12 条追问题全部只复述条款、直接作答，比原版更差。
- v1.1 有 11 条会索要信息，只有 `R3-0067`（连续执勤上限）直接给出 10 小时，没有追问是否属于例外情形。
- v1.1 中有 7 条先复述条款并引用编号，再请用户补充，和标准答案的写法不同，但没有给出未经确认的结论。
- v1.1 没有在直接回答题中多余追问。
- `R3-0063` 中，v1.1 把需补充的“顺风分量”写成了“侧风分量”。

## 启动推理服务

在 tmux 中启动，断开 SSH 后服务继续运行：

```bash
tmux new -s atc                       # 已有会话则 tmux attach -t atc
conda activate /root/atc/env-serve
export ATC_VLLM_API_KEY=<自定一串密钥>   # 可用 openssl rand -hex 16 生成，组员网关用同一个值
EXTRA_LORA="qwen3-14b-atc-sft-v1.0=$OUT/atc-sft-v1.0-r16/adapter" \
  bash serve_vllm.sh $BASE $OUT/atc-sft-v1.1-r16/adapter 2>&1 | tee /root/atc/vllm.log
```

`qwen3-14b-atc-sft` 指向当前版本 v1.1，网关菜单不变。`EXTRA_LORA` 另挂旧版 `qwen3-14b-atc-sft-v1.0`，供 7 号按名称对比；只需当前版本时省略这一行。

首次启动需 3–5 分钟，含加载权重、编译和预热。出现 `Application startup complete.` 后按 `Ctrl+B` 再按 `D` 离开会话。在服务器上确认：

```bash
curl -s http://127.0.0.1:8000/v1/models -H "Authorization: Bearer $ATC_VLLM_API_KEY"
```

返回中应有 `qwen3-14b`，以及 `parent` 为它的 `qwen3-14b-atc-sft` 和 `qwen3-14b-atc-sft-v1.0`。服务只监听服务器本机 `127.0.0.1:8000`，组员连接方法见[网关说明](../README.md#连接实验室模型)。

`serve_vllm.sh` 用 `--kv-cache-memory` 把 KV 缓存固定为 8 GiB，约 5 万 token，同时最多处理 16 个请求，不设 `--gpu-memory-utilization`。vLLM 0.34 会把上限内的剩余显存全部扩给 KV 缓存。在 HAMi 虚拟化的 48GB 卡上，设 0.85、0.92 或不设上限时，第一次生成都会报 `CUDA out of memory ... 0 bytes allowed`，引擎随即退出，网关依次收到 `upstream_error` 和 `unavailable`。不要设 `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`：HAMi 不支持这种分配方式，vLLM 初始化时就会报 `CUDA_ERROR_INVALID_VALUE`。采样默认不用 FlashInfer（`VLLM_USE_FLASHINFER_SAMPLER=0`）：它首次运行要用 `ninja` 现场编译算子，在新建的环境中编译失败，引擎随即退出。

### 网络盘卡顿时改用本地盘

2026-12-09 服务器 `/private` 读大文件正常（约 450MB/s），但列目录、打开文件每次要等数秒到数十秒。从 `/private/atc_kb/envs` 启动的训练进程卡在导入 Python 库上，85 分钟未加载模型。改为把环境、模型、代码和输出都放在本地盘 `/root/atc`：

```bash
mkdir -p /root/atc/models /root/atc/outputs /root/atc/repo
rsync -ah --info=progress2 /private/atc_kb/models/Qwen3-14B/ /root/atc/models/Qwen3-14B/   # 约 1 分钟
cp -r /private/atc_kb/repo/services /private/atc_kb/repo/data /root/atc/repo/
conda create -y -p /root/atc/env-train python=3.12 && conda activate /root/atc/env-train
pip install torch==2.15.0 "transformers==5.17.*" peft==0.18.1 accelerate -i https://mirror.sjtu.edu.cn/pypi/web/simple
conda create -y -p /root/atc/env-serve python=3.12 && conda activate /root/atc/env-serve
pip install vllm==0.34.0 -i https://mirror.sjtu.edu.cn/pypi/web/simple
BASE=/root/atc/models/Qwen3-14B; OUT=/root/atc/outputs
```

本地盘在容器重建后清空，训练与评测结果需复制回 `/private/atc_kb/outputs/` 存档。

### 给组员开隧道权限

组员使用专用账号 `atcguest`，只能转发到 `127.0.0.1:8000`，不能登录或执行命令。root 凭据不外发。

首次在服务器上建立账号：

```bash
sshd -T | grep -Ei "allowtcpforwarding|pubkeyauthentication"   # 应为 yes（或 local）
useradd -m -s /usr/sbin/nologin atcguest
usermod -p '*' atcguest                                          # 无密码，只能用钥匙
install -d -m 700 -o atcguest -g atcguest /home/atcguest/.ssh
install -m 600 -o atcguest -g atcguest /dev/null /home/atcguest/.ssh/authorized_keys
```

每收到一个组员的公钥，追加一行：

```bash
echo 'restrict,port-forwarding,permitopen="127.0.0.1:8000",command="/bin/false" ssh-ed25519 AAAA... 5号' >> /home/atcguest/.ssh/authorized_keys
cp /home/atcguest/.ssh/authorized_keys /private/atc_kb/guest_authorized_keys   # 备份，容器重建后可恢复
```

删除对应行即可收回权限。容器重建后，若 `id atcguest` 报不存在，重新执行建账号的命令，再把备份拷回 `authorized_keys`，并恢复属主和权限。

## 已知限制

- `atc-sft-v1.0` 的训练划分不含 `ask_user` 样本，12 条追问题都在开发集。开发集中追问题的表现只作观察，不能说明训练提供过追问示范。
- 训练与推理不能同时占用这张卡。训练前先停掉 vLLM，训练结束后再按上文重新启动，并通知组员。
- `eval_dev.py` 的自动检查只覆盖格式与引用：是否引用了证据之外的编号、参考证据召回率和问号。结论是否正确需按 3 号的评分口径人工判断，或由 7 号评测。
