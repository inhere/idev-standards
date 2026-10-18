"""Same-session FULL/STALE rereads with a resident hint, and the bytes a delta would save (read-only)."""
import collections, glob, json, os, re, sys, time

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 14
root = os.path.expandvars(r"%USERPROFILE%\.codex\sessions")
cutoff = time.time() - DAYS * 86400
files = [f for f in glob.glob(root + r"\**\*.jsonl", recursive=True) if os.path.getmtime(f) >= cutoff]
SEC = re.compile(rb"<!-- BEGIN IDEV-STD SEMANTIC RESOURCE (\S+) (\S+) (sha256:[0-9a-f]{64}) -->\n(.*?)<!-- END IDEV-STD SEMANTIC RESOURCE -->\n", re.S)
HINT = re.compile(r"--resident-delivery-id[ =]+['\"]?(s2:[A-Za-z0-9_-]{22})")

def ws_from(cmd, cwd):
    m = re.search(r"--workspace[ =]+['\"]?([^'\"\s]+)", cmd)
    p = m.group(1) if m else (cwd or "").replace("file:///", "")
    return p.replace("/", "\\")

def sections(ws, did):
    try:
        raw = open(os.path.join(ws, "tmp", "idev-std", "d", did[3:], "payload.md"), "rb").read()
    except OSError:
        return None
    return {(m.group(1), m.group(2), m.group(3)): len(m.group(0)) for m in SEC.finditer(raw)}

def manifest(ws, did):
    try:
        return json.load(open(os.path.join(ws, "tmp", "idev-std", "d", did[3:], "manifest.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None

stats = collections.Counter()
per_session = []
ws_counter = collections.Counter()
for f in files:
    s = collections.Counter(); stale_full = 0; full_bytes = 0; delta_bytes = 0; delta_known = 0; loads = 0
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"CommandExecution"' not in line or "load" not in line:
                continue
            try:
                item = json.loads(line)["payload"]["item"]
            except (ValueError, KeyError, TypeError):
                continue
            if item.get("type") != "CommandExecution" or item.get("status") not in ("completed", "failed"):
                continue
            cmd = " ".join(item.get("command") or [])
            if not re.search(r"(idev-?std|standards\.py)\S*\s+load", cmd):
                continue
            if "--help" in cmd:
                s["help"] += 1; continue
            loads += 1
            out = item.get("stdout") or ""
            rec = None
            for m in re.finditer(r"\{[^\n]*\"delivery_contract\"[^\n]*\}", out):
                try:
                    rec = json.loads(m.group(0)); break
                except ValueError:
                    pass
            if rec is None:
                s["no_receipt"] += 1; continue
            st = rec.get("status"); rs = rec.get("resident_state")
            s[f"{st}/{rs}"] += 1
            hint = HINT.search(cmd)
            ws = ws_from(cmd, item.get("cwd"))
            ws_counter[ws] += 1
            if st == "FULL":
                full_bytes += rec.get("payload_bytes", 0)
            if st == "FULL" and rs == "STALE" and hint:
                stale_full += 1
                base_m, tgt_m = manifest(ws, hint.group(1)), manifest(ws, rec["delivery_id"])
                same = bool(base_m and base_m.get("thinking_mode") == (tgt_m or {}).get("thinking_mode")
                            and base_m.get("resource_reuse_domain_digest") == rec.get("resource_reuse_domain_digest"))
                s["stale_same_domain" if same else "stale_other_domain"] += 1
                tgt = sections(ws, rec["delivery_id"]); base = sections(ws, hint.group(1))
                if same and tgt is not None and base is not None:
                    delta_known += 1
                    full_b = sum(tgt.values())
                    new_b = sum(v for k, v in tgt.items() if k not in base)
                    delta_bytes += full_b - new_b
    if loads:
        for k, v in s.items():
            stats[k] += v
        stats["sessions_with_load"] += 1
        if stale_full:
            stats["sessions_with_stale_full"] += 1
        per_session.append({"file": os.path.basename(f), "loads": loads, "stale_full": stale_full,
                            "full_bytes": full_bytes, "saved_bytes_known": delta_bytes, "delta_known": delta_known,
                            "help": s["help"], "no_receipt": s["no_receipt"]})
stats["sessions_total"] = len(files)
stale_sessions = [p for p in per_session if p["stale_full"]]
print(f"# T1 Codex 会话切换实测（最近 {DAYS} 天，宿主 ~/.codex/sessions）\n")
print("## 汇总\n")
for k in sorted(stats):
    print(f"- {k}: {stats[k]}")
saved = sum(p["saved_bytes_known"] for p in stale_sessions)
full_total = sum(p["full_bytes"] for p in per_session)
known = sum(p["delta_known"] for p in stale_sessions)
print(f"- FULL 交付总字节: {full_total}")
print(f"- 可算出 delta 的 STALE 次数: {known}，可省字节合计: {saved}")
if stale_sessions:
    print(f"- STALE 会话占比: {len(stale_sessions)}/{len(per_session)} = {len(stale_sessions)/len(per_session):.0%}")
    print(f"- STALE 会话平均可省: {saved/len(stale_sessions):.0f} B（仅计 payload 仍在磁盘、可复算的部分）")
print("\n## 工作区分布\n")
for ws, n in ws_counter.most_common(12):
    print(f"- {ws}: {n}")
print("\n## STALE 最多的会话（前 10）\n")
for p in sorted(stale_sessions, key=lambda p: -p["stale_full"])[:10]:
    print(f"- {p['file']}: loads={p['loads']} stale_full={p['stale_full']} saved≈{p['saved_bytes_known']}B help={p['help']} no_receipt={p['no_receipt']}")
