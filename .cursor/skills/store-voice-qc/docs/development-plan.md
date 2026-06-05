# 门店语音质检 · 详细开发计划

> **版本：** v1.0.0  
> **依据：** [`take-home.md`](../../../../take-home.md) · [`technical-architecture.md`](technical-architecture.md) · [`SKILL.md`](../SKILL.md)  
> **建议工期：** 3～5 个工作日（与 take-home §六 一致）  
> **执行协议：** 每次仅完成一项 `- [ ]` 任务 → 自测 → 停止等待确认

---

## 一、项目目标与验收标准

### 1.1 输入（已下载录音）

| 文件 | 位置建议 | 时长 | 营业日开始时刻 | 大小 |
|------|----------|------|----------------|------|
| `375d87bf720c_20251231173958.mp3` | `recordings/` | ~5h | 2026-05-28 17:39:58 | ~137MB |
| `eaa51edcd698_20251231224000.mp3` | `recordings/` | ~4h02m | 2026-05-28 22:40:00 | ~111MB |

**合计：** ~9h02m · ~248MB · 营业日 **2026-05-28** · 门店编号可从路径推断 **S-61F8**

**注意：**
- 文件名 **禁止改名**（报告须标注录音出处）
- `recordings/` 已 gitignore，勿提交仓库
- 若仅 1 个文件在根目录，请两个都移入 `recordings/`

### 1.2 输出（甲方验收）

| 交付物 | 路径 | take-home 对应 |
|--------|------|----------------|
| Agent Skill 目录 | `.cursor/skills/store-voice-qc/` | §五 |
| 报告模板 | `report-template.md` | §4.1 |
| 汇总报告 Markdown | `output/report.md` → 脱敏 `examples/sample_report.md` | §三 |
| PDF（加分） | `examples/sample_report.pdf` | §4.3 |
| README | 方案、Key 配置、成本、耗时、限制 | §五 提交清单 |
| 技术架构说明 | `docs/technical-architecture.md` | walkthrough |
| **本开发计划** | `docs/development-plan.md` | 内部管理 |

### 1.3 必须满足的 6 项质检（汇总 1 份报告）

1. 进/出门问好 · 覆盖率  
2. 顾客负面情绪 · 问题与改进（独立章节）  
3. 员工负面情绪 · 问题与改进（**不得与第 2 项混写**）  
4. 顾客需求汇总  
5. 吧台新客活动介绍 · 覆盖率  
6. 员工礼貌用语 · 主动问好 · 覆盖率  

### 1.4 稳定性与演示（必达）

- [ ] 同批 2 段录音 **跑 2 次**，第 2 次 **heading 结构** 与第 1 次一致  
- [ ] `06_validate_report.py` 通过  
- [ ] 每条结论有 `source_file + time_range + quote`  
- [ ] Cursor 加载 Skill 可复现工作流  

---

## 二、工期总览（建议 5 天）

```mermaid
gantt
    title 门店语音质检开发计划
    dateFormat YYYY-MM-DD
    section Phase0-1 基座与契约
    环境依赖与目录           :d1a, 2026-06-05, 1d
    模板Schema口径           :d1b, after d1a, 1d
    section Phase2-4 流水线
    ingest与ASR             :d2a, after d1b, 1d
    merge与分析引擎          :d2b, after d2a, 1d
    渲染校验MockE2E         :d3a, after d2b, 1d
    section Phase5-6 真实验收
    9h全量跑通与PDF          :d4a, after d3a, 1d
    第2次稳定性与提交        :d4b, after d4a, 1d
    section Phase-Web 可选
    DjangoVue自测平台        :d5a, after d4b, 2d
```

| 阶段 | 天数 | 里程碑 |
|------|------|--------|
| Phase 0～1 | Day 1 | 契约就绪：模板 + Schema + reference |
| **Phase 0-1** | **已完成** | 目录骨架 + requirements + config + README |
| Phase 2～3 | Day 2～3 | 流水线 Mock 全通 |
| Phase 4 | Day 3 | 端到端 Mock 测试通过 |
| Phase 5 | Day 4 | **2 段真实 MP3 全量出报告** |
| Phase 6 | Day 5 | 第 2 次运行 + 提交包 |
| Phase-Web | Day 6～7（可选） | Web 自测平台 |

---

## 三、环境与前置准备（Day 0，一次性）

### 3.1 系统依赖

```bash
# ffmpeg（音频切分）
ffmpeg -version

# conda 环境
conda activate langchain-learn
# 若不存在：conda create -n langchain-learn python=3.12 -y
```

### 3.2 录音就位

```bash
mkdir -p recordings
# 将两个 MP3 放入 recordings/，确认文件名完全一致：
#   375d87bf720c_20251231173958.mp3
#   eaa51edcd698_20251231224000.mp3
```

### 3.3 API Key（演示前配置，勿提交）

| 变量 | 用途 |
|------|------|
| `ASR_API_KEY` | Whisper 转写 ~542 分钟 |
| `LLM_API_KEY` | 6 项 Map-Reduce 分析 |
| `LLM_MODEL_PRIMARY` / `LLM_MODEL_FALLBACK` | 主模型 + 降级 |

### 3.4 成本预估（全量跑 2 段）

| 项目 | 估算 |
|------|------|
| ASR | $3～$8 |
| LLM | $2～$10 |
| Wall time | 2～6h（并发 3） |
| Chunk 数 | ~110 |

---

## 四、分阶段详细任务

---

### Phase 0：工程基座（Day 1 上午）

#### Task 0-1：目录骨架与依赖
**目标：** Skill 目录可安装、可运行 `--help`

| 子项 | 产出 | 验收 |
|------|------|------|
| 补全目录树 | schemas/, prompts/, scripts/lib/, tests/fixtures/, config/ | 与 technical-architecture §4 一致 |
| requirements.txt | pin 版本：pydantic, jinja2, httpx, tenacity, pytest… | `pip install -r` 成功 |
| config/.env.example | 全部必填变量 | 无真实 Key |
| config/settings.yaml | chunk 时长、并发默认值 | 600/30/3 |
| README.md 骨架 | 加载 Skill、conda、ffmpeg、链到 docs/ | 可读 |

**DoD：** `conda activate langchain-learn && pip install -r requirements.txt` 无报错

---

#### Task 0-2：录音 ingest 准备
**目标：** 确认 2 个 MP3 可被 pipeline 识别

| 子项 | 说明 |
|------|------|
| 移动录音 | 根目录 MP3 → `recordings/` |
| 元数据预期 | business_date=2026-05-28；shift_start 17:39:58 / 22:40:00 |
| gitignore | 确认 recordings/ 不入库 |

**DoD：** 两文件存在且 sha256 可计算（01_ingest 实现后验证）

---

### Phase 1：契约与模板（Day 1 下午～Day 2 上午）

> **原则：** 先锁定输出契约，再写分析代码（避免报告结构漂移）

#### Task 1-1：report-template.md
**take-home：** §4.1 · §三（6 项）

| 要求 | 细节 |
|------|------|
| H2 共 8 个 | 概览 + 6 项 + 附录（标题字面量锁定） |
| 每项含表格 | 覆盖率/问题列表/证据摘录等字段 |
| 空数据 | 统一「本期无检出」 |
| 录音出处 | 表格列含 `source_file`、`time_range`、`quote` |

**DoD：** 人工审查 6 项章节齐全；与 rules §5 H2 列表一致

---

#### Task 1-2：JSON Schema + Pydantic
**take-home：** §4.2 稳定性

| 文件 | 内容 |
|------|------|
| schemas/report.schema.json | 6 个 section_* 键 + meta |
| schemas/transcript.schema.json | chunk/segment 结构 |
| schemas/analysis.schema.json | Map partial 结构 |
| scripts/lib/models.py | Pydantic Model 1:1 |
| tests/test_schemas.py | 合法/非法/缺字段补默认 |

**DoD：** `pytest tests/test_schemas.py -v` 全绿

---

#### Task 1-3：reference.md
**take-home：** §三（覆盖率口径）· §八 FAQ

| 内容 | 说明 |
|------|------|
| coverage_definition_version | v1 |
| 三项覆盖率分母/分子 | 进门问好、新客活动、礼貌用语 |
| 话术词表 | 问候/活动/礼貌用语关键词 |
| 长音频参数 | 600s/30s overlap/并发 |
| ASR 切换说明 | Whisper 默认，阿里云备选 |

**DoD：** 口径全文可被报告引用

---

### Phase 2：流水线前半段（Day 2）

#### Task 2-1：公共库 + 01_ingest.py
**架构：** §5 Step 1

```
输入: recordings/*.mp3（精确 2 文件名）
输出: workspace/meta/{name}.json
```

| 字段 | 值 |
|------|-----|
| business_date | 2026-05-28 |
| shift_start | 17:39:58 / 22:40:00 |
| sha256, duration_sec, file_size_mb | 实测 |

**DoD：** 缺文件报错 exit 1；两文件 meta 生成 exit 0

---

#### Task 2-2：ffmpeg 切分 + 02_transcribe.py
**架构：** §5 Step 2 · §6 长音频  
**take-home：** 9h 分段、并发、成本控制

| 子项 | 说明 |
|------|------|
| scripts/lib/audio_utils.py | ffmpeg 600s 片 + 30s overlap |
| scripts/lib/asr_client.py | Whisper API + Tenacity + Mock |
| 02_transcribe.py | 并发 3；断点续跑；chunk JSON 落盘 |
| 预估 | 文件1 ~50 chunks + 文件2 ~41 chunks |

**测试策略：**
1. 先用 **30 秒样本** Mock 测试（不产生计费）
2. 再用 **1 个 chunk（10min）** 真实 ASR 冒烟
3. Phase 5 再全量

**DoD：** Mock 测试通过；单 chunk 真实 ASR 有 segments 时间戳

---

#### Task 2-3：03_merge_transcripts.py
**架构：** §5 Step 3

```
输入: workspace/chunks/**/*.json
输出: workspace/transcripts/merged.jsonl + stats.json
逻辑: 按 absolute_time 排序；overlap 去重 >0.85
```

**DoD：** `tests/test_merge.py` 全绿

---

#### Task 2-4：run_pipeline.py（01～03）
**架构：** §5 · §6.4 断点续跑

| 能力 | 命令 |
|------|------|
| 全量 | `python scripts/run_pipeline.py --input-dir ../../recordings` |
| 续跑 | `--resume` |
| 从某步 | `--from-step 02` |

**DoD：** `tests/test_pipeline_resume.py` 全绿

---

### Phase 3：六项质检分析（Day 3 上午～下午）

#### Task 3-1：Prompt 版本化
**take-home：** §三 1～6 · 架构 §7

| 文件 | 用途 |
|------|------|
| prompts/section_1_greeting_map_v1.txt | 进门问好 |
| prompts/section_2_customer_negative_map_v1.txt | 顾客情绪 |
| prompts/section_3_staff_negative_map_v1.txt | 员工情绪（**分桶**） |
| prompts/section_4_customer_needs_map_v1.txt | 顾客需求 |
| prompts/section_5_new_customer_promo_map_v1.txt | 新客活动 |
| prompts/section_6_staff_politeness_map_v1.txt | 礼貌用语 |
| prompts/synthesize_improvements_v1.txt | 改进方案汇总 |

**DoD：** 每个 prompt 含 evidence 字段要求；单次输入 ≤12000 tokens 设计

---

#### Task 3-2：llm_client.py + 04_analyze_qc.py
**架构：** §7 Map-Reduce

```mermaid
flowchart LR
    ML["merged.jsonl"]
    M1["Map chunk×6"]
    P["partials/"]
    R["Reduce"]
    S["Synthesize"]
    RJ["report.json"]

    ML --> M1 --> P --> R --> S --> RJ
```

| 阶段 | 产出 |
|------|------|
| Map | `workspace/analysis/partials/{section}/{chunk_id}.json` |
| Reduce | 聚合计数、去重、证据合并 |
| Synthesize | improvements[] 分项生成 |
| 最终 | `workspace/analysis/report.json` |

**针对 2 段录音：**
- meta.source_files 含两个原始文件名
- 跨文件 evidence 须标注各自 source_file
- section_2 与 section_3 **严格分字段**

**DoD：** Mock 6 section 齐全；`tests/test_analyze_reduce.py` 验证顾客/员工不混淆

---

### Phase 4：报告渲染与校验（Day 3 晚）

#### Task 4-1：05_render_report.py
**take-home：** §4.1 · 禁止 LLM 直写 MD

```
输入: report.json + report-template.md
输出: output/report.md
```

**DoD：** 空数据章节保留；`tests/test_render.py` 全绿

---

#### Task 4-2：06_validate_report.py
**take-home：** §4.2 · §五.4

| 校验 | 说明 |
|------|------|
| H2/H3 树 | 与 template 字面量一致 |
| 6 核心章节 | 必须存在 |
| 输出 | output/validate_result.json |

**DoD：** 故意 drift 的 MD 必须 exit 1；`tests/test_validate.py` 全绿

---

#### Task 4-3：Mock 端到端
**架构：** §11

```bash
conda activate langchain-learn
cd .cursor/skills/store-voice-qc
pytest tests/ -v --cov=scripts --cov-fail-under=85
python scripts/run_pipeline.py --input-dir ../../../recordings  # Mock 模式
python scripts/06_validate_report.py output/report.md
```

**DoD：** 01～06 Mock 全通；examples.md 补充使用示例

---

### Phase 5：真实录音全量验收（Day 4）★ 关键里程碑

#### Task 5-1：07_export_pdf.py（可并行）
**take-home：** §4.3 加分

```
weasyprint: report.md → report.pdf
失败: 不阻断 MD，写 pdf_error.log
```

---

#### Task 5-2：全量 pipeline 第 1 次运行
**take-home：** §五.2 · §五.3

```bash
conda activate langchain-learn
cd .cursor/skills/store-voice-qc
cp config/.env.example .env   # 填入真实 Key
python scripts/run_pipeline.py --input-dir ../../../recordings
python scripts/06_validate_report.py output/report.md
python scripts/07_export_pdf.py   # 可选
```

**执行中监控：**
| 指标 | 记录到 |
|------|--------|
| chunk 完成数 / 失败数 | workspace/logs/pipeline.jsonl |
| ASR/LLM token | workspace/metrics/cost.json |
| 总耗时 | README |

**验收清单（对照 take-home §三）：**
- [ ] 1 份汇总报告（2 段合并）
- [ ] 6 项内容均有（无则「本期无检出」）
- [ ] 第 2、3 项分开
- [ ] 证据含文件名 + 时间段 + 原文
- [ ] 覆盖率口径全文一致
- [ ] processing_scope=full（若全量）
- [ ] validate 通过

**产出：** 脱敏复制 → `examples/sample_report.md`（+ PDF）

---

#### Task 5-3：全量 pipeline 第 2 次运行（稳定性）
**take-home：** §4.2 · §五.4

```bash
# 新 workspace 或 --run-id 2
python scripts/run_pipeline.py --input-dir ../../../recordings --workspace workspace_run2
python scripts/06_validate_report.py output/report.md --baseline output_run1/report.md
```

**DoD：** 两次 report.md 的 **heading 树 hash 相同**（正文可不同）

---

### Phase 6：文档与提交（Day 5）

#### Task 6-1：完善 README + SKILL.md
**take-home：** §五 提交清单

| README 必含 | 内容 |
|-------------|------|
| 方案思路 | 链到 technical-architecture.md |
| 加载 Skill | Cursor `.cursor/skills/` |
| 依赖配置 | conda + pip + ffmpeg + .env |
| API 成本 | 实际 cost.json 数据 |
| 耗时 | 实际 wall time |
| 已知限制 | 噪声、说话人未分离等 |
| 处理范围 | full / 采样说明 |

---

#### Task 6-2：乙方提交自检

**zip 主包内容：**
```
store-voice-qc-skill-202606XX.zip
└── .cursor/skills/store-voice-qc/   # 完整目录
└── examples/sample_report.md
└── examples/sample_report.pdf      # 若有
```

**禁止入包：** `.env`、recordings/*.mp3、workspace/

**Checklist：**
- [ ] SKILL.md + report-template.md
- [ ] 样例报告 + PDF
- [ ] Key 配置说明（.env.example）
- [ ] 方案/耗时/限制（README）
- [ ] pytest 覆盖率 ≥85%
- [ ] 无密钥泄露

---

### Phase-Web：兼容自测平台（Day 6～7，P2 可选）

> **前置条件：** Phase 5 全量跑通且 validate 通过  
> **非甲方必交**，用于可视化验收

#### Task Web-1：Django + Celery 后端
| API | 功能 |
|-----|------|
| POST /api/recordings/ | 上传 2 MP3 |
| POST /api/qc-jobs/ | 创建任务 → Celery 调 run_pipeline.py |
| GET /api/qc-jobs/{id}/ | 7 步进度 |
| GET /api/reports/{id}/ | report.json + MD/PDF URL |
| POST /api/qc-jobs/{id}/rerun/ | 第 2 次运行 |
| GET /api/reports/compare/ | heading diff |

**原则：** 不重复分析逻辑，只 subprocess 调 Skill scripts

---

#### Task Web-2：Vue3 前端（3 页）
| 页面 | 功能 |
|------|------|
| /upload | 上传 375d87bf… + eaa51ed… |
| /jobs/:id | ElSteps 7 步进度 |
| /reports/:id | 6 Tab + MD 预览 + PDF 下载 + validate 状态 |

---

#### Task Web-3：Web vs CLI 一致性
- [ ] 同一 2 段录音，Web 与 CLI 的 report.json 结构一致  
- [ ] validate 结果一致  
- [ ] Web 不可用时可 CLI 独立演示  

---

## 五、风险与应对

| 风险 | 影响 | 应对 |
|------|------|------|
| 9h ASR 耗时/成本超预算 | Day 4 延期 | 断点续跑；先跑较短文件 eaa51… 冒烟；调 MAX_CONCURRENCY |
| 背景噪声导致转写差 | 6 项误检 | confidence 阈值；低置信度标注；reference 噪声说明 |
| LLM 混淆顾客/员工情绪 | take-home §三.3 P0 失败 | section 分 prompt + Reduce 分桶测试 |
| 第 2 次 heading 漂移 | §4.2 失败 | 禁止 LLM 写 MD；加强 validate；模板锁定 |
| OSS 链接过期 | 无法重新下载 | 本地 recordings 备份 |
| API 429 限流 | 转写中断 | Tenacity + 降并发 + --retry-failed |

---

## 六、任务与 take-home 映射总表

| 开发任务 | take-home 条款 | 架构文档 |
|----------|----------------|----------|
| report-template | §4.1, §三 | §8 |
| Schema + validate | §4.2 | §8.3 |
| 2 段 MP3 ingest | §二 | §2.3 |
| 分段 ASR | §二说明, §五 | §6 |
| 6 项分析 | §三 1～6 | §7 |
| PDF | §4.3 | §9 |
| Skill 交付 | §五 | §4 |
| 跑 2 次 | §五.4 | §11 |
| README 成本 | §七 | §12 |
| Web 自测 | 乙方内部 | §10 |

---

## 七、当前进度与下一步

| 阶段 | 状态 |
|------|------|
| 架构文档 technical-architecture.md | 已完成 |
| 开发计划 development-plan.md | 本文档 |
| Phase 0～6 代码 | **未开始** |
| 录音就位 | 至少 1 个 MP3 在项目中，建议移入 recordings/ |

**立即下一步：Task 0-1**（目录骨架 + requirements.txt + .env.example + README）

---

*执行时以 [`SKILL.md`](../SKILL.md) 开发 Checklist 为操作入口；本文档为详细展开说明。*
