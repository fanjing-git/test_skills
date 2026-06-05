# 门店语音质检 Agent Skill · 技术架构说明

> **版本：** v1.0.0  
> **业务锚点：** [`take-home.md`](../../../../take-home.md)（甲方需求，最高优先级）  
> **定位：** 乙方技术方案说明，用于 walkthrough 与自研对齐；**非甲方单独要求的文件名**，随 Skill 目录一并提交。

---

## §1 目标与范围

### 1.1 业务目标（对应 take-home §一）

连锁网咖/吧台门店营业时段录音（顾客与员工对话）需自动整理为 **《每日门店质检报告》**，供督导巡店、培训与活动复盘。

### 1.2 本次交付范围（对应 take-home §一、§三）

| 项 | 要求 |
|----|------|
| 输入 | 2 段门店现场 MP3（2026-05-28 相邻班次，合计约 9h02m） |
| 输出 | **至少 1 份**汇总报告，覆盖 **6 项质检内容** |
| 模板 | 自备 `report-template.md`，每次生成结构一致 |
| 加分 | PDF 导出 |
| 核心交付 | **可被 Agent 复用的 Skill 目录**（非纯脚本仓库） |

### 1.3 六项质检内容（对应 take-home §三）

1. 进/出门店问好 · 覆盖率  
2. 顾客负面情绪 · 问题汇总与改进方案  
3. 员工负面情绪 · 问题汇总与改进方案（与第 2 项分列）  
4. 顾客需求汇总  
5. 吧台 · 新客活动介绍 · 覆盖率  
6. 员工礼貌用语 · 主动问好 · 覆盖率  

### 1.4 非目标

- 多门店 SaaS 平台、复杂权限体系  
- 与 take-home 无关的通用 BI 系统  
- Web 平台 **不是甲方必交项**（见 §10，仅作兼容自测）

---

## §2 总体架构

### 2.1 架构原则

- **take-home 优先：** 所有设计可追溯到甲方条款  
- **Skill 为主：** Agent 可加载、CLI 可独立跑通  
- **Web 兼容：** 同一 pipeline 的可视化壳，用于自测与演示  

### 2.2 架构图

```mermaid
flowchart TB
    subgraph clientAccept [甲方验收]
        TH["take-home.md"]
        SkillDir[".cursor/skills/store-voice-qc/"]
        RT["report-template.md"]
        Sample["examples/sample_report"]
    end

    subgraph engine [核心引擎 Python]
        Pipeline["scripts/run_pipeline.py"]
        S1["01 ingest"]
        S2["02 transcribe"]
        S3["03 merge"]
        S4["04 analyze 6项"]
        S5["05 render"]
        S6["06 validate"]
        S7["07 pdf"]
    end

    subgraph selfTest [兼容 Web 自测 非必交]
        Vue["Vue3 页面"]
        Django["Django DRF API"]
        Celery["Celery Worker"]
    end

    TH --> SkillDir
    SkillDir --> RT
    SkillDir --> Pipeline
    Pipeline --> S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7
    SkillDir --> Sample
    Vue --> Django --> Celery
    Celery -->|"subprocess 调用"| Pipeline
```

### 2.3 指定录音（对应 take-home §二）

| 文件名 | 时长（约） | 2026-05-28 开始时刻 |
|--------|------------|---------------------|
| `375d87bf720c_20251231173958.mp3` | 5 小时 | 17:39:58 |
| `eaa51edcd698_20251231224000.mp3` | 4h02m | 22:40:00 |

文件名须保留原始名，便于报告标注「录音出处」。

---

## §3 技术选型

### 3.1 核心引擎（甲方相关 · 对应 take-home §七）

| 类别 | 选型 | 说明 |
|------|------|------|
| 语言 | Python 3.12+ | take-home 允许任意 ASR/LLM |
| 环境 | conda `langchain-learn` | 统一依赖管理 |
| ASR | OpenAI Whisper API（默认） | `reference.md` 可切换阿里云 |
| LLM | GPT-4o-mini / 通义 qwen-plus + fallback | Map-Reduce 六项分析 |
| 音频切分 | ffmpeg | 600s/片，30s overlap |
| 结构化 | Pydantic v2 + JSON Schema | 输出稳定性 |
| 报告渲染 | Jinja2 + report-template.md | LLM 禁止直接写 Markdown |
| PDF | weasyprint | 加分项 |
| HTTP（ASR/LLM） | httpx + tenacity | 重试与降级 |
| 测试 | pytest + pytest-cov | Mock 外部 API |

### 3.2 兼容 Web 测试平台（自测用 · 非甲方交付）

| 类别 | 选型 | MVP 范围 |
|------|------|----------|
| 后端 | Django 5.x + DRF | 上传、任务、报告、validate API |
| 异步 | Celery + Redis | 9h 长任务不阻塞 HTTP |
| 数据库 | SQLite（开发）/ PostgreSQL（可选） | 任务状态、report_json |
| 前端 | Vue 3 + Vite + Element Plus | 上传 / 进度 / 报告 3 页 |
| 文件 | 本地 media/ | 与 Skill recordings 共用 |

**Web 不做：** 多租户、复杂 RBAC、脱离 take-home 的门店 ERP 功能。

---

## §4 Skill 目录与职责

### 4.1 目录结构（对应 take-home §五）

```
.cursor/skills/store-voice-qc/
├── SKILL.md                      # Agent 工作流（必需）
├── report-template.md            # 报告模板（必需）
├── reference.md                  # 覆盖率口径、话术词表
├── examples.md                   # 使用示例
├── docs/
│   └── technical-architecture.md # 本文档
├── schemas/                      # JSON Schema
├── prompts/                      # 版本化 LLM Prompt
├── config/.env.example
├── scripts/
│   ├── lib/
│   ├── 01_ingest.py … 07_export_pdf.py
│   └── run_pipeline.py
├── tests/fixtures/
├── requirements.txt
└── README.md                     # 方案、成本、Key 配置
```

### 4.2 各文件职责

| 文件 | take-home 要求 | 职责 |
|------|----------------|------|
| SKILL.md | 必需 | frontmatter、工作流、长音频、稳定性 |
| report-template.md | 必需 | 6 项章节、表格字段、空数据约定 |
| scripts/ | 可选 | 转写、分析、PDF、校验 |
| README.md | 提交清单 | 依赖、成本、耗时、限制 |

---

## §5 数据处理流水线

### 5.1 工作流（对应 take-home SKILL.md 要求）

**音频 → 转写 → 6 项分析 → 按模板出报告 →（可选）PDF**

### 5.2 七步脚本

| 步骤 | 脚本 | 输入 | 输出 |
|------|------|------|------|
| 1 | `01_ingest.py` | 2 个 MP3 | `workspace/meta/*.json` |
| 2 | `02_transcribe.py` | meta + MP3 | `workspace/chunks/**/*.json` |
| 3 | `03_merge_transcripts.py` | chunks | `workspace/transcripts/merged.jsonl` |
| 4 | `04_analyze_qc.py` | merged.jsonl | `workspace/analysis/report.json` |
| 5 | `05_render_report.py` | report.json + 模板 | `output/report.md` |
| 6 | `06_validate_report.py` | report.md + 模板 | `output/validate_result.json` |
| 7 | `07_export_pdf.py` | report.md | `output/report.pdf` |

**Exit Code：** 0=成功；1=校验失败；2=环境/配置缺失。

### 5.3 中间产物

- 全部落盘于 `workspace/`，支持 `--from-step` / `--resume` 断点续跑  
- LLM **只输出 JSON**；Markdown 由步骤 5 模板引擎生成  

---

## §6 长音频策略

### 6.1 问题规模（对应 take-home §二说明）

- 合计约 **9h02m**，单段最长 **5h**  
- 须考虑分段转写、并发与成本控制  

### 6.2 分段与并发

| 参数 | 默认值 | 说明 |
|------|--------|------|
| CHUNK_DURATION_SEC | 600 | 10 分钟/片 |
| CHUNK_OVERLAP_SEC | 30 | 边界话术不丢失 |
| MAX_CONCURRENCY | 3 | 上限 8，防 API 限流 |

预计 chunk 数约 **110**（含 overlap）。

### 6.3 成本控制

1. **ASR 全量：** 证据链基础（采样须在报告标注 `processing_scope`）  
2. **分析 Map-Reduce：** 按 chunk 并行提取 → 全局聚合，禁止 9h 单次 prompt  
3. **单次 prompt 上限：** 12000 tokens  
4. **计量：** `workspace/metrics/cost.json`  

### 6.4 断点续跑

```bash
conda activate langchain-learn
python scripts/run_pipeline.py --input-dir ../../recordings --resume
python scripts/run_pipeline.py --from-step 04
```

---

## §7 六项质检设计

### 7.1 分析架构：Map-Reduce

```mermaid
flowchart LR
    Chunks["merged.jsonl chunks"]
    Map["Map: 每 chunk × 6 section"]
    Partials["partials/*.json"]
    Reduce["Reduce: 聚合去重计数"]
    Synth["Synthesize: 改进方案"]
    ReportJSON["report.json"]

    Chunks --> Map --> Partials --> Reduce --> Synth --> ReportJSON
```

### 7.2 Section 键名（禁止合并/省略）

| Key | take-home 对应 |
|-----|----------------|
| section_1_greeting | §三.1 进出门问好 |
| section_2_customer_negative | §三.2 顾客负面情绪 |
| section_3_staff_negative | §三.3 员工负面情绪 |
| section_4_customer_needs | §三.4 顾客需求 |
| section_5_new_customer_promo | §三.5 新客活动 |
| section_6_staff_politeness | §三.6 礼貌用语 |

### 7.3 证据链（对应 take-home §4.2）

每条结论必含：

- `source_file`：原始 MP3 文件名  
- `time_range`：如 `18:02:10-18:02:25`  
- `quote`：转写原文摘录  
- `confidence`：0～1  

**禁止虚构；** 结论须能在 `merged.jsonl` 中找到时间重叠 segment。

### 7.4 第 2/3 项分离（P0）

- 顾客不满 → `section_2_customer_negative`  
- 员工消极 → `section_3_staff_negative`  
- **禁止混写同一字段或同一表格**

### 7.5 覆盖率口径（reference.md v1）

| 质检项 | 分母 | 分子 |
|--------|------|------|
| 进/出门问好 | 识别到的进店/离店交互数 | 含问候/送别话术数 |
| 新客活动 | 新客/首次到店相关交互数 | 含活动介绍数 |
| 礼貌用语 | 员工服务交互轮次 | 含礼貌用语轮次 |

口径全文写入报告；变更须 bump `coverage_definition_version`。

---

## §8 报告模板与稳定性

### 8.1 模板要求（对应 take-home §4.1）

- 自备 `report-template.md`，覆盖 6 项  
- 禁止随意改章节名、顺序、合并或删除空章节  
- 无数据时按模板填「本期无检出」或「无」  

### 8.2 H2 标题锁定（验收基准）

1. `## 报告概览`  
2. `## 进 / 出门店问好 · 覆盖率`  
3. `## 顾客负面情绪 · 问题汇总与改进方案`  
4. `## 员工负面情绪 · 问题汇总与改进方案`  
5. `## 顾客需求汇总`  
6. `## 吧台 · 新客活动介绍 · 覆盖率`  
7. `## 员工礼貌用语 · 主动问好 · 覆盖率`  
8. `## 附录`  

### 8.3 三层稳定性（对应 take-home §4.2）

```mermaid
flowchart LR
    LLM["LLM 产 JSON"]
    Schema["Pydantic/Schema 校验"]
    Render["Jinja2 填模板"]
    Validate["06_validate heading diff"]
    MD["report.md"]

    LLM --> Schema --> Render --> Validate --> MD
```

1. **Schema 约束：** `schemas/report.schema.json` + Pydantic，缺字段补默认  
2. **模板渲染：** 禁止 LLM 直接写 Markdown  
3. **Diff 校验：** heading 树与模板字面量一致；失败 exit 1  

### 8.4 多次运行（对应 take-home §4.2、§五.4）

同一份录音跑 **2 次**：内容可不同，**heading 结构必须一致**。

---

## §9 PDF 导出

### 9.1 流程（对应 take-home §4.3 加分项）

`report.md` → HTML → PDF（weasyprint）

### 9.2 要求

- 含全部 6 项内容  
- PDF 失败不阻断 Markdown 主流程；写 `output/pdf_error.log`  

---

## §10 兼容 Web 测试平台

> **重要：** 本节为乙方 **自测与 walkthrough 辅助**，**不是 take-home 甲方必交项**。  
> 甲方验收仍以 Skill 目录 + 样例报告为准（take-home §五）。

### 10.1 为什么需要 Web

| 自测需求 | CLI 可做 | Web 增值 |
|----------|----------|----------|
| 2 段 MP3 跑通 | 是 | 上传界面更直观 |
| 9h 任务进度 | 查日志 | 步骤进度条 |
| 6 项报告查看 | 读 MD | Tab 分项展示 |
| 结构 drift 验证 | 手动 diff | 一键对比两次 heading |
| walkthrough 演示 | 终端 | 浏览器演示 |

### 10.2 最小功能

| 页面 | 功能 | 对应 take-home |
|------|------|----------------|
| 上传页 | 上传 2 个 MP3 | §二 |
| 任务页 | 7 步进度、状态、日志 | §五 工作流 |
| 报告页 | 6 Tab + MD 预览 + PDF 下载 + validate 状态 | §三、§4.3 |
| 再跑一次 | 创建第 2 次任务，对比 heading | §五.4 |

### 10.3 调用关系

```mermaid
sequenceDiagram
    participant Vue as Vue3
    participant API as Django_DRF
    participant Worker as Celery
    participant Pipe as Skill_run_pipeline

    Vue->>API: POST /api/recordings/
    Vue->>API: POST /api/qc-jobs/
    API->>Worker: enqueue pipeline
    Worker->>Pipe: run_pipeline.py --workspace job_id
    Pipe-->>Worker: report.md validate OK
    Worker-->>API: status completed
    Vue->>API: GET /api/reports/id/
```

**原则：** Web **不重复实现**分析逻辑；仅编排调用 Skill `scripts/run_pipeline.py`。Skill scripts **无 Django 依赖**，Web 挂掉仍可 CLI 验收。

### 10.4 目录位置

```
test_skills/
├── .cursor/skills/store-voice-qc/   # 甲方主包
├── web/
│   ├── backend/                     # Django + Celery
│   └── frontend/                    # Vue3
└── examples/
```

zip 提交甲方时以 **Skill 目录为主**；Web 可作为 Git 附加或 walkthrough 本地演示。

### 10.5 开发优先级

- **P0：** Skill pipeline 跑通（Phase0～Phase6）  
- **P2：** Web 平台（Phase-Web）— Skill 全链路通过后再启动  

---

## §11 自测与验收清单

### 11.1 甲方演示（take-home §五）

- [ ] 说明如何在 Cursor 加载 Skill  
- [ ] 2 个 take-home MP3 完整跑通  
- [ ] 产出 ≥1 份与 `report-template.md` 结构一致的报告  
- [ ] （加分）PDF 含 6 项  
- [ ] （建议）同批录音再跑 1 次，heading 结构无漂移  

### 11.2 提交清单（take-home §五）

- [ ] `SKILL.md` + `report-template.md`  
- [ ] 样例报告（+ PDF）  
- [ ] 依赖与 API Key 配置说明（无真实密钥）  
- [ ] 方案思路、耗时、已知限制（README + 本文档）  

### 11.3 Web 自测清单（乙方内部）

- [ ] Web 触发任务与 CLI 产出 report.json 一致  
- [ ] validate 通过状态与 CLI 一致  
- [ ] Web 不可用时 CLI 仍可独立验收  

---

## §12 成本、耗时与已知限制

### 12.1 估算（对应 take-home §七 鼓励记录）

| 指标 | 估算 |
|------|------|
| 音频总量 | ~542 分钟 |
| ASR chunk | ~110 次 |
| LLM Map | ~660 次（110×6） |
| ASR 成本 | $3～$8（Whisper 量级） |
| LLM 成本 | $2～$10（4o-mini 量级） |
| Wall time | 2～6h（并发 3） |

### 12.2 已知限制

| 限制 | 缓解 |
|------|------|
| 背景噪声、多人对话 | 分段 ASR + confidence 标注 |
| 说话人未分离 | Prompt 上下文推断 |
| OSS 链接 7 天过期 | 演示前重新下载 |
| 9h 全量耗时 | 断点续跑 + Celery（Web） |

### 12.3 采样说明（take-home FAQ）

若未全量处理，报告 `meta.processing_scope` 须标注 `sampled` 及覆盖范围；逻辑可复现。

---

*本文档随 Skill 迭代更新；业务冲突时以 take-home.md 为准。*
