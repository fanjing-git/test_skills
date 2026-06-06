# store-voice-qc · 客户使用指南

> 本文档面向**甲方 / 评审 / 运维同事**：说明如何在不依赖 Web 前端的情况下，使用本 Agent Skill 处理门店录音并生成质检报告。

---

## 1. 这是什么？

**store-voice-qc** 是一个 **Cursor Agent Skill**，配合一套 Python 命令行脚本，完成：

```
门店录音 (MP3) → 语音转写 → 6 项 AI 质检分析 → 《每日门店质检报告》(Markdown / PDF)
```

| 能力 | 说明 |
|------|------|
| 输入 | 2 段门店营业录音（合计约 9 小时） |
| 输出 | 1 份汇总质检报告（含 6 项必检内容） |
| 稳定性 | 同批录音多次运行，报告**章节结构一致** |
| 使用方式 | **终端命令行** 或 **Cursor Chat 对话**（无需 Web 页面） |

样例报告见：`examples/sample_report.md`、`examples/sample_report.pdf`。

---

## 2. 目录结构（您会拿到什么）

解压 zip 或克隆仓库后，核心目录为：

```
.cursor/skills/store-voice-qc/
├── SKILL.md                 # Agent 工作流说明（Cursor 自动读取）
├── report-template.md       # 报告模板（结构基准）
├── README.md                # 技术说明与成本估算
├── docs/user-guide.md       # 本文档
├── config/
│   ├── .env.example         # 配置模板（复制为 .env 后填写 Key）
│   └── settings.yaml        # 非敏感运行参数
├── scripts/
│   ├── run_pipeline.py      # ★ 一键跑全流程（推荐入口）
│   ├── 01_ingest.py … 07_export_pdf.py
│   ├── 09_preflight_submission.py  # 提交前自检 / 打 zip
│   └── verify_env.py        # 环境检查
├── examples/                # 脱敏样例报告（可提交）
├── recordings/              # ★ 您自行放入 MP3（不入 zip）
└── workspace/、output/      # 运行产物（自动生成）
```

### 2.1 zip 包会包含什么？（约 80 个文件，~0.6 MB）

运行 `python scripts/09_preflight_submission.py --zip-path ...` 后，zip 内路径前缀为 `.cursor/skills/store-voice-qc/`。

| 类别 | 包含 |
|------|------|
| **Skill 核心** | `SKILL.md`、`report-template.md`、`reference.md`、`examples.md`、`README.md` |
| **依赖清单** | **`requirements.txt`**、`environment.yml`、`config/requirements-skill-lock.txt` |
| **配置模板** | `config/.env.example`、`config/settings.yaml`（**不含**真实 `.env`） |
| **脚本** | `scripts/` 全部（含 `run_pipeline.py`、`verify_env.py`） |
| **Prompt / Schema** | `prompts/`、`schemas/` |
| **文档** | `docs/user-guide.md`、`docs/technical-architecture.md` 等 |
| **样例报告** | `examples/sample_report.md`、`examples/sample_report.pdf` |
| **测试** | `tests/`（客户可选跑，用于验收） |

### 2.2 不会打进 zip 的内容

| 排除项 | 原因 |
|--------|------|
| `.env`、`config/.env` | 含 API 密钥 |
| `recordings/*.mp3` | 体积大（~250 MB），客户自行下载 |
| `workspace/` | 转写中间产物，可断点再生 |
| `output/`、`output_run1/` | 本地运行产出 |
| `*.zip` | 避免递归打包 |
| `__pycache__/`、`.pytest_cache/`、`.coverage` | 缓存 |

---

## 3. 依赖：只有 requirements.txt 够吗？

**不够。** `requirements.txt` 是 **Python 包清单**，会随 zip 交付，但客户电脑还需要以下项才能跑通：

| 层级 | 组件 | 是否在 requirements.txt | 说明 |
|------|------|-------------------------|------|
| ① 系统 | **Python 3.12+** | 否 | 必须单独安装 |
| ① 系统 | **ffmpeg** | 否 | 音频切分，需单独安装并加入 PATH |
| ② 原生库 | **pango、cairo** | 否 | PDF 导出用，Windows 推荐 `conda install -c conda-forge pango cairo` |
| ③ Python 包 | **requirements.txt 全部** | 是 | `pip install -r requirements.txt` |
| ④ 配置 | **`.env`** | 否 | 从 `.env.example` 复制并填 ASR/LLM Key |
| ⑤ 数据 | **2 个 MP3** | 否 | 放入 `recordings/`，客户自备 |
| ⑥ 网络 | **ASR / LLM API** | 否 | 需有效 Key 与可访问的 endpoint |

**推荐一键环境（乙方/客户复现）：**

```powershell
conda env create -f environment.yml   # 含 Python + pango/cairo + pip 装 requirements.txt
conda activate langchain-learn
pip install -r requirements.txt         # 若已 create 可跳过
python scripts/verify_env.py            # 必须全部 OK
ffmpeg -version                         # 必须能执行
```

> **「任意命令窗口都能跑」的正确理解：**  
> 先在**任意电脑**完成上述环境安装 → 解压 Skill → 配置 `.env` 和录音 → 在**任意终端**里 `conda activate langchain-learn` 后 `cd` 到 Skill 目录执行命令即可。  
> 不是「不激活虚拟环境、不 cd 目录、双击就能跑」。

---

## 4. 使用前准备

### 4.1 硬件与系统

- **操作系统**：Windows 10/11（本指南以 Windows 为例；macOS/Linux 命令类似）
- **磁盘**：至少预留 **5 GB**（转写中间文件 + 报告）
- **网络**：需访问 ASR / LLM 云端 API

### 4.2 软件依赖

| 组件 | 版本要求 | 用途 |
|------|----------|------|
| Python | 3.12+ | 运行脚本 |
| conda 环境 | `langchain-learn` | 推荐，已含 PDF 依赖 |
| ffmpeg | 任意近期版本 | 音频切分 |
| Cursor（可选） | 近期版本 | 以 Agent Skill 方式对话使用 |

**一键创建环境：**

```powershell
conda env create -f environment.yml
conda activate langchain-learn
cd .cursor\skills\store-voice-qc
python scripts\verify_env.py
ffmpeg -version
python -m weasyprint --info
```

若 `verify_env.py` 全部显示 `OK`，环境就绪。

### 4.3 录音文件

从 take-home 提供的 OSS 链接下载 **2 个 MP3**，放入项目根目录：

```
E:\test_skills\recordings\
├── 375d87bf720c_20251231173958.mp3    （约 5 小时，17:39:58 起）
└── eaa51edcd698_20251231224000.mp3    （约 4 小时，22:40 起）
```

**重要：**

- 必须保留**原始文件名**，不要改名
- 录音**不要**打进 Skill zip（体积过大，由使用方自备）

---

## 5. 必须配置的内容

### 5.1 创建 `.env`

```powershell
cd .cursor\skills\store-voice-qc
copy config\.env.example .env
notepad .env
```

`.env` 含真实 API Key，**切勿提交 Git 或打入 zip**。

### 5.2 配置项说明

#### ASR（语音转写）

| 变量 | 必填 | 说明 |
|------|:----:|------|
| `ASR_PROVIDER` | 是 | `openai`（Whisper）或 `aliyun` / `dashscope`（百炼） |
| `ASR_API_KEY` | 是 | 对应平台的 API Key |
| `ASR_ENDPOINT` | 是 | 转写 API 地址（见 `.env.example`） |
| `ASR_MODEL` | 是 | 如 `whisper-1` 或 `qwen3-asr-flash` |
| `ASR_LANGUAGE` | 否 | 默认 `zh` |

**方案 A — OpenAI Whisper（生产推荐）**

```env
ASR_PROVIDER=openai
ASR_API_KEY=sk-你的OpenAI密钥
ASR_ENDPOINT=https://api.openai.com/v1/audio/transcriptions
ASR_MODEL=whisper-1
```

**方案 B — 阿里百炼 qwen3-asr-flash（OpenAI 兼容）**

```env
ASR_PROVIDER=aliyun
ASR_API_KEY=你的百炼Key
ASR_ENDPOINT=https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions
ASR_MODEL=qwen3-asr-flash
```

#### LLM（六项质检分析）

| 变量 | 必填 | 说明 |
|------|:----:|------|
| `LLM_PROVIDER` | 是 | 填 `openai`（兼容 OpenAI 协议即可） |
| `LLM_API_KEY` | 是 | LLM API Key |
| `LLM_MODEL_PRIMARY` | 是 | 主模型，如 `deepseek-chat`、`gpt-4o-mini` |
| `LLM_MODEL_FALLBACK` | 否 | 失败降级模型（可与主模型相同） |
| `LLM_ENDPOINT` | 是 | Chat Completions 地址 |

**DeepSeek 示例：**

```env
LLM_PROVIDER=openai
LLM_API_KEY=sk-你的DeepSeek密钥
LLM_MODEL_PRIMARY=deepseek-chat
LLM_MODEL_FALLBACK=deepseek-chat
LLM_ENDPOINT=https://api.deepseek.com/v1/chat/completions
```

#### 流水线参数（一般无需改）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `CHUNK_DURATION_SEC` | `600` | 每片 10 分钟（需求固定，勿改） |
| `CHUNK_OVERLAP_SEC` | `30` | 片间重叠 30 秒 |
| `MAX_CONCURRENCY` | `3` | 并发数，可设 1～8 |
| `BUSINESS_DATE` | `2026-05-28` | 报告营业日 |
| `INPUT_DIR` | `../../../recordings` | 默认录音目录 |
| `WORKSPACE_DIR` | `workspace` | 中间产物 |
| `OUTPUT_DIR` | `output` | 最终报告 |

---

## 6. 如何使用（两种方式）

### 方式一：命令行（推荐，最稳定）

适合验收演示、批量跑批、长时间任务。

```powershell
conda activate langchain-learn
cd E:\test_skills\.cursor\skills\store-voice-qc

# 全量跑通（约 2～4 小时，视网络与 API 速度）
python scripts/run_pipeline.py --input-dir E:\test_skills\recordings

# 校验报告结构
python scripts/06_validate_report.py output/report.md

# 可选：PDF + 脱敏样例
python scripts/07_export_pdf.py output/report.md --pdf-path examples/sample_report.pdf
python scripts/08_copy_sample_report.py output/report.md
```

**产出位置：**

| 文件 | 说明 |
|------|------|
| `output/report.md` | 主报告（Markdown） |
| `output/validate_result.json` | 结构校验结果，应含 `"valid": true` |
| `examples/sample_report.pdf` | PDF 报告（加分项） |

### 方式二：Cursor Agent 对话

1. 用 Cursor 打开包含 `.cursor/skills/store-voice-qc/` 的项目根目录（如 `E:\test_skills`）
2. 在 Chat 中描述需求，例如：
   - 「用 store-voice-qc 处理 recordings 里的两段门店录音，生成质检报告」
   - 「跑门店语音质检 pipeline 并校验报告结构」
3. Agent 会读取 `SKILL.md`，在终端执行上述脚本

> Agent 方式依赖模型理解指令；**正式验收建议以命令行为准**。

---

## 7. 流水线步骤一览

`run_pipeline.py` 依次执行：

| 步骤 | 脚本 | 做什么 |
|:----:|------|--------|
| 01 | `01_ingest.py` | 校验 MP3、提取时长与 meta |
| 02 | `02_transcribe.py` | 分段 ASR 转写 |
| 03 | `03_merge_transcripts.py` | 合并转写、去重 |
| 04 | `04_analyze_qc.py` | 6 项 Map-Reduce 分析 |
| 05 | `05_render_report.py` | 按模板渲染 Markdown |
| 06 | `06_validate_report.py` | 校验 heading 结构与模板一致 |

---

## 8. 中断与续跑

全量约 9 小时音频，耗时长，支持断点续跑。

```powershell
# 跳过已完成的转写 chunk，从断点继续
python scripts/run_pipeline.py --input-dir E:\test_skills\recordings --resume

# 仅从某步开始（例如转写已完成，只重跑分析）
python scripts/run_pipeline.py --input-dir E:\test_skills\recordings --from-step 04 --resume
```

**中断无响应时（Ctrl+C 无效）：**

```powershell
Get-Process python | Stop-Process -Force
```

然后加 `--resume` 重新执行即可。

---

## 9. 快速试跑（不产生 API 费用）

首次验证环境、CI 或演示结构时，可用 Mock 模式：

```powershell
python scripts/run_pipeline.py `
  --input-dir E:\test_skills\recordings `
  --mock `
  --max-chunks 1
```

Mock 会跳过真实 ASR/LLM 调用，快速生成一份结构正确的示例报告。

---

## 10. 报告验收标准

对照 take-home 要求，验收时确认：

- [ ] **6 项质检内容**均有章节（无数据时显示「本期无检出」）
- [ ] 第 2、3 项（顾客 / 员工负面情绪）**分开列出**
- [ ] 证据含 **文件名 + 时间段 + 原文摘录**
- [ ] `output/report.md` 与 `report-template.md` **章节结构一致**
- [ ] 同批录音跑 2 次，heading 结构不漂移：

```powershell
python scripts/06_validate_report.py output/report.md --baseline output_run1/report.md
```

应看到 `heading_stable: true`。

- [ ] 报告标注 `processing_scope: full`（全量处理）

---

## 11. 常见问题

**Q：没有 Web 界面怎么用？**  
A：本交付物是 **Skill + 命令行**，不需要前端。终端跑 `run_pipeline.py` 即可；或在 Cursor 里对话让 Agent 代跑。

**Q：PDF 在编辑器里打不开？**  
A：PDF 是二进制文件，请用系统 PDF 阅读器打开；编辑器内请查看 `sample_report.md`。

**Q：转写太慢 / 中断了怎么办？**  
A：使用 `--resume`；中间结果在 `workspace/chunks/`，不必重头开始。

**Q：需要改分段时长吗？**  
A：`CHUNK_DURATION_SEC=600` 为需求固定值，请勿修改。

**Q：Key 存在哪？**  
A：仅写在 Skill 目录下的 `.env`，不要提交仓库。打包前可运行：

```powershell
python scripts/09_preflight_submission.py
```

**Q：zip 打包卡住？**  
A：先 `Stop-Process -Name python -Force`，再打包；建议输出到上级目录：

```powershell
python scripts/09_preflight_submission.py --zip-path ..\..\store-voice-qc-skill.zip
```

---

## 12. 成本与耗时（参考）

| 项目 | 参考值 |
|------|--------|
| 音频总量 | ~542 分钟，58 个分段 |
| 全流水线耗时 | 约 2～4 小时（并发 3） |
| LLM 调用 | 约 348 次 Map + 1 次汇总 / 每轮全量分析 |
| 费用 | 取决于所选 ASR/LLM 单价，详见 `README.md` |

---

## 13. 获取帮助

| 文档 | 内容 |
|------|------|
| [README.md](../README.md) | 环境安装、成本、限制 |
| [SKILL.md](../SKILL.md) | Agent 工作流与 Checklist |
| [reference.md](../reference.md) | 覆盖率口径、话术词表 |
| [examples.md](../examples.md) | 命令示例与断点续跑 |
| [technical-architecture.md](technical-architecture.md) | 技术方案说明 |

---

**最短上手路径：**

```powershell
conda activate langchain-learn
cd .cursor\skills\store-voice-qc
copy config\.env.example .env          # 填 Key
python scripts\verify_env.py           # 环境 OK
python scripts\run_pipeline.py --input-dir ..\..\..\recordings --resume
python scripts\06_validate_report.py output\report.md
start examples\sample_report.pdf       # 查看 PDF
```
