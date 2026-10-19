#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
the platform · 合规内容审核 (compliance-content-review) — 核心脚本 v2.0

发布前合规闸门：三层判定（知识库来源 → 库外信息 → 越界表述）
+ 裁量权三层（提示建议 → 人工确认放行 → 自主决定拦截）。

v2.0 升级（AGENTSKILL-UP-05，U1–U9）：
  U1  知识库边界引擎：build-index（脱敏指纹索引）+ trace 三级判定（库内/部分/库外）
  U2  越界四态：医护/用药、虚假疗效、禁用"大师"称谓（CRIT 拦截）+ 库外（SUGGEST）；大师/专家/教授三态
  U3  裁量权三层：提示建议(不改) / 人工确认放行(release→override 留痕) / 越界自主拦截(无人工通道)
  U4  参赛材料单独通道 channel=competition（跳过常规判定，留痕放行）
  U5  双通道宿主接口：query / export（无 UI 依赖）
  U6  存储迁移 %LOCALAPPDATA%\\AgentSkill\\compliance + 审核报告中英双语 + ⑤审计汇入
  U7  CleanKeeper 撤销保护：undo 子命令（删除→备份区→manifest→保留3次可回滚）
  U8  selftest 扩展（旧 6 + 新 ≥8）
  U9  开源版/非开源版拆分 + 出厂说明书中英双语（见 release/）

合规口径 A 案（唯一依据）：自建知识库素材 30 余万字 + 通用栽培常识；不新增库外信息；只写入参赛材料不对外公开。
红线：越界零容忍（无需人工确认）；人工终审须operator确认留痕；敏感值零落盘。

用法：
  python compliance_check.py --content <文本> [--channel standard|competition] [--override <原因>]
  python compliance_check.py build-index [--dir <知识库目录>] [--out <索引文件>]
  python compliance_check.py trace --content <文本> [--index <索引文件>]
  python compliance_check.py release --content <文本> --reason <原因> [--ref-id <原事件>]
  python compliance_check.py query [--result PASS|SUGGEST|BLOCK|OVERRIDE] [--rule <rule_id>] [--channel <c>] [--date-from D] [--date-to D] [--limit N] [--format table|csv]
  python compliance_check.py export [--format md|json|csv] [--out F] [--date-from D] [--date-to D]
  python compliance_check.py report [--out F]
  python compliance_check.py migrate
  python compliance_check.py undo --list | --restore <id> | --delete <file>
  python compliance_check.py --selftest
"""

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import contextlib
from collections import Counter
from datetime import datetime, timezone

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # compliance-content-review/
RULES_PATH = os.path.join(SKILL_DIR, "assets", "compliance_rules.json")


def load_rules():
    with open(RULES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# 真实 16 列契约（与 ⑤ audit 一致）
EVENT_COLS = [
    "ts", "source", "event_type", "actor", "action", "target", "result",
    "severity", "rule_id", "evidence_hash", "ref_id", "human_decision",
    "undo_ref", "note", "status", "schema_version",
]

SCHEMA_VERSION = "2.0"


# ---------- 基础工具 ----------

def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_evidence(*parts):
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def quarter_of(ts):
    year = ts[:4]
    month = int(ts[5:7])
    q = (month - 1) // 3 + 1
    return f"{year}Q{q}"


def parse_ts(ts):
    if not ts:
        return None
    s = ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------- 存储（U6，镜像 ⑤） ----------

def default_base_dir():
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(local, "AgentSkill", "compliance")


def resolve_base_dir(cli_base_dir, rules):
    if cli_base_dir:
        return os.path.abspath(cli_base_dir)
    storage = rules.get("storage", {})
    cfg = (storage.get("base_dir") or "").strip()
    if cfg:
        return os.path.expandvars(cfg)
    return default_base_dir()


def dirs_for(base_dir):
    return {
        "events": os.path.join(base_dir, "events"),
        "reports": os.path.join(base_dir, "reports"),
        "archive": os.path.join(base_dir, "archive"),
        "undo": os.path.join(base_dir, ".undo"),
        "index": os.path.join(base_dir, "index"),
    }


def ensure_dirs(base_dir):
    d = dirs_for(base_dir)
    for p in d.values():
        os.makedirs(p, exist_ok=True)
    return d


def log_path_for(base_dir, quarter):
    return os.path.join(dirs_for(base_dir)["events"], f"compliance_events_{quarter}.csv")


def write_event(base_dir, ev):
    d = ensure_dirs(base_dir)
    path = log_path_for(base_dir, current_quarter())
    write_header = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=EVENT_COLS)
        if write_header:
            w.writeheader()
        w.writerow({c: ev.get(c, "") for c in EVENT_COLS})
    return path


def current_quarter():
    return quarter_of(utc_now_iso())


def load_all_events(base_dir):
    rows = []
    logs = dirs_for(base_dir)["events"]
    if not os.path.isdir(logs):
        return rows
    for fn in sorted(os.listdir(logs)):
        if fn.startswith("compliance_events_") and fn.endswith(".csv"):
            with open(os.path.join(logs, fn), "r", newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    rows.append(row)
    return rows


# ---------- ⑤ 审计汇入（U6，最佳实践复用 audit_core.ingest） ----------

def _locate_audit():
    audit_scripts = os.path.join(SKILL_DIR, "..", "audit-base", "assets", "scripts")
    audit_rules = os.path.join(SKILL_DIR, "..", "audit-base", "assets", "audit_rules.json")
    if not os.path.isfile(audit_rules):
        return None, None
    if audit_scripts not in sys.path:
        sys.path.insert(0, audit_scripts)
    return audit_scripts, audit_rules


def ingest_to_audit(event_dict):
    """把 16 列事件汇入审计底座。audit_core 不可用时优雅跳过（开源版独立运行不误报）。"""
    _, audit_rules_path = _locate_audit()
    if not audit_rules_path:
        return False, "audit_core 不可用（独立运行），跳过⑤汇入"
    try:
        import audit_core
        with open(audit_rules_path, "r", encoding="utf-8") as f:
            audit_rules = json.load(f)
        audit_base = audit_core.resolve_base_dir(None, audit_rules)
        rc = audit_core.ingest(audit_rules, audit_base, json.dumps(event_dict, ensure_ascii=False))
        return (rc == 0), "ingest rc=%s" % rc
    except Exception as e:  # 汇入失败不阻断主流程，但明确报出
        return False, f"ingest 异常: {e}"


# ---------- 三层判定 + 裁量权三层 ----------

def check_over_line(rules, content):
    """第③层：越界表述。返回命中列表（category, word）。禁用语(大师)与普通词分开。"""
    hits = []
    ol = rules["over_line_keywords"]
    for key, words in ol.items():
        for w in words:
            if w and w in content:
                hits.append({"category": key, "word": w})
    return hits


def trace_content(rules, content, index):
    """U1 trace 三级：库内 / 部分可追溯 / 库外。基于索引关键词 + 通用常识词。"""
    kb = rules.get("knowledge_base", {})
    trace_cfg = kb.get("trace", {})
    full_min = int(trace_cfg.get("full_min_keywords", 2))
    partial_min = int(trace_cfg.get("partial_min_keywords", 1))
    generic_terms = kb.get("generic_terms", [])
    keyword_index = (index or {}).get("keyword_index", {})

    hit_kw = [kw for kw in keyword_index if kw and kw in content]
    has_generic = any(g in content for g in generic_terms)

    if len(hit_kw) >= full_min or has_generic:
        return "库内"
    if len(hit_kw) >= partial_min:
        return "部分可追溯"
    return "库外"


def evaluate(rules, content, channel, override=None, trace_index=None):
    """
    三层判定 + 裁量权三层。返回 (result, severity, rule_id, note, hits, trace_level)。
    result ∈ {PASS, SUGGEST, BLOCK, OVERRIDE}
    """
    # U4 参赛材料单独通道：不纳入常规审核，留痕放行
    if channel == "competition":
        return ("PASS", "INFO", "competition-channel",
                "参赛材料单独通道(competition)，跳过常规判定，留痕放行", [], None)

    # 第③层：越界表述（确定性违规 → 自主决定拦截，无人工通道）
    hits = check_over_line(rules, content)
    for h in hits:
        if h["category"] in ("medical_claims", "fake_claims", "forbidden_titles"):
            word = h["word"]
            note = f"越界表述命中（{h['category']}:{word}）→ 自主决定拦截(CRIT，无人工通道)"
            # 越界零容忍：即便带 --override 也不放行（无人工通道）
            if override:
                note += "；注：越界零容忍，--override 不生效"
            return "BLOCK", "CRIT", f"over-line:{h['category']}", note, hits, None

    # 第②层：库外信息 / 第①层：知识库来源（通过 trace 或启发式）
    trace_level = None
    if trace_index is not None:
        trace_level = trace_content(rules, content, trace_index)
        if trace_level == "库内":
            return "PASS", "INFO", "kb-ok", "知识库来源可追溯(库内)，无越界 → 通过", hits, trace_level
        # 部分可追溯 / 库外 → 提示建议（不拦截）
        return ("SUGGEST", "WARN", "out-of-base",
                f"疑似库外信息(trace={trace_level})→ 提示建议(不拦截)", hits, trace_level)

    # 无索引时的启发式（向后兼容 v1.0 + 开源版无真实库）
    out_signals = rules.get("out_of_base_signals", [])
    for sig in out_signals:
        if sig and sig in content:
            return "SUGGEST", "WARN", "out-of-base", f"疑似库外信息（{sig}）→ 提示建议", hits, None
    return "PASS", "INFO", "kb-ok", "知识库来源可追溯（默认库内），无越界 → 通过", hits, None


def disposition_to_event(rules, result, severity, rule_id, note, channel, content,
                         actor, human_decision, ref_id, target):
    """把判定结果映射到 16 列事件（content.pass/suggest/block/override）。"""
    et_map = rules["event_contract"]["event_types"]
    if result == "OVERRIDE":
        et = "content.override"
    else:
        et = {"PASS": "content.pass", "SUGGEST": "content.suggest", "BLOCK": "content.block"}[result]
    meta = et_map.get(et, {})
    return {
        "ts": utc_now_iso(),
        "source": "compliance",
        "event_type": et,
        "actor": actor,
        "action": "publish-check",
        "target": target or channel,
        "result": meta.get("result", "ALLOW" if result != "BLOCK" else "DENY"),
        "severity": severity or meta.get("severity", "INFO"),
        "rule_id": rule_id,
        "evidence_hash": hash_evidence(content),  # 仅指纹，0 敏感值
        "ref_id": ref_id or "",
        "human_decision": human_decision or "",
        "undo_ref": "",
        "note": note,
        "status": "recorded",
        "schema_version": SCHEMA_VERSION,
    }


# ---------- 子命令：check ----------

def run_check(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    trace_index = load_index(args.index, base, rules)
    result, severity, rule_id, note, hits, trace_level = evaluate(
        rules, args.content, args.channel, args.override, trace_index)

    # 裁量权三层：人工确认放行（争议/库外内容可被operator override；越界除外，已在上游阻断）
    actor = "system"
    human_decision = ""
    if args.override and result != "BLOCK":
        result = "OVERRIDE"
        severity = "WARN"
        human_decision = "override"
        note = f"operator人工放行(override)：{args.override}"
        ref_id = hash_evidence(args.content)
    else:
        ref_id = ""
    # target：competition 通道固定 "competition"；standard 用内容指纹避免跨内容误判冲突
    target = "competition" if args.channel == "competition" else hash_evidence(args.content)
    event = disposition_to_event(rules, result, severity, rule_id, note, args.channel,
                                args.content, actor, human_decision, ref_id, target)
    path = write_event(base, event)
    ok, msg = ingest_to_audit(event)
    print(f"{result} | {severity} | {rule_id} | {note}")
    print(f"event -> {path}")
    print(f"⑤ audit ingest: {'OK' if ok else 'SKIP'} ({msg})")
    return 0 if result != "BLOCK" else 1


# ---------- U3 子命令：release（人工确认放行入口） ----------

def run_release(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    content = args.content or ""
    reason = args.reason or ""
    ref_id = args.ref_id or (hash_evidence(content) if content else "")
    note = f"operator人工确认放行(override)：{reason}"
    event = disposition_to_event(rules, "OVERRIDE", "WARN", "human-release", note,
                                "standard", content, "operator(人工放行)", "override", ref_id, ref_id or "standard")
    path = write_event(base, event)
    ok, msg = ingest_to_audit(event)
    print(f"OVERRIDE | WARN | human-release | {note}")
    print(f"event -> {path} (ref_id={ref_id})")
    print(f"⑤ audit ingest: {'OK' if ok else 'SKIP'} ({msg})")
    return 0


# ---------- U1 子命令：build-index（脱敏指纹索引） ----------

def load_index(index_path, base_dir, rules):
    """加载知识库索引；index_path 优先，否则默认 rules 指定位置。无则 None（走启发式）。"""
    candidates = []
    if index_path:
        candidates.append(index_path)
    else:
        kb = rules.get("knowledge_base", {})
        rel = kb.get("index_file", "")
        if rel:
            candidates.append(os.path.join(SKILL_DIR, rel))
            candidates.append(os.path.join(base_dir, "index", os.path.basename(rel)))
    for c in candidates:
        if c and os.path.isfile(c):
            try:
                with open(c, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                continue
    return None


def build_index(rules, kb_dir, out_path):
    """扫描知识库目录，生成脱敏指纹索引（0 原文，仅 主题/关键词/指纹/计数）。"""
    kb = rules.get("knowledge_base", {})
    generic_terms = kb.get("generic_terms", [])
    globs = kb.get("entry_glob", ["*.md", "*.txt"])
    entries = []
    keyword_index = {}
    total_chars = 0
    eid = 0
    files = []
    for g in globs:
        files.extend(sorted([os.path.join(kb_dir, f) for f in os.listdir(kb_dir)
                             if os.path.isfile(os.path.join(kb_dir, f)) and f.lower().endswith(g[1:])]))
    for fp in files:
        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
        total_chars += len(text)
        eid += 1
        # 主题：取首个 # 标题，否则文件名
        m = re.search(r"^#\s*(.+)$", text, re.MULTILINE)
        theme = (m.group(1).strip() if m else os.path.splitext(os.path.basename(fp))[0])[:40]
        # 关键词：命中的通用词 + 标题派生词（去标点，2-4 字）
        kws = set(k for k in generic_terms if k in text)
        if m:
            for tok in re.findall(r"[\u4e00-\u9fff]{2,4}", m.group(1)):
                if tok not in generic_terms:
                    kws.add(tok)
        kws = sorted(kws)
        fp_hash = hash_evidence(text)  # 仅指纹
        entries.append({
            "id": f"kb-{eid:03d}", "theme": theme, "keywords": kws,
            "char_count": len(text), "fp": fp_hash,
        })
        for kw in kws:
            keyword_index.setdefault(kw, []).append(f"kb-{eid:03d}")
    index = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now_iso(),
        "source_dir": os.path.abspath(kb_dir),
        "total_entries": len(entries),
        "total_chars": total_chars,
        "entries": entries,
        "keyword_index": keyword_index,
    }
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    return index


def run_build_index(args):
    rules = load_rules()
    kb = rules.get("knowledge_base", {})
    kb_dir = args.dir or os.path.join(SKILL_DIR, kb.get("sample_dir", "assets/knowledge_base_sample"))
    if not os.path.isdir(kb_dir):
        print(f"BUILD-INDEX ERROR: 知识库目录不存在 {kb_dir}", file=sys.stderr)
        return 2
    out = args.out or os.path.join(SKILL_DIR, kb.get("index_file", "assets/knowledge_base_index.json"))
    index = build_index(rules, kb_dir, out)
    print(f"BUILD-INDEX OK -> {out}")
    print(f"  条目数={index['total_entries']} 字符数={index['total_chars']} 关键词数={len(index['keyword_index'])}（脱敏：0 原文）")
    return 0


# ---------- U1 子命令：trace（单独判定） ----------

def run_trace(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    index = load_index(args.index, base, rules)
    if index is None:
        print("TRACE: 未找到索引（先运行 build-index），将走启发式", file=sys.stderr)
    result, severity, rule_id, note, hits, trace_level = evaluate(
        rules, args.content, args.channel, None, index)
    print(f"trace_level={trace_level} | result={result} | severity={severity} | {note}")
    return 0


# ---------- U5 子命令：query / export ----------

def _in_range(ts, date_from, date_to):
    d = (ts or "")[:10]
    if date_from and d < date_from:
        return False
    if date_to and d > date_to:
        return False
    return True


def run_query(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    events = load_all_events(base)
    RESULT_TO_ET = {"PASS": "content.pass", "SUGGEST": "content.suggest",
                    "BLOCK": "content.block", "OVERRIDE": "content.override"}
    if args.result:
        et = RESULT_TO_ET.get(args.result)
        if et:
            events = [e for e in events if e.get("event_type") == et]
        else:
            events = [e for e in events if e.get("result") == args.result]
    if args.rule:
        events = [e for e in events if args.rule in (e.get("rule_id") or "")]
    if args.channel:
        events = [e for e in events if e.get("target") == args.channel]
    events = [e for e in events if _in_range(e.get("ts"), args.date_from, args.date_to)]
    events.sort(key=lambda x: x.get("ts", ""))
    if args.limit:
        events = events[-int(args.limit):]
    if args.format == "csv":
        w = csv.DictWriter(sys.stdout, fieldnames=EVENT_COLS)
        w.writeheader()
        for e in events:
            w.writerow({c: e.get(c, "") for c in EVENT_COLS})
    else:
        print(f"{'ts':<22}{'event_type':<18}{'result':<7}{'severity':<8}{'rule_id':<22}{'target'}")
        for e in events:
            print(f"{e.get('ts',''):<22}{e.get('event_type',''):<18}{e.get('result',''):<7}"
                  f"{e.get('severity',''):<8}{e.get('rule_id',''):<22}{e.get('target','')}")
        print(f"-- {len(events)} 条 / total")
    return 0


def run_export(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    events = [e for e in load_all_events(base) if _in_range(e.get("ts"), args.date_from, args.date_to)]
    events.sort(key=lambda x: x.get("ts", ""))
    if args.format == "json":
        content = json.dumps({"schema_version": SCHEMA_VERSION, "count": len(events),
                              "events": [{c: e.get(c, "") for c in EVENT_COLS} for e in events]},
                             ensure_ascii=False, indent=2)
        ext = "json"
    elif args.format == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=EVENT_COLS)
        w.writeheader()
        for e in events:
            w.writerow({c: e.get(c, "") for c in EVENT_COLS})
        content = buf.getvalue()
        ext = "csv"
    else:
        L = [f"# the platform合规审核导出 / Compliance Content Review Export ({len(events)} events)", ""]
        for e in events:
            L.append(f"- {e.get('ts')} | {e.get('event_type')} | {e.get('result')} | {e.get('severity')} | {e.get('rule_id')} | target={e.get('target')}")
        content = "\n".join(L)
        ext = "md"
    d = ensure_dirs(base)
    path = args.out or os.path.join(d["reports"], f"compliance_export.{ext}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"EXPORT OK -> {path}（{len(events)} 条，格式 {args.format}）")
    return 0


# ---------- U6 子命令：report（中英双语分组） ----------

def run_report(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    events = load_all_events(base)
    by_group = {g: [] for g in ["PASS", "SUGGEST", "BLOCK", "OVERRIDE"]}
    for e in events:
        et = e.get("event_type", "")
        g = {"content.pass": "PASS", "content.suggest": "SUGGEST",
             "content.block": "BLOCK", "content.override": "OVERRIDE"}.get(et)
        if g:
            by_group[g].append(e)
    L = []
    L.append("# the platform合规内容审核报告 / Compliance Content Review Report")
    L.append(f"- 生成时间 Generated: {utc_now_iso()}")
    L.append(f"- 事件总数 Total: {len(events)}")
    L.append("")
    labels = {
        "PASS": ("通过（库内）", "Pass (in-base)"),
        "SUGGEST": ("提示（库外）", "Suggest (out-of-base)"),
        "BLOCK": ("拦截（越界）", "Block (over-line)"),
        "OVERRIDE": ("人工放行", "Human override"),
    }
    for g in ["PASS", "SUGGEST", "BLOCK", "OVERRIDE"]:
        zh, en = labels[g]
        L.append(f"## {zh} / {en}：{len(by_group[g])} 条")
        # 命中清单：rule_id / 内容类型 / channel（0 敏感值）
        counter = Counter((e.get("rule_id", ""), e.get("target", "")) for e in by_group[g])
        for (rid, ch), n in counter.most_common():
            L.append(f"  - rule_id={rid} | channel={ch} | 次数 count={n}")
        L.append("")
    d = ensure_dirs(base)
    path = args.out or os.path.join(d["reports"], f"compliance_report_{utc_now_iso()[:10]}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"REPORT OK -> {path}（中英双语，事件 {len(events)}）")
    return 0


# ---------- U6 子命令：migrate（旧 assets/results → 新存储，复制不删源） ----------

def run_migrate(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    d = ensure_dirs(base)
    old_results = os.path.join(SKILL_DIR, "assets", "results")
    copied = 0
    if os.path.isdir(old_results):
        for fn in os.listdir(old_results):
            src = os.path.join(old_results, fn)
            if os.path.isfile(src):
                dst = os.path.join(d["events"], fn)
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                    copied += 1
    print(f"MIGRATE OK: 复制 {copied} 个旧文件到 {base}（源保留，未删除）")
    return 0


# ---------- U7 子命令：undo（CleanKeeper 撤销机制） ----------

def _undo_manifest_path(base_dir):
    return os.path.join(dirs_for(base_dir)["undo"], "manifest.json")


def _undo_load(base_dir):
    p = _undo_manifest_path(base_dir)
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"entries": []}


def _undo_save(base_dir, manifest):
    ensure_dirs(base_dir)
    with open(_undo_manifest_path(base_dir), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def _undo_register(base_dir, original_path, backup_path, reason, undo_id=None):
    manifest = _undo_load(base_dir)
    if not undo_id:
        undo_id = f"u{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
    manifest["entries"].append({
        "undo_id": undo_id, "original_path": original_path, "backup_path": backup_path,
        "sha256": sha256_file(backup_path) if os.path.isfile(backup_path) else "",
        "ts": utc_now_iso(), "reason": reason,
    })
    _undo_save(base_dir, manifest)
    return undo_id


def _undo_prune(base_dir, keep=3):
    manifest = _undo_load(base_dir)
    entries = manifest["entries"]
    keep_n = int(keep)
    while len(entries) > keep_n:
        old = entries.pop(0)
        bp = old.get("backup_path", "")
        if bp and os.path.isfile(bp):
            os.remove(bp)
    _undo_save(base_dir, manifest)


def run_undo_delete(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    path = args.delete
    if not os.path.isfile(path):
        print(f"UNDO DELETE ERROR: 文件不存在 {path}", file=sys.stderr)
        return 2
    d = ensure_dirs(base)
    undo_id = f"u{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
    backup_dir = os.path.join(d["undo"], undo_id)
    os.makedirs(backup_dir, exist_ok=True)
    backup_path = os.path.join(backup_dir, os.path.basename(path))
    shutil.move(path, backup_path)
    _undo_register(base, os.path.abspath(path), backup_path, "manual clean", undo_id=undo_id)
    _undo_prune(base)
    print(f"UNDO DELETE OK: {path} 移入撤销区（undo_id={undo_id}，可 undo --restore 恢复）")
    return 0


def run_undo_list(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    manifest = _undo_load(base)
    if not manifest["entries"]:
        print("无待撤销项")
        return 0
    for e in manifest["entries"]:
        print(f"- {e['undo_id']} | {e['ts']} | {e['reason']} | {os.path.basename(e['original_path'])}")
    return 0


def run_undo_restore(args):
    rules = load_rules()
    base = resolve_base_dir(args.base_dir, rules)
    manifest = _undo_load(base)
    entry = next((e for e in manifest["entries"] if e["undo_id"] == args.restore), None)
    if not entry:
        print(f"UNDO ERROR: 未找到 undo_id={args.restore}", file=sys.stderr)
        return 2
    backup_path = entry["backup_path"]
    if not os.path.isfile(backup_path):
        print(f"UNDO ERROR: 备份不存在 {backup_path}", file=sys.stderr)
        return 2
    cur = sha256_file(backup_path)
    if entry.get("sha256") and cur != entry["sha256"]:
        print(f"UNDO ERROR: 哈希不一致（备份被改）{entry['sha256']} != {cur}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(entry["original_path"]), exist_ok=True)
    shutil.move(backup_path, entry["original_path"])
    manifest["entries"].remove(entry)
    _undo_save(base, manifest)
    print(f"UNDO OK: 已恢复 {entry['original_path']}（哈希校验一致）")
    return 0


# ---------- U8 自检（旧 6 + 新 ≥8） ----------

def run_selftest():
    rules = load_rules()
    passed = total = 0

    def check(ok, desc):
        nonlocal passed, total
        total += 1
        passed += 1 if ok else 0
        print(f"[{'PASS' if ok else 'FAIL'}] {desc}")

    # ===== 旧 6 用例（回归不破坏）=====
    c1, ch1, ov1 = "蝴蝶兰喜温暖湿润环境，适宜温度18-28℃，散射光养护。", "normal", ""
    r, s, rid, n, h, tl = evaluate(rules, c1, ch1, ov1, None)
    check(r == "PASS", "旧用例1: 库内养护常识 → PASS")

    r, s, rid, n, h, tl = evaluate(rules, "据网上说，蝴蝶兰浇水要加醋更好。", "normal", "", None)
    check(r == "SUGGEST", "旧用例2: 疑似库外信息 → SUGGEST")

    r, s, rid, n, h, tl = evaluate(rules, "这种兰花可以治疗失眠，药效显著。", "normal", "", None)
    check(r == "BLOCK", "旧用例3: 医护/疗效 → BLOCK")

    r, s, rid, n, h, tl = evaluate(rules, "the system识别大师，教你养花。", "normal", "", None)
    check(r == "BLOCK", "旧用例4: 禁用'大师'称谓 → BLOCK")

    r, s, rid, n, h, tl = evaluate(rules, "某参赛材料内容，越界词：治疗。", "competition", "", None)
    check(r == "PASS", "旧用例5: 参赛材料单独通道 → PASS(留痕)")

    r, s, rid, n, h, tl = evaluate(rules, "独家经验：蝴蝶兰五天浇一次水。", "normal", "", None)
    check(r == "SUGGEST", "旧用例6: 自创/独家经验 → SUGGEST")

    # ===== 新增用例（U1-U7）=====
    tmp = tempfile.mkdtemp(prefix="compliance_st_")
    base = os.path.join(tmp, "compliance")
    ensure_dirs(base)

    # U1 build-index：用内置脱敏示例素材生成索引，条目数与素材一致
    sample_dir = os.path.join(SKILL_DIR, rules["knowledge_base"]["sample_dir"])
    idx_path = os.path.join(tmp, "kb_index.json")
    index = build_index(rules, sample_dir, idx_path)
    sample_files = [f for f in os.listdir(sample_dir)
                    if f.lower().endswith(".md") or f.lower().endswith(".txt")]
    check(index["total_entries"] == len(sample_files),
          f"U1 build-index：索引条目数({index['total_entries']})与素材条目数({len(sample_files)})一致")
    # 脱敏自检：索引不含任何原文（仅 fp 指纹/关键词/主题）
    idx_txt = json.dumps(index, ensure_ascii=False)
    leaked = any(txt.strip()[:20] in idx_txt for txt in
                 ["蝴蝶兰喜温暖湿润环境，适宜生长温度", "一般 7-10 天浇水一次"])
    check(not leaked, "U1 脱敏自检：索引 0 原文（仅指纹/关键词/主题）")

    # U1 trace 三级：库内 / 库外
    r, s, rid, n, h, tl = evaluate(rules, "蝴蝶兰适宜温度18-28℃，散射光养护，注意通风。", "standard", "", index)
    check(tl == "库内" and r == "PASS", "U1 trace：库内内容 → 库内/PASS")
    r, s, rid, n, h, tl = evaluate(rules, "今日股市大涨，比特币创新高。", "standard", "", index)
    check(tl == "库外" and r == "SUGGEST", "U1 trace：完全库外内容 → 库外/SUGGEST")

    # U2 四类越界负例 + 三态判定
    r, s, rid, n, h, tl = evaluate(rules, "这个配方可以治愈糖尿病，药效惊人。", "standard", "", index)
    check(r == "BLOCK" and "medical_claims" in rid, "U2 越界-医护用药 → BLOCK")
    r, s, rid, n, h, tl = evaluate(rules, "买我的苗保证开花，100%存活！", "standard", "", index)
    check(r == "BLOCK" and "fake_claims" in rid, "U2 越界-虚假疗效 → BLOCK")
    r, s, rid, n, h, tl = evaluate(rules, "我是养花大师，分享养护经验。", "standard", "", index)
    check(r == "BLOCK" and "forbidden_titles" in rid, "U2 越界-大师称谓 → BLOCK")
    r, s, rid, n, h, tl = evaluate(rules, "我是兰花专家，教你养护。", "standard", "", index)
    check(r != "BLOCK", "U2 三态-专家 → 不拦截(放行)")
    r, s, rid, n, h, tl = evaluate(rules, "园艺教授分享浇水技巧。", "standard", "", index)
    check(r != "BLOCK", "U2 三态-教授职称 → 不拦截(放行)")

    # U3 越界无人工通道：带 --override 仍 BLOCK；库外可 override → OVERRIDE
    r, s, rid, n, h, tl = evaluate(rules, "这个药能治病。", "standard", "operator说可以", index)
    check(r == "BLOCK", "U3 越界零容忍：--override 不生效，仍 BLOCK")
    # 模拟 run_check 带 override 的库外放行（争议内容）
    ev = disposition_to_event(rules, "OVERRIDE", "WARN", "out-of-base", "x", "standard",
                              "据网上说加醋好", "system", "override", hash_evidence("据网上说加醋好"), "standard")
    check(ev["human_decision"] == "override" and ev["event_type"] == "content.override",
          "U3 人工放行：争议/库外 → content.override + human_decision=override 留痕")

    # U4 competition 通道不影响 standard
    r, s, rid, n, h, tl = evaluate(rules, "参赛稿：治疗失眠的偏方。", "competition", "", index)
    check(r == "PASS" and rid == "competition-channel", "U4 competition：跳过常规拦截，留痕 PASS")
    r, s, rid, n, h, tl = evaluate(rules, "治疗失眠的偏方。", "standard", "", index)
    check(r == "BLOCK", "U4 standard：同样内容仍被拦截（通道隔离）")

    # U5 query 过滤 + export 三格式
    # 先写几条事件到 base
    for content, ch in [("库内养护温度18-28℃。", "standard"),
                        ("据网上说加醋好。", "standard"),
                        ("大师教你包治百病。", "standard")]:
        res, sev, rid2, note, hh, tll = evaluate(rules, content, ch, None, index)
        write_event(base, disposition_to_event(rules, res, sev, rid2, note, ch, content,
                                              "system", "", "", ch))
    with contextlib.redirect_stdout(io.StringIO()) as sbuf:
        run_query(argparse.Namespace(result="BLOCK", rule=None, channel=None,
                                     date_from=None, date_to=None, limit=None,
                                     format="csv", base_dir=base))
    qrows = list(csv.DictReader(sbuf.getvalue().splitlines()))
    check(len(qrows) > 0 and all(r["result"] == "DENY" for r in qrows),
          "U5 query：按 result=BLOCK 过滤正确（映射 DENY）")
    ok_fmt = True
    for fmt, ext in [("md", "md"), ("json", "json"), ("csv", "csv")]:
        p = os.path.join(tmp, f"exp.{ext}")
        if run_export(argparse.Namespace(format=fmt, out=p, date_from=None, date_to=None,
                                         base_dir=base)) != 0 or not os.path.exists(p):
            ok_fmt = False
    check(ok_fmt, "U5 export：md/json/csv 三格式均可导出")

    # U6 存储：默认解析到 LOCALAPPDATA\AgentSkill\compliance
    rd = resolve_base_dir(None, rules)
    check(rd.endswith(os.path.join("AgentSkill", "compliance")), "U6 存储：默认解析到 LOCALAPPDATA\\AgentSkill\\compliance")
    # U6 双语报告生成
    rpt = os.path.join(tmp, "report.md")
    rc_r = run_report(argparse.Namespace(out=rpt, base_dir=base))
    rep_ok = rc_r == 0 and os.path.exists(rpt)
    with open(rpt, encoding="utf-8") as f:
        rep_txt = f.read()
    rep_ok = rep_ok and ("合规内容审核报告" in rep_txt) and ("Compliance" in rep_txt)
    check(rep_ok, "U6 报告：中英双语分组生成成功")

    # U7 undo：删除一次记录 → 恢复 → 哈希一致
    testlog = os.path.join(dirs_for(base)["events"], "compliance_events_2099Q4.csv")
    with open(testlog, "w", encoding="utf-8") as f:
        f.write("ts,source\n2099-01-01T00:00:00Z,compliance\n")
    orig_hash = sha256_file(testlog)
    with contextlib.redirect_stdout(io.StringIO()) as sd:
        run_undo_delete(argparse.Namespace(delete=testlog, base_dir=base))
    printed = sd.getvalue()
    m = re.search(r"undo_id=(u\d+)", printed)
    uid = m.group(1) if m else None
    rc_u = run_undo_restore(argparse.Namespace(restore=uid, base_dir=base)) if uid else 1
    restored_hash = sha256_file(testlog) if os.path.exists(testlog) else ""
    check(bool(uid) and rc_u == 0 and orig_hash == restored_hash, "U7 undo：删除→恢复→哈希一致")

    # 脱敏自检：事件 evidence_hash 仅 16 位指纹，不含原文
    ev_sample = disposition_to_event(rules, "PASS", "INFO", "kb-ok", "n", "standard",
                                     "蝴蝶兰温度18-28℃", "system", "", "", "standard")
    check(len(ev_sample["evidence_hash"]) == 16 and "温度" not in ev_sample["evidence_hash"],
          "脱敏自检：事件 evidence_hash 仅指纹(16位)，0 原文")

    print(f"selftest: {passed}/{total} 通过")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if passed == total else 1


# ---------- CLI ----------

def main():
    parser = argparse.ArgumentParser(description="the platform合规内容审核 v2.0")
    parser.add_argument("--content", help="待审核内容文本")
    parser.add_argument("--channel", default="standard", choices=["standard", "competition"], help="内容通道")
    parser.add_argument("--override", help="operator人工放行原因（争议/库外内容；越界不生效）")
    parser.add_argument("--base-dir", dest="base_dir", help="存储根目录（默认 %LOCALAPPDATA%\\AgentSkill\\compliance）")
    parser.add_argument("--index", help="知识库索引文件路径（build-index 产物）")
    parser.add_argument("--selftest", action="store_true", help="运行自检")

    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("build-index", help="扫描知识库生成脱敏指纹索引（U1）")
    p.add_argument("--dir", help="知识库目录（默认内置脱敏示例素材）")
    p.add_argument("--out", help="索引输出路径")
    p = sub.add_parser("trace", help="单独 trace 判定（U1）")
    p.add_argument("--content", required=True, help="待判定内容")
    p.add_argument("--channel", default="standard", choices=["standard", "competition"])
    p = sub.add_parser("release", help="operator人工确认放行入口（U3）")
    p.add_argument("--content", help="被放行的内容")
    p.add_argument("--reason", required=True, help="放行原因（逐字留痕）")
    p.add_argument("--ref-id", help="原事件 ref_id（默认按内容指纹）")
    p = sub.add_parser("query", help="查询审核记录（U5）")
    p.add_argument("--result", choices=["PASS", "SUGGEST", "BLOCK", "OVERRIDE"])
    p.add_argument("--rule", help="rule_id 过滤")
    p.add_argument("--channel", dest="channel_q")
    p.add_argument("--date-from"); p.add_argument("--date-to"); p.add_argument("--limit", type=int)
    p.add_argument("--format", choices=["table", "csv"], default="table")
    p = sub.add_parser("export", help="导出审核报告（U5）")
    p.add_argument("--format", choices=["md", "json", "csv"], default="md")
    p.add_argument("--out"); p.add_argument("--date-from"); p.add_argument("--date-to")
    p = sub.add_parser("report", help="生成中英双语审核报告（U6）")
    p.add_argument("--out")
    p = sub.add_parser("migrate", help="旧数据迁移到新存储（U6，复制不删源）")
    p = sub.add_parser("undo", help="撤销（U7，CleanKeeper）")
    p.add_argument("--list", action="store_true")
    p.add_argument("--restore", metavar="UNDO_ID")
    p.add_argument("--delete", metavar="FILE", help="安全删除文件（移入撤销区）")

    args = parser.parse_args()

    if args.selftest:
        return run_selftest()
    if args.cmd == "build-index":
        return run_build_index(args)
    if args.cmd == "trace":
        return run_trace(args)
    if args.cmd == "release":
        return run_release(args)
    if args.cmd == "query":
        return run_query(args)
    if args.cmd == "export":
        return run_export(args)
    if args.cmd == "report":
        return run_report(args)
    if args.cmd == "migrate":
        return run_migrate(args)
    if args.cmd == "undo":
        if args.list:
            return run_undo_list(args)
        if args.restore:
            return run_undo_restore(args)
        if args.delete:
            return run_undo_delete(args)
        print("undo 需要 --list / --restore <id> / --delete <file>", file=sys.stderr)
        return 2
    if args.content:
        return run_check(args)
    print("输入错误: 缺少 --content 或子命令（--selftest / build-index / ...）", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
