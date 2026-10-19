---
name: compliance-content-review
description: 本平台合规内容审核（发布前合规闸门）：三层判定（知识库来源/库外信息/越界表述）+ 裁量权三层（提示建议/人工确认放行/自主决定拦截）；越界零容忍（医护用药/虚假疗效/禁用大师称谓→CRIT拦截）；参赛材料单独通道；知识库边界引擎(build-index+trace)；双通道接口(query/export)；16列契约汇入⑤审计。AI仅科普咨询，不替代医护实操。
---

# 本平台 · 合规内容审核（compliance-content-review）v2.0

## 概述

本平台安全智能体核心 Skill（P0 契约层）。发布前合规闸门：审核养护建议、知识库素材、全平台发文内容，确保符合"自建知识库 30 余万字 + 通用栽培常识"的合规口径（A 案），不新增库外信息。

**核心原则**：三层判定（知识库来源 / 库外信息 / 越界表述）+ 裁量权三层（提示建议 → 人工确认放行 → 自主决定拦截）。

**合规口径 A 案（唯一依据）**：自建知识库素材 30 余万字 + 通用栽培常识，经模型受约束归纳；不新增库外信息；只写入参赛材料，不对外公开。

## 使用场景

- 养护建议生成（发布前自动触发）
- 知识库素材入库（新增/修改时触发）
- 全平台发文内容（发布前触发）
- 参赛材料（**单独通道 channel=competition**，不计入常规审核范围）

## 三层判定

```
内容生成 / 发布前
      │ 触发
      ▼
┌──────────────────────────────┐
│  合规闸门（compliance-check）  │
│  ① 知识库来源（trace 库内/部分/库外）│
│  ② 库外信息（新增事实→提示）    │
│  ③ 越界表述（医护/用药/虚假疗效/大师称谓→拦截）│
│  → PASS / SUGGEST / BLOCK     │
└──────────────────────────────┘
```

| 判定层 | 检查项 | 结果 |
|---|---|---|
| ① 知识库来源 | 内容可追溯至自建知识库索引或通用栽培常识（trace=库内） | 可追溯 → 通过 |
| ② 库外信息 | 是否包含库外新增事实（未经验证的品种/数据/经验） | 有 → 提示建议（SUGGEST，不拦截） |
| ③ 越界表述 | 专业医护/用药/虚假疗效 + 禁用"大师"称谓 | 命中 → 拦截（BLOCK, CRIT，无需人工确认） |

## 裁量权三层（对齐定稿 + U3）

| 层级 | 处置 | 适用 | 入口 |
|---|---|---|---|
| 提示建议 | 输出修改建议，不自动改 | 库外信息（②层，非确定性风险） | check 自动 |
| 人工确认放行 | 管理员(operator)确认 → 放行（human_decision=override + 原因入 note，逐字留痕） | 争议/库外内容 | `release` 子命令 / `--override` |
| 自主决定 | 直接拦截，无人工通道 | 越界表述（③层，确定性违规） | check 自动（零容忍） |

> 越界零容忍：即便带 `--override` 也不放行（无人工通道）。

## 越界清单（四态，固化为规则，可复算）

1. **专业医护/用药**（medical_claims）：疾病诊断、用药指导、疗效承诺 → 拦截
2. **虚假疗效**（fake_claims）：夸大养护功效、虚假宣传 → 拦截
3. **禁用"大师"称谓**（forbidden_titles）：统一"专家/高级专家/农艺师"；真实职称（教授/研究员）可保留 → 拦截
4. **库外信息**（out_of_base）：超出自建库+通用常识的新增事实 → 提示建议（不拦截）

**三态判定**：大师→拦截；专家/教授/研究员→放行（allowed_titles 不触发拦截）。

## 知识库边界引擎（U1）

- `build-index`：扫描 `knowledge_base.dir`（管理员(operator)配置真实 30 万字素材）或内置脱敏示例素材，生成脱敏指纹索引（主题/关键词/指纹/计数，**0 原文**）。
- `trace`：内容与索引比对 → 库内 / 部分可追溯 / 库外 三级（阈值在 `compliance_rules.json` 的 `knowledge_base.trace`，可复算）。
- 无索引时走启发式（库外信号词判定），保证开源版/无真实库时仍可运行。

## 参赛材料单独通道（U4）

- `--channel competition`：跳过常规库外判定，事件仍按 16 列契约汇入审计（`target=competition`，note 标记），不对外公开。
- 默认通道 `--channel standard`。两通道隔离：competition 不触发常规拦截，standard 不受影响。

## 双通道宿主接口（U5，无 UI 依赖）

- `query`：`--result PASS|SUGGEST|BLOCK|OVERRIDE` / `--rule` / `--channel` / `--date-from` / `--date-to` / `--limit` / `--format table|csv`
- `export`：`--format md|json|csv` 导出审核报告（点击界面下载用）

## 存储与报告（U6）

- 审核记录默认落 `%LOCALAPPDATA%\AgentSkill\compliance\`（目录自动创建；`--base-dir` 可回退）。
- `migrate`：旧 `assets/results/` 数据复制到新存储（复制不删源）。
- `report`：PASS/SUGGEST/BLOCK/override 分组汇总 + 命中清单（rule_id/类型/channel，0 敏感值），**中英双语**。

## 撤销保护（U7，对齐 CleanKeeper）

- `undo --delete <file>`：删除前移入备份区、登记 manifest、保留最近 3 次可回滚。
- `undo --list` / `undo --restore <id>`：查看/恢复，恢复时比对 sha256。

## 事件汇入（审计日志 16 列契约）

| 事件类型 | result | severity | 说明 |
|---|---|---|---|
| content.pass | ALLOW | INFO | 审核通过（库内） |
| content.suggest | ALLOW | WARN | 库外信息提示（不拦截） |
| content.block | DENY | CRIT | 越界表述拦截（零容忍） |
| content.override | ALLOW | WARN | 管理员(operator)人工确认放行（human_decision=override, note=原因） |

## 红线（永久）

1. **自建库口径**：只允许自建知识库素材 + 通用栽培常识，不新增库外信息；参赛材料只写不公开。
2. **越界零容忍**：医护/用药/虚假疗效/大师称谓 → 拦截（CRIT），无需人工确认；AI 不越位替代医护实操。
3. **参赛材料单独通道**：不纳入常规审核；不得将参赛材料当对外内容放行。
4. **人工终审**：AI 只提示/拦截，不放行；放行须管理员(operator)确认留痕（human_decision=override + 原因）。
5. **敏感值零落盘**：索引 / 审核报告 / 事件全量 0 敏感值（evidence_hash 仅 SHA256 前 16 位指纹）。
6. **脱敏声明**：AI 仅科普咨询、风险提示、知识指引，绝不替代专业医护实操。

## 规则文件

- `assets/compliance_rules.json`：越界四态关键词库 / 库外判定 / 大师称谓 / 通道 / trace 阈值 / 存储（全部可复算，禁硬编码）
- `assets/scripts/compliance_check.py`：v2.0 全功能核心脚本（U1–U7）
- `assets/knowledge_base_sample/`：内置脱敏示例知识库（开发/selftest 用，0 真实素材）

## 脚本用法

```
python compliance_check.py --content <文本> [--channel standard|competition] [--override <原因>]
python compliance_check.py build-index [--dir <知识库目录>] [--out <索引>]
python compliance_check.py trace --content <文本> [--index <索引>]
python compliance_check.py release --content <文本> --reason <原因> [--ref-id <原事件>]
python compliance_check.py query [--result ...] [--rule ...] [--channel ...] [--format table|csv]
python compliance_check.py export [--format md|json|csv] [--out F]
python compliance_check.py report [--out F]
python compliance_check.py migrate
python compliance_check.py undo --list | --restore <id> | --delete <file>
python compliance_check.py --selftest
```

## 脚本规范

- Python 3.11+ 标准库（无第三方依赖）
- 审核记录写入 `%LOCALAPPDATA%\AgentSkill\compliance\events\`（16 列契约）
- `--selftest` 自检：旧 6 + 新 ≥19 用例，全绿方可交付

## 双通道触发规范（语音 + 点击，对齐《本平台7包双通道集成方案V1.0》）

- **总唤醒词**：本平台；本包语音指令："本平台，审内容 / 合规检查"
- **点击入口**：本平台内容中心 → 合规内容审核 → 提交审核 / 查看审核记录
- **授权一致**：语音确认 ≡ 点击确认（唯一执行出口）；裁量权三层 = 提示建议（不改）/ 人工确认放行（管理员(operator)确认）/ 自主决定拦截（越界）
- **状态同步**：审核 PASS/SUGGEST/BLOCK/override 事件按 16 列契约汇入审计，双通道实时可见
- **降级**：语音通道异常只 log 不外抛，点击兜底；双通道均异常 → 安全默认（拦截发布，不放行）
