# Content Compliance · Content Compliance (compliance-content-review) v2.0

A core Skill (P0 contract layer) of the This Security Agent: a pre-publication compliance gate. It keeps care advice, knowledge-base material, and published content within the defined compliance baseline (self-built knowledge base + general cultivation common sense) — no out-of-base claims, no out-of-bounds expressions.

## Capabilities (U1–U7 upgrade)

- **Three-layer judgment**: provenance (trace in-base / partial / out-of-base) → out-of-base info → out-of-bounds expression.
- **Three-tier discretion**: suggest (out-of-base, no rewrite) / human-confirmed release (operator override with logged reason) / autonomous block (out-of-bounds, zero tolerance, no human channel).
- **Four out-of-bounds states** (reproducible): medical/drug / false efficacy / forbidden "master" title (block, CRIT) + out-of-base info (suggest); "master" blocks, "expert"/"professor"/"researcher" pass.
- **Knowledge-base boundary engine** (U1): `build-index` redacted fingerprint index + `trace` three-level verdict.
- **Competition-only channel** (U4): `--channel competition` skips routine checks, logged separately.
- **Dual-channel interface** (U5): `query` / `export` (md/json/csv, no UI dependency).
- **Storage & reports** (U6): `%LOCALAPPDATA%\AgentSkill\compliance\` + bilingual grouped report + ⑤ audit ingestion.
- **Undo protection** (U7): `undo` (CleanKeeper-style: backup area + manifest, last 3 rollback points).
- **Zero sensitive data at rest**.

## Structure

```
compliance-content-review/
├── SKILL.md                     # skill spec + three-layer judgment + discretion + dual channel
├── README.md                    # this file
├── assets/
│   ├── compliance_rules.json    # out-of-bounds / channels / trace thresholds / storage (reproducible)
│   ├── knowledge_base_sample/   # built-in redacted sample corpus (dev / selftest)
│   └── scripts/
│       └── compliance_check.py  # v2.0 core script (U1–U7)
```

## Usage

```bash
# Review content (standard channel)
python compliance_check.py --content <text> [--channel standard|competition] [--override <reason>]

# Knowledge-base boundary engine
python compliance_check.py build-index [--dir <kb dir>] [--out <index>]
python compliance_check.py trace --content <text> [--index <index>]

# Operator human-confirmed release (U3)
python compliance_check.py release --content <text> --reason <reason> [--ref-id <event>]

# Dual-channel interface (U5)
python compliance_check.py query [--result PASS|SUGGEST|BLOCK|OVERRIDE] [--format table|csv]
python compliance_check.py export [--format md|json|csv] [--out F]

# Report / migrate / undo / selftest
python compliance_check.py report [--out F]
python compliance_check.py migrate
python compliance_check.py undo --list | --restore <id> | --delete <file>
python compliance_check.py --selftest
```

## Results

| Result | Event type | Meaning | Action |
|---|---|---|---|
| PASS | content.pass | in-base, no out-of-bounds | release (ALLOW) |
| SUGGEST | content.suggest | suspected out-of-base | suggest edit (no block, ALLOW) |
| BLOCK | content.block | out-of-bounds (medical/efficacy/master) | autonomous block (DENY, CRIT, no human channel) |
| OVERRIDE | content.override | operator human-confirmed release | ALLOW, human_decision=override, reason in note |

## Red lines

Knowledge-base baseline only / zero tolerance for out-of-bounds (no human confirmation) / competition-only channel (never external) / human final review (AI suggests/blocks only) / zero sensitive data at rest / AI offers popular-science consultation only, never professional medical practice.

## Versions

- v1.0.0 (2026-10-17): initial local package.
- v2.0.0 (2026-10-19): U1 boundary engine + U2 four out-of-bounds states + U3 discretion + U4 competition channel + U5 dual-channel interface + U6 storage/bilingual report/⑤ ingestion + U7 undo + U8 selftest (25/25) + U9 open-source/internal split.
