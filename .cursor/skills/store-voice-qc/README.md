# store-voice-qc · 门店语音质检 Agent Skill

基于 [take-home.md](../../../take-home.md) 要求，处理 2 段门店营业录音，生成含 **6 项质检内容** 的《每日门店质检报告》。

## 文档

| 文档 | 说明 |
|------|------|
| [SKILL.md](SKILL.md) | Agent 工作流与开发 Checklist |
| [docs/technical-architecture.md](docs/technical-architecture.md) | 技术架构说明 |
| [docs/development-plan.md](docs/development-plan.md) | 详细开发计划 |

## 环境要求

- Python 3.12+
- conda 环境 **`langchain-learn`**
- **ffmpeg**（音频切分，需单独安装并加入 PATH）

```bash
conda activate langchain-learn
cd .cursor/skills/store-voice-qc
pip install -r requirements.txt
ffmpeg -version   # 确认已安装
```

## 配置 API Key

```bash
cp config/.env.example .env
# 编辑 .env，填入 ASR_API_KEY、LLM_API_KEY（勿提交 .env）
```

## 录音文件

将 take-home 指定的 2 个 MP3 放入项目根目录 `recordings/`（已 gitignore）：

- `375d87bf720c_20251231173958.mp3`（~5h，17:39:58 起）
- `eaa51edcd698_20251231224000.mp3`（~4h02m，22:40:00 起）

**文件名须保持原始名，禁止改名。**

## 运行流水线（Phase5 完成后可用）

```bash
conda activate langchain-learn
cd .cursor/skills/store-voice-qc
python scripts/run_pipeline.py --input-dir ../../../recordings
python scripts/06_validate_report.py output/report.md
python scripts/07_export_pdf.py   # 可选
```

## Cursor 加载 Skill

Skill 位于 `.cursor/skills/store-voice-qc/`，Cursor 会自动发现项目级 Skill。在 Chat 中提及「门店录音质检」即可触发。

## 方案思路（摘要）

1. **音频 → 转写 → 6 项 Map-Reduce 分析 → Jinja2 填模板 → validate → PDF**
2. LLM 只产 JSON，Markdown 由模板渲染，保证结构稳定
3. 长音频 10 分钟分段 + 30 秒 overlap，支持断点续跑

详见 [docs/technical-architecture.md](docs/technical-architecture.md)。

## 成本与耗时（全量 2 段，估算）

| 项目 | 估算 |
|------|------|
| 音频 | ~542 分钟 |
| ASR 成本 | $3～$8 |
| LLM 成本 | $2～$10 |
| 耗时 | 2～6 小时（并发 3） |

实际数值在 Phase5 全量跑通后写入 `workspace/metrics/cost.json` 并更新本文档。

## 已知限制

- 真实门店环境含背景噪声与多人对话
- 默认 ASR 不区分说话人（speaker=unknown）
- 9h 全量处理耗时较长，支持 `--resume` 断点续跑

## 目录结构

```
store-voice-qc/
├── SKILL.md
├── report-template.md      # Phase1-1
├── reference.md            # Phase1-3
├── config/
├── schemas/
├── prompts/
├── scripts/
├── tests/
├── docs/
├── requirements.txt
└── README.md
```

## 提交清单（take-home §五）

- [ ] SKILL.md + report-template.md
- [ ] 样例报告 examples/sample_report.md（+ PDF）
- [ ] 本 README + 技术架构文档
- [ ] config/.env.example（无真实密钥）
