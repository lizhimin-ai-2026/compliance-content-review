---
name: compliance-content-review
description: AgentSkill content compliance gate (pre-publication): three-layer judgment (knowledge-base provenance / out-of-base info / out-of-bounds expression) + three-tier discretion (suggest / human-confirmed release / autonomous block); zero-tolerance for medical/drug claims, false efficacy, and the forbidden "master" title; competition-only channel; knowledge-base boundary engine (build-index + trace); dual-channel interface (query/export); 16-column events ingested into the ⑤ Audit log. AI offers popular-science consultation only and never substitutes for professional medical practice.
---

# Content Compliance · Content Compliance (compliance-content-review) v2.0

## Overview

A core Skill (P0 contract layer) of the This Security Agent. A pre-publication compliance gate that reviews care advice, knowledge-base material, and published content to keep it within the defined compliance baseline (self-built knowledge base + general cultivation common sense) — no out-of-base claims, no out-of-bounds expressions.

**Principle**: three-layer judgment (knowledge-base provenance → out-of-base info → out-of-bounds expression) + three-tier discretion (suggest → human-confirmed release → autonomous block).

## Three-layer judgment

| Layer | Check | Result |
|---|---|---|
| ① Provenance | Content traceable to the knowledge-base index or general common sense (trace = in-base) | traceable → PASS |
| ② Out-of-base | Contains new out-of-base facts (unverified species/data/experience) | present → SUGGEST (no block) |
| ③ Out-of-bounds | Medical/drug claims, false efficacy, forbidden "master" title | hit → BLOCK (CRIT, no human channel) |

## Three-tier discretion

| Tier | Action | Applies to |
|---|---|---|
| Suggest | Output edit suggestions, never auto-rewrite | out-of-base info (layer ②) |
| Human-confirmed release | Operator confirms → release (human_decision=override + logged reason) | disputed content |
| Autonomous block | Block directly, no human channel | out-of-bounds (layer ③, zero tolerance) |

> Zero tolerance: even with `--override`, out-of-bounds content is still blocked (no human channel).

## Out-of-bounds inventory (four states, reproducible)

1. **Medical/drug claims**: diagnosis, medication guidance, efficacy promises → block.
2. **False efficacy**: exaggerated care claims, false advertising → block.
3. **Forbidden "master" title**: unified to "expert / senior expert / agronomist"; real titles (professor / researcher) are kept → block.
4. **Out-of-base info**: new facts beyond the knowledge base + common sense → suggest.

Three-state check: "master" → block; "expert" / "professor" / "researcher" → pass.

## Knowledge-base boundary engine (U1)

- `build-index`: scans `knowledge_base.dir` (operator-configured real corpus) or the built-in redacted sample, producing a redacted fingerprint index (topic / keywords / fingerprint / counts, **0 raw text**).
- `trace`: compares content against the index → in-base / partial / out-of-base (thresholds in `compliance_rules.json`, reproducible).
- Without an index, a heuristic (out-of-base signal words) keeps the open-source edition runnable.

## Competition-only channel (U4)

- `--channel competition`: skips routine checks; the event is still ingested into ⑤ with `target=competition` (logged, never published externally).
- Default channel is `standard`. The two channels are isolated.

## Dual-channel interface (U5, no UI dependency)

- `query`: `--result PASS|SUGGEST|BLOCK|OVERRIDE` / `--rule` / `--channel` / `--date-from` / `--date-to` / `--limit` / `--format table|csv`
- `export`: `--format md|json|csv`

## Storage & reports (U6)

- Records default to `%LOCALAPPDATA%\AgentSkill\compliance\` (created automatically; `--base-dir` overrides).
- `migrate`: copies legacy data to the new store (copy, no delete).
- `report`: PASS/SUGGEST/BLOCK/override grouped summary + hit list (rule_id / type / channel, 0 sensitive), **bilingual (zh+en)**.

## Undo protection (U7, CleanKeeper-style)

- `undo --delete <file>`: moves to backup area, registers manifest, keeps the last 3 rollback points.
- `undo --list` / `undo --restore <id>`: list / restore, with sha256 verification on restore.

## Event ingestion (⑤ Audit, 16-column contract)

| Event type | result | severity | Note |
|---|---|---|---|
| content.pass | ALLOW | INFO | passed (in-base) |
| content.suggest | ALLOW | WARN | out-of-base suggestion |
| content.block | DENY | CRIT | out-of-bounds block (zero tolerance) |
| content.override | ALLOW | WARN | operator human-confirmed release (human_decision=override, note=reason) |

## Red lines

1. Knowledge-base baseline only; no out-of-base info added.
2. Zero tolerance for out-of-bounds; no human confirmation; AI never substitutes for medical practice.
3. Competition-only channel; never published externally.
4. Human final review: AI only suggests/blocks; release requires operator confirmation.
5. Zero sensitive data at rest (evidence_hash is a 16-char fingerprint only).
6. AI offers popular-science consultation only, never professional medical practice.

## Rules

- `assets/compliance_rules.json`: out-of-bounds keywords / out-of-base / titles / channels / trace thresholds / storage (all reproducible).
- `assets/scripts/compliance_check.py`: v2.0 core script (U1–U7).
- `assets/knowledge_base_sample/`: built-in redacted sample corpus (dev / selftest only, 0 real material).

## Usage

```
python compliance_check.py --content <text> [--channel standard|competition] [--override <reason>]
python compliance_check.py build-index [--dir <kb dir>] [--out <index>]
python compliance_check.py trace --content <text> [--index <index>]
python compliance_check.py release --content <text> --reason <reason> [--ref-id <event>]
python compliance_check.py query [--result ...] [--format table|csv]
python compliance_check.py export [--format md|json|csv] [--out F]
python compliance_check.py report [--out F]
python compliance_check.py migrate
python compliance_check.py undo --list | --restore <id> | --delete <file>
python compliance_check.py --selftest
```

## Spec

- Python 3.11+ standard library (no third-party deps).
- Records written to `%LOCALAPPDATA%\AgentSkill\compliance\events\` (16-column contract).
- `--selftest`: old 6 + new ≥19 cases; all green before delivery.

## Dual-channel trigger spec (voice + click)

- **Wake word**: AgentSkill; voice command: "AgentSkill, review content / compliance check".
- **Click entry**: AgentSkill Content Center → Content Compliance → submit / view records.
- **Consistent authorization**: voice confirm ≡ click confirm; three-tier discretion = suggest (no rewrite) / human-confirmed release / autonomous block.
- **Degradation**: voice exceptions are logged only; click is the fallback; if both fail → safe default (block publication).
