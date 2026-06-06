# store-voice-qc 使用示例

## 环境准备

```powershell
conda activate langchain-learn
cd E:\test_skills\.cursor\skills\store-voice-qc

# 确认 Python 来自 langchain-learn 环境
python -c "import sys; print(sys.executable)"

# 复制并配置 API Key（真实 ASR/LLM 时需要）
copy config\.env.example .env
```

录音文件应放在项目根目录 `recordings/`（或任意 `--input-dir` 路径），且包含以下两个 MP3：

- `375d87bf720c_20251231173958.mp3`
- `eaa51edcd698_20251231224000.mp3`

## Mock 端到端（推荐首次验收）

不产生 API 计费，适合 CI 与本地快速验证：

```powershell
python scripts/run_pipeline.py `
  --input-dir E:\test_skills\recordings `
  --mock `
  --max-chunks 1
```

预期产出：

| 路径 | 说明 |
|------|------|
| `workspace/meta/*.json` | 录音元数据 |
| `workspace/chunks/**/*.json` | 分段转写结果 |
| `workspace/transcripts/merged.jsonl` | 合并转写 |
| `workspace/analysis/report.json` | 6 项质检 JSON |
| `output/report.md` | 渲染后的 Markdown 报告 |
| `output/validate_result.json` | 校验结果（`valid: true`） |

单独校验报告（pipeline 已含 step 06，也可手动执行）：

```powershell
python scripts/06_validate_report.py output/report.md
Get-Content output\validate_result.json -Encoding utf8
```

## 真实 API 全量运行（Phase5-2 验收）

配置 `.env` 中的 ASR / LLM Key 后（`copy config\.env.example .env`）：

```powershell
conda activate langchain-learn
cd E:\test_skills\.cursor\skills\store-voice-qc

# 全量 9h（约 2～6 小时，支持断点续跑）
python scripts/run_pipeline.py --input-dir E:\test_skills\recordings --resume

# 验收
python scripts/06_validate_report.py output/report.md
python scripts/08_copy_sample_report.py output/report.md
python scripts/07_export_pdf.py output/report.md   # 可选
```

预期：`processing_scope=full`，`validate_result.json` 中 `valid: true`，
`examples/sample_report.md` 已生成（脱敏副本，可提交 Git）。

长音频（约 9h）建议：

- 保持默认 10 分钟分片 + 30 秒 overlap
- 断点续跑：`--resume`（跳过已转写 chunk）
- 从指定步骤恢复：`--from-step 04`

```powershell
# 转写中断后，从合并步骤继续
python scripts/run_pipeline.py `
  --input-dir E:\test_skills\recordings `
  --from-step 03 `
  --resume
```

## 分步执行

| 步骤 | 命令 |
|------|------|
| 01 入库 | `python scripts/01_ingest.py --input-dir E:\test_skills\recordings` |
| 02 转写 | `python scripts/02_transcribe.py --input-dir E:\test_skills\recordings --mock` |
| 03 合并 | `python scripts/03_merge_transcripts.py` |
| 04 分析 | `python scripts/04_analyze_qc.py --mock` |
| 05 渲染 | `python scripts/05_render_report.py` |
| 06 校验 | `python scripts/06_validate_report.py output/report.md` |

## 自定义工作区与输出目录

```powershell
python scripts/run_pipeline.py `
  --input-dir E:\test_skills\recordings `
  --workspace-dir E:\tmp\svqc_workspace `
  --output-dir E:\tmp\svqc_output `
  --mock `
  --max-chunks 1
```

## 运行测试

```powershell
pytest tests/ -v
```

## PDF 导出（加分项，可选）

**依赖均在 `conda activate langchain-learn` 内安装：**

```powershell
conda activate langchain-learn
conda install -c conda-forge pango cairo -y
pip install -r requirements.txt
python -m weasyprint --info
```

或使用 `environment.yml` 一键创建环境（见 README）。

```powershell
python scripts/07_export_pdf.py output/report.md
```

- 成功：生成 `output/report.pdf`
- 失败：**不修改** `report.md`，错误写入 `output/pdf_error.log`，脚本 exit 1

## 在 Cursor 中加载 Skill

Skill 位于项目 `.cursor/skills/store-voice-qc/`，Cursor 会自动发现项目级 Skill。

在 Chat 中可提及「门店录音」「语音质检」「吧台质检报告」等关键词触发本 Skill。

验收 Checklist 见 [SKILL.md](SKILL.md) 中的「运行 Checklist（演示/验收）」。
