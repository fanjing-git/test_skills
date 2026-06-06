# store-voice-qc · 门店语音质检 Agent Skill

基于 [take-home.md](../../../take-home.md) 要求，处理 2 段门店营业录音，生成含 **6 项质检内容** 的《每日门店质检报告》。

## 文档

| 文档 | 说明 |
|------|------|
| [docs/user-guide.md](docs/user-guide.md) | **客户使用指南**（配置、命令行、验收） |
| [SKILL.md](SKILL.md) | Agent 工作流与开发 Checklist |
| [docs/technical-architecture.md](docs/technical-architecture.md) | 技术架构说明 |
| [docs/development-plan.md](docs/development-plan.md) | 详细开发计划 |
| [reference.md](reference.md) | 覆盖率口径、话术词表、长音频策略 |
| [examples.md](examples.md) | 使用示例 |

## 环境要求

- Python 3.12+
- conda 环境 **`langchain-learn`**（所有 Python 包 + WeasyPrint 原生库均在此环境内）
- **ffmpeg**（音频切分；可 winget 安装，脚本有路径兜底）

### 乙方一键安装（推荐）

```powershell
conda env create -f environment.yml
conda activate langchain-learn
cd .cursor/skills/store-voice-qc

# 验证 WeasyPrint（Pango DLL 来自 conda env 的 Library/bin）
python -m weasyprint --info
ffmpeg -version
python scripts/verify_env.py
```

### 已有环境时补装 PDF 依赖

```powershell
conda activate langchain-learn
conda install -c conda-forge pango cairo -y
pip install -r requirements.txt
python -m weasyprint --info
```

> **说明：** 不要将 MSYS2 的 `bin` 加入系统 PATH。PDF 依赖优先使用 conda 环境内
> `%CONDA_PREFIX%\Library\bin`（脚本会自动检测）。

### 导出当前环境给甲方/归档

```powershell
conda activate langchain-learn
conda env export --from-history > config/environment-lock.yml
pip-compile requirements.txt -o config/requirements-skill-lock.txt
```

**交付给乙方的依赖文件：**

| 文件 | 用途 |
|------|------|
| `environment.yml` | conda 创建环境（python + pango + cairo + pip 依赖） |
| `requirements.txt` | Skill 直接依赖（版本与开发环境一致） |
| `config/requirements-skill-lock.txt` | 全量传递依赖锁定（精确复现，可选） |

乙方验收三步：

```powershell
conda activate langchain-learn
pip install -r requirements.txt
python scripts/verify_env.py && pytest tests/ -v --cov=scripts --cov-fail-under=85
```

## 配置 API Key

```bash
cp config/.env.example .env
# 编辑 .env，填入 ASR_API_KEY、LLM_API_KEY（勿提交 .env）
```

| 变量 | 说明 |
|------|------|
| `ASR_PROVIDER` | `openai`（Whisper）或 `aliyun`/`dashscope`（百炼 qwen3-asr-flash） |
| `LLM_PROVIDER` | `openai` 兼容端点（开发期使用 DeepSeek） |
| `MAX_CONCURRENCY` | 并发数，默认 3，上限 8 |

## 录音文件

将 take-home 指定的 2 个 MP3 放入项目根目录 `recordings/`（已 gitignore）：

- `375d87bf720c_20251231173958.mp3`（~5h，17:39:58 起）
- `eaa51edcd698_20251231224000.mp3`（~4h02m，22:40:00 起）

**文件名须保持原始名，禁止改名。**

## 运行流水线

```powershell
conda activate langchain-learn
cd .cursor/skills/store-voice-qc

# 全量跑通（01～06）
python scripts/run_pipeline.py --input-dir ../../../recordings

# 校验报告结构
python scripts/06_validate_report.py output/report.md

# 第 2 次跑通：对比 heading 稳定性
python scripts/run_pipeline.py --input-dir ../../../recordings --from-step 04 --resume
python scripts/06_validate_report.py output/report.md --baseline output_run1/report.md

# 可选：PDF + 样例报告
python scripts/07_export_pdf.py output/report.md --pdf-path examples/sample_report.pdf
python scripts/08_copy_sample_report.py output/report.md
```

### 处理范围（processing_scope）

| 模式 | 命令 | 说明 |
|------|------|------|
| **full** | 默认全量 | 2 段 MP3 全部 chunk（58 段 × 600s） |
| **sampled** | `--max-chunks N` | 仅分析前 N 个 chunk，用于开发调试 |

全量验收要求 `processing_scope=full`，见 `output/report.md` 报告概览。

## Cursor 加载 Skill

Skill 位于 `.cursor/skills/store-voice-qc/`，Cursor 会自动发现项目级 Skill。在 Chat 中提及「门店录音质检」即可触发。

## 方案思路

1. **音频 → 转写 → 6 项 Map-Reduce 分析 → Jinja2 填模板 → validate → PDF**
2. LLM 只产 JSON（`schemas/`），Markdown 由 `report-template.md` 渲染，保证结构稳定
3. 长音频 **10 分钟/片 + 30 秒 overlap**，支持 `--resume` 断点续跑
4. 百炼 ASR 对 600s chunk 内部再切 240s 子段（API 5 分钟限制），对 pipeline 透明

详见 [docs/technical-architecture.md](docs/technical-architecture.md)。

## 成本与耗时（Phase5 全量实测）

基于 2 段录音（合计 **~542 分钟**、**58 个 chunk**）在 `MAX_CONCURRENCY=3` 下的实测与估算：

| 项目 | 数值 |
|------|------|
| 转写 chunk 数 | 58（600s/片，30s overlap） |
| ASR 提供商 | 百炼 `qwen3-asr-flash`（每 chunk 最多 3 次子请求） |
| LLM Map 调用 | 348 次/chunk×6 section） |
| LLM Reduce | 1 次 synthesize（改进方案汇总） |
| Analyze Map 耗时 | ~6～8 分钟（348 并发调用） |
| 全流水线 wall time | ~2～4 小时（含 ASR，视网络与配额） |
| LLM token（单次全量 analyze） | 输入 ~80k+ / 输出 ~15k+（见 `workspace/metrics/cost.json`） |
| 估算 LLM 费用 | ~$0.02～$0.05/次 analyze（DeepSeek 单价） |
| ASR 费用 | 视百炼/Whisper 单价，全量约数美元量级 |

> **说明：** `workspace/metrics/cost.json` 记录最近一次 Step 04 的 LLM 用量；`--resume` 仅跑 Reduce 时 token 会显著偏低。完整 ASR 成本需结合云控制台账单。

## 已知限制

- 真实门店环境含背景噪声与多人对话，转写可能存在误差
- 默认 ASR **不区分说话人**（speaker=unknown），顾客/员工判断依赖 Prompt 与上下文
- 9h 全量处理耗时较长，务必使用 `--resume` 断点续跑
- 覆盖率分母由 AI 识别交互事件，口径见 [reference.md](reference.md) v1
- LLM JSON 偶发格式错误时自动 repair（Map / Synthesize 均最多 3 次重试）
- 报告附录中的耗时/成本字段依赖 pipeline 写入 metrics，样例报告可能显示占位符

## 目录结构

```
store-voice-qc/
├── SKILL.md
├── report-template.md
├── reference.md
├── examples/
│   ├── sample_report.md
│   └── sample_report.pdf
├── config/
├── schemas/
├── prompts/
├── scripts/
├── tests/
├── docs/
├── requirements.txt
└── README.md
```

## 乙方提交自检（Phase6-2）

打包或提交 Git 前运行：

```powershell
python scripts/09_preflight_submission.py
python scripts/09_preflight_submission.py --zip-path store-voice-qc-skill-20260606.zip
```

> **注意：** 若 zip 输出路径在 Skill 目录内，旧版会把 zip 自身递归打进包（体积暴涨、看似卡死）。已修复。
> 打包时请先 **Ctrl+C** 结束旧进程，或输出到上级目录：`--zip-path ..\\..\\store-voice-qc-skill.zip`

检查项：

| 检查 | 说明 |
|------|------|
| 目录齐全 | SKILL.md、schemas、prompts、scripts、tests、样例报告等 |
| 无密钥泄露 | 扫描可提交文件中的 `sk-` / Bearer 等模式 |
| .env 不入包 | 本地 `.env` 可保留，zip 自动排除 |
| 排除运行时 | `workspace/`、`output/`、`recordings/` 不入包 |

**禁止入包：** `.env`、`recordings/*.mp3`、`workspace/`、`output/`

## 提交清单（take-home §五）

- [x] SKILL.md + report-template.md
- [x] 样例报告 `examples/sample_report.md` + `examples/sample_report.pdf`
- [x] 本 README + [docs/technical-architecture.md](docs/technical-architecture.md)
- [x] `config/.env.example`（无真实密钥）
- [x] pytest 覆盖率 ≥85%（`pytest tests/ --cov=scripts --cov-fail-under=85`）
- [x] 无密钥泄露（`python scripts/09_preflight_submission.py`）
