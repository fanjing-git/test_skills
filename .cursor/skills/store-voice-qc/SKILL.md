---
name: store-voice-qc
description: >-
  处理门店营业录音，转写并生成含 6 项质检内容的每日门店质检报告。
  在用户提到门店录音、语音质检、吧台质检报告、take-home 录音分析时使用。
---

# 门店语音质检 Skill

## 工作流

音频 → 转写 → 6 项分析 → 按模板出报告 →（可选）PDF

### 运行 Checklist（演示/验收）

```
- [ ] 确认 2 个 MP3 已下载至 recordings/ 且文件名未改
- [ ] 复制 config/.env.example → .env 并配置 API Key
- [ ] conda activate langchain-learn
- [ ] python scripts/run_pipeline.py --input-dir ../../recordings
- [ ] python scripts/06_validate_report.py output/report.md
- [ ] （可选）python scripts/07_export_pdf.py
- [ ] 同批录音再跑 1 次，diff 两次 report.md 的 heading 结构
```

### 流水线步骤

| 步骤 | 脚本 | 说明 |
|------|------|------|
| 1 | `01_ingest.py` | 校验 MP3、提取 meta |
| 2 | `02_transcribe.py` | 分段 ASR（600s 片、30s overlap） |
| 3 | `03_merge_transcripts.py` | 合并转写、去重 |
| 4 | `04_analyze_qc.py` | 6 项 Map-Reduce 分析 → report.json |
| 5 | `05_render_report.py` | Jinja2 填模板 → report.md |
| 6 | `06_validate_report.py` | heading 树 diff 校验 |
| 7 | `07_export_pdf.py` | PDF 导出（加分项） |

### 长音频策略

- 分段：10 分钟/片，30 秒 overlap
- 并发：默认 3（`MAX_CONCURRENCY`，上限 8）
- 断点续跑：`python scripts/run_pipeline.py --resume`
- 分析：Map-Reduce，禁止 9h 文本单次塞入 LLM

### 输出稳定性

1. LLM 只产 JSON（`schemas/report.schema.json`）
2. Jinja2 渲染 `report-template.md`
3. `06_validate_report.py` 校验 heading 树一致

### Cursor 加载

Skill 位于项目 `.cursor/skills/store-voice-qc/`，Cursor 自动发现项目级 Skill。

**客户使用说明**见 [docs/user-guide.md](docs/user-guide.md)（环境、`.env` 配置、命令行跑批、验收标准）。

## 开发 Checklist（实现期使用，非甲方验收项）

> 受控 Vibe Coding：每次仅完成 **一项**，完成后停止等待确认。

- [x] **Phase0-1** 目录骨架 + requirements.txt + config/.env.example + README.md
- [x] **Phase1-1** report-template.md（8 个 H2 + 6 项表格 + 空数据占位）
- [x] **Phase1-2** schemas/（report + transcript + analysis）+ tests/test_schemas.py
- [x] **Phase1-3** reference.md（覆盖率口径 v1、话术词表、长音频策略）
- [x] **Phase2-1** scripts/lib/（logger、config、audio_utils）+ 01_ingest.py
- [x] **Phase2-2** scripts/lib/asr_client.py + 02_transcribe.py（Mock 可测）
- [x] **Phase2-3** 03_merge_transcripts.py + tests/test_merge.py
- [x] **Phase2-4** run_pipeline.py（01～03、--resume）+ tests/test_pipeline_resume.py
- [x] **Phase3-1** prompts/（6 section Map + synthesize v1）
- [x] **Phase3-2** scripts/lib/llm_client.py + 04_analyze_qc.py Map-Reduce
- [x] **Phase3-3** tests/test_analyze_reduce.py（顾客/员工情绪分桶）
- [x] **Phase4-1** 05_render_report.py + tests/test_render.py
- [x] **Phase4-2** 06_validate_report.py + tests/test_validate.py
- [x] **Phase4-3** run_pipeline 01～06 端到端 Mock 测试 + examples.md
- [x] **Phase5-1** 07_export_pdf.py（weasyprint）
- [x] **Phase5-2** 真实 2 段 MP3 全量跑通 + examples/sample_report.md
- [x] **Phase5-3** 第 2 次跑通验证 heading 结构一致 + sample_report.pdf（加分）
- [x] **Phase6-1** 完善 README（方案、成本、限制）+ pytest 覆盖率 ≥85%
- [x] **Phase6-2** 乙方提交自检（无密钥、Skill 目录齐全）
- [ ] **Phase-Web-1** `web/backend/` Django+DRF+Celery 骨架，API 编排调用 `run_pipeline.py`
- [ ] **Phase-Web-2** `web/frontend/` Vue3 三页：上传 / 任务进度 / 报告预览+PDF
- [ ] **Phase-Web-3** Web 与 CLI 产出一致；validate 状态一致；Web 挂掉 CLI 仍可验收

## 附加资源

- 技术架构：[docs/technical-architecture.md](docs/technical-architecture.md)
- **开发计划：** [docs/development-plan.md](docs/development-plan.md)
- 报告模板：[report-template.md](report-template.md)（Phase1-1 已完成）
- 口径与词表：[reference.md](reference.md)
- 使用示例：[examples.md](examples.md)
