# 本平台 · 合规内容审核 (compliance-content-review) v2.0

本平台安全智能体核心 Skill（P0 契约层）：发布前合规闸门。确保养护建议、知识库素材、全平台发文内容符合"自建知识库 30 余万字 + 通用栽培常识"合规口径（A 案），不新增库外信息；参赛材料走单独通道。

## 核心能力（U1–U7 升级）

- **三层判定**：知识库来源（trace 库内/部分/库外）→ 库外信息 → 越界表述
- **裁量权三层**：提示建议（库外，不改）/ 人工确认放行（管理员(operator)确认 override 留痕）/ 自主决定拦截（越界，零容忍无人工通道）
- **越界四态**（可复算）：医护/用药 / 虚假疗效 / 禁用"大师"称谓（CRIT 拦截）+ 库外信息（SUGGEST 提示）；大师拦截、专家/教授/研究员放行
- **知识库边界引擎**（U1）：`build-index` 脱敏指纹索引 + `trace` 三级判定
- **参赛材料单独通道**（U4）：`--channel competition` 跳过常规判定，留痕不放行对外
- **双通道宿主接口**（U5）：`query` / `export`（md/json/csv，无 UI 依赖）
- **存储与报告**（U6）：落 `%LOCALAPPDATA%\AgentSkill\compliance\` + 中英双语分组报告 + ⑤审计汇入
- **撤销保护**（U7）：`undo`（CleanKeeper 模式，删除→备份区→manifest→保留3次可回滚）
- **脱敏零落盘**：索引/报告/事件全量 0 敏感值

## 结构

```
compliance-content-review/
├── SKILL.md                          # 技能说明 + 三层判定 + 裁量权三层 + 双通道
├── README.md                         # 本文件
├── assets/
│   ├── compliance_rules.json         # 越界四态/通道/trace阈值/存储（可复算）
│   ├── knowledge_base_sample/        # 内置脱敏示例知识库（开发/selftest 用）
│   └── scripts/
│       └── compliance_check.py       # v2.0 全功能核心脚本（U1–U7）
```

## 用法

```bash
# 审核一条内容（标准通道）
python compliance_check.py --content <文本> [--channel standard|competition] [--override <原因>]

# 知识库边界引擎
python compliance_check.py build-index [--dir <知识库目录>] [--out <索引>]
python compliance_check.py trace --content <文本> [--index <索引>]

# 管理员(operator)人工确认放行（U3）
python compliance_check.py release --content <文本> --reason <原因> [--ref-id <原事件>]

# 双通道接口（U5）
python compliance_check.py query [--result PASS|SUGGEST|BLOCK|OVERRIDE] [--format table|csv]
python compliance_check.py export [--format md|json|csv] [--out F]

# 报告 / 迁移 / 撤销 / 自检
python compliance_check.py report [--out F]
python compliance_check.py migrate
python compliance_check.py undo --list | --restore <id> | --delete <file>
python compliance_check.py --selftest
```

## 判定结果

| 结果 | 事件类型 | 含义 | 处置 |
|---|---|---|---|
| PASS | content.pass | 知识库来源可追溯（库内），无越界 | 放行（ALLOW） |
| SUGGEST | content.suggest | 疑似库外信息 | 提示修改建议（不拦截，ALLOW） |
| BLOCK | content.block | 越界表述（医护/疗效/大师） | 自主拦截（DENY, CRIT，无人工通道） |
| OVERRIDE | content.override | 管理员(operator)人工确认放行 | ALLOW，human_decision=override，原因入 note |

## 红线

自建库口径（不新增库外信息）/ 越界零容忍（无需人工确认）/ 参赛材料单独通道（不对外）/ 人工终审（AI 只提示/拦截，放行须管理员(operator)确认）/ 敏感值零落盘 / AI 仅科普咨询不替代医护实操。

## 版本

- v1.0.0（2026-10-17）：本地技能包初版
- v2.0.0（2026-10-19）：U1 知识库边界引擎 + U2 越界四态 + U3 裁量权三层 + U4 参赛通道 + U5 双通道接口 + U6 存储/双语报告/⑤汇入 + U7 撤销 + U8 selftest(25/25) + U9 开源/非开源拆分
