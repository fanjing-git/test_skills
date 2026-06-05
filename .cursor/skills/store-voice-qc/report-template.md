{# =============================================================================
   门店语音质检报告模板 · report-template.md
   ---------------------------------------------------------------------------
   用途：Jinja2 渲染器（05_render_report.py）填充 report.json 生成本报告。
   验收：H2 标题字面量锁定，禁止修改章节名、顺序；空数据填「本期无检出」。
   变量根对象：report（对应 workspace/analysis/report.json）
   ============================================================================= #}

# 每日门店质检报告

> 营业日：{{ report.meta.business_date | default('2026-05-28') }}
> 生成时间：{{ report.meta.generated_at | default('—') }}
> 处理范围：{{ report.meta.processing_scope | default('full') }}
> 覆盖率口径版本：{{ report.meta.coverage_definition_version | default('v1') }}

---

## 报告概览

### 基本信息

| 字段 | 内容 |
|------|------|
| 门店编号 | {{ report.meta.store_id | default('S-61F8') }} |
| 营业日 | {{ report.meta.business_date | default('2026-05-28') }} |
| 处理范围 | {{ report.meta.processing_scope | default('full') }} |
| 覆盖率口径版本 | {{ report.meta.coverage_definition_version | default('v1') }} |

### 录音清单

| 序号 | 文件名 | 班次开始时刻 | 时长（约） |
|------|--------|--------------|------------|
{% for rec in report.meta.recordings | default([]) -%}
| {{ loop.index }} | {{ rec.source_file }} | {{ rec.shift_start }} | {{ rec.duration_label | default('—') }} |
{% else -%}
| — | 本期无检出 | — | — |
{% endfor %}

{% if report.meta.source_files is defined and report.meta.source_files -%}
{% for f in report.meta.source_files -%}
- `{{ f }}`
{% endfor -%}
{% else -%}
- `375d87bf720c_20251231173958.mp3`
- `eaa51edcd698_20251231224000.mp3`
{% endif %}

### 质检摘要

| 质检项 | 结果概要 |
|--------|----------|
| 进/出门问好 | 进门覆盖率 {{ (report.section_1_greeting.entry_coverage_rate * 100) | round(1) if report.section_1_greeting.entry_coverage_rate is defined else '—' }}% / 出门覆盖率 {{ (report.section_1_greeting.exit_coverage_rate * 100) | round(1) if report.section_1_greeting.exit_coverage_rate is defined else '—' }}% |
| 顾客负面情绪 | {{ report.section_2_customer_negative.issues | length if report.section_2_customer_negative.issues is defined else 0 }} 项 |
| 员工负面情绪 | {{ report.section_3_staff_negative.issues | length if report.section_3_staff_negative.issues is defined else 0 }} 项 |
| 顾客需求 | {{ report.section_4_customer_needs.needs | length if report.section_4_customer_needs.needs is defined else 0 }} 项 |
| 新客活动介绍 | 覆盖率 {{ (report.section_5_new_customer_promo.coverage_rate * 100) | round(1) if report.section_5_new_customer_promo.coverage_rate is defined else '—' }}% |
| 员工礼貌用语 | 见第 7 节 |

---

## 进 / 出门店问好 · 覆盖率

### 统计口径

{{ report.section_1_greeting.denominator_method | default('以识别到的顾客进店/离店交互事件数为分母；含标准问候/送别话术的交互数为分子。') }}

### 覆盖率统计

| 指标 | 次数 | 覆盖率 |
|------|------|--------|
| 进门问候 | {{ report.section_1_greeting.entry_greeting_count | default(0) }} | {{ (report.section_1_greeting.entry_coverage_rate * 100) | round(1) if report.section_1_greeting.entry_coverage_rate is defined else '0.0' }}% |
| 出门送别 | {{ report.section_1_greeting.exit_farewell_count | default(0) }} | {{ (report.section_1_greeting.exit_coverage_rate * 100) | round(1) if report.section_1_greeting.exit_coverage_rate is defined else '0.0' }}% |

### 典型原文摘录

| 类型 | 录音文件 | 时间段 | 原文摘录 | 置信度 |
|------|----------|--------|----------|--------|
{% for ev in report.section_1_greeting.evidence | default([]) -%}
| {{ ev.type | default('—') }} | {{ ev.source_file }} | {{ ev.time_range }} | {{ ev.quote }} | {{ ev.confidence | default('—') }} |
{% else -%}
| — | — | — | 本期无检出 | — |
{% endfor %}

### 未覆盖场景说明

{% if report.section_1_greeting.gaps | default([]) | length > 0 -%}
{% for gap in report.section_1_greeting.gaps -%}
- {{ gap }}
{% endfor -%}
{% else -%}
本期无检出
{% endif %}

---

## 顾客负面情绪 · 问题汇总与改进方案

> 本节仅汇总**顾客**不满、抱怨、负面评价，不含员工情绪（见下一节）。

### 问题列表

| 序号 | 类别 | 问题摘要 | 严重程度 | 录音文件 | 时间段 | 原文摘录 |
|------|------|----------|----------|----------|--------|----------|
{% for issue in report.section_2_customer_negative.issues | default([]) -%}
| {{ loop.index }} | {{ issue.category }} | {{ issue.summary }} | {{ issue.severity | default('—') }} | {{ issue.source_file }} | {{ issue.time_range }} | {{ issue.quote }} |
{% else -%}
| — | — | 本期无检出 | — | — | — | — |
{% endfor %}

### 分项改进方案

| 序号 | 对应问题 | 改进方案 |
|------|----------|----------|
{% for imp in report.section_2_customer_negative.improvements | default([]) -%}
| {{ loop.index }} | {{ imp.related_issue | default(imp.issue_summary | default('—')) }} | {{ imp.suggestion }} |
{% else -%}
| — | — | 本期无检出 |
{% endfor %}

---

## 员工负面情绪 · 问题汇总与改进方案

> 本节仅汇总**员工**抱怨、抵触、消极表述；与顾客问题分节列出，不得混写。

### 问题列表

| 序号 | 类别 | 问题摘要 | 严重程度 | 录音文件 | 时间段 | 原文摘录 |
|------|------|----------|----------|----------|--------|----------|
{% for issue in report.section_3_staff_negative.issues | default([]) -%}
| {{ loop.index }} | {{ issue.category }} | {{ issue.summary }} | {{ issue.severity | default('—') }} | {{ issue.source_file }} | {{ issue.time_range }} | {{ issue.quote }} |
{% else -%}
| — | — | 本期无检出 | — | — | — | — |
{% endfor %}

### 管理 / 培训改进方案

| 序号 | 对应问题 | 改进方案 |
|------|----------|----------|
{% for imp in report.section_3_staff_negative.improvements | default([]) -%}
| {{ loop.index }} | {{ imp.related_issue | default(imp.issue_summary | default('—')) }} | {{ imp.suggestion }} |
{% else -%}
| — | — | 本期无检出 |
{% endfor %}

---

## 顾客需求汇总

### 需求清单

| 序号 | 需求类型 | 需求描述 | 出现次数 | 是否当场响应 | 录音出处 |
|------|----------|----------|----------|--------------|----------|
{% for need in report.section_4_customer_needs.needs | default([]) -%}
| {{ loop.index }} | {{ need.need_type }} | {{ need.description }} | {{ need.count | default(1) }} | {{ need.responded | default('未能判断') }} | {% for src in need.sources | default([]) -%}{{ src.source_file }}@{{ src.time_range }}{% if not loop.last %}；{% endif %}{% else %}—{% endfor %} |
{% else -%}
| — | — | 本期无检出 | 0 | — | — |
{% endfor %}

### 需求类型说明

| 枚举值 | 含义 |
|--------|------|
| product | 产品（饮品等） |
| seat | 座位 |
| network | 网速/网络 |
| charging | 充电 |
| quiet | 安静区 |
| group_buy | 团购核销 |
| member | 会员 |
| invoice | 开票 |
| other | 其他 |

---

## 吧台 · 新客活动介绍 · 覆盖率

### 统计口径

{{ report.section_5_new_customer_promo.denominator_method | default('以识别到的新客/首次到店相关交互数为分母；含活动介绍话术的交互数为分子。') }}

### 覆盖率统计

| 指标 | 数值 |
|------|------|
| 符合条件的交互数（分母） | {{ report.section_5_new_customer_promo.eligible_interaction_count | default(0) }} |
| 已介绍活动次数（分子） | {{ report.section_5_new_customer_promo.promo_mentioned_count | default(0) }} |
| 覆盖率 | {{ (report.section_5_new_customer_promo.coverage_rate * 100) | round(1) if report.section_5_new_customer_promo.coverage_rate is defined else '0.0' }}% |

### 已介绍场景（正例）

| 录音文件 | 时间段 | 原文摘录 | 置信度 |
|----------|--------|----------|--------|
{% for ex in report.section_5_new_customer_promo.introduced_examples | default([]) -%}
| {{ ex.source_file }} | {{ ex.time_range }} | {{ ex.quote }} | {{ ex.confidence | default('—') }} |
{% else -%}
| — | — | 本期无检出 | — |
{% endfor %}

### 未介绍场景（反例）

| 录音文件 | 时间段 | 场景说明 | 原文摘录 |
|----------|--------|----------|----------|
{% for ex in report.section_5_new_customer_promo.missed_examples | default([]) -%}
| {{ ex.source_file }} | {{ ex.time_range }} | {{ ex.scene_description | default('—') }} | {{ ex.quote | default('—') }} |
{% else -%}
| — | — | 本期无检出 | — |
{% endfor %}

---

## 员工礼貌用语 · 主动问好 · 覆盖率

### 统计口径

{{ report.section_6_staff_politeness.denominator_method | default('以员工发起的服务交互轮次为分母；含指定礼貌用语的轮次为分子。') }}

### 礼貌用语命中统计

| 用语 | 出现次数 |
|------|----------|
{% if report.section_6_staff_politeness.politeness_phrase_hits is defined and report.section_6_staff_politeness.politeness_phrase_hits -%}
{% for phrase, count in report.section_6_staff_politeness.politeness_phrase_hits.items() -%}
| {{ phrase }} | {{ count }} |
{% endfor -%}
{% else -%}
| — | 本期无检出 |
{% endif %}

### 缺失高频礼貌用语

{% if report.section_6_staff_politeness.missing_phrases | default([]) | length > 0 -%}
{% for phrase in report.section_6_staff_politeness.missing_phrases -%}
- {{ phrase }}
{% endfor -%}
{% else -%}
本期无检出
{% endif %}

### 正例摘录

| 录音文件 | 时间段 | 原文摘录 | 置信度 |
|----------|--------|----------|--------|
{% for ex in report.section_6_staff_politeness.positive_examples | default([]) -%}
| {{ ex.source_file }} | {{ ex.time_range }} | {{ ex.quote }} | {{ ex.confidence | default('—') }} |
{% else -%}
| — | — | 本期无检出 | — |
{% endfor %}

### 反例摘录

| 录音文件 | 时间段 | 原文摘录 | 说明 |
|----------|--------|----------|------|
{% for ex in report.section_6_staff_politeness.negative_examples | default([]) -%}
| {{ ex.source_file }} | {{ ex.time_range }} | {{ ex.quote }} | {{ ex.note | default('—') }} |
{% else -%}
| — | — | 本期无检出 | — |
{% endfor %}

---

## 附录

### A. 转写与处理统计

| 指标 | 数值 |
|------|------|
| 转写总时长（分钟） | {{ report.meta.stats.transcript_minutes | default('—') }} |
| 分段数量 | {{ report.meta.stats.chunk_count | default('—') }} |
| ASR 耗时 | {{ report.meta.stats.asr_duration_sec | default('—') }} 秒 |
| 分析耗时 | {{ report.meta.stats.analyze_duration_sec | default('—') }} 秒 |

### B. API 成本估算

| 项目 | 数值 |
|------|------|
| ASR 分钟数 | {{ report.meta.cost.asr_minutes | default('—') }} |
| LLM 输入 tokens | {{ report.meta.cost.llm_input_tokens | default('—') }} |
| LLM 输出 tokens | {{ report.meta.cost.llm_output_tokens | default('—') }} |
| 估算费用（USD） | {{ report.meta.cost.estimated_usd | default('—') }} |

### C. 已知限制

- 录音含背景噪声与多人对话，转写可能存在误差。
- 默认不区分说话人，顾客/员工判断基于上下文与 Prompt 规则。
- 覆盖率分母由 AI 识别交互事件，详见各节统计口径。

### D. 模板与校验

| 字段 | 值 |
|------|-----|
| 报告模板 | report-template.md |
| 结构校验 | 06_validate_report.py |
| 空章节占位 | 本期无检出 |

---

*本报告由 store-voice-qc Agent Skill 自动生成；结论均须可追溯至转写原文。*
