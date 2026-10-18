"""Read-only: which task names Codex passes to idevstd load/resolve, and outcomes."""
import collections, glob, json, os, re, sys, time
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 14
CATALOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plugins", "inhere-dev-standards", "standards-catalog.json")
catalog = json.load(open(CATALOG, encoding="utf-8"))
canon = {task for module in catalog["modules"].values() for task in module.get("load_for", [])}
alias = {key: value["canonical_task"] for key, value in catalog["task_aliases"].items()}
root = os.path.expandvars(r"%USERPROFILE%\.codex\sessions")
cutoff = time.time() - DAYS * 86400
files = [f for f in glob.glob(root + r"\**\*.jsonl", recursive=True) if os.path.getmtime(f) >= cutoff]
raw = collections.Counter(); flag = collections.Counter(); outcome = collections.defaultdict(collections.Counter)
canon_cnt = collections.Counter(); combos = collections.Counter(); sess_tasks = collections.defaultdict(set)
first_task = collections.Counter(); msgs = collections.defaultdict(list)
for f in files:
    last_user = ""
    for line in open(f, encoding="utf-8", errors="replace"):
        if '"UserMessage"' not in line and '"CommandExecution"' not in line:
            continue
        try: item = json.loads(line)["payload"]["item"]
        except (ValueError, KeyError, TypeError): continue
        if not isinstance(item, dict): continue
        if item.get("type") == "UserMessage":
            last_user = " ".join(x.get("text", "") for x in item.get("content") or [] if isinstance(x, dict)); continue
        if item.get("type") != "CommandExecution" or item.get("status") not in ("completed", "failed"): continue
        cmd = " ".join(item.get("command") or [])
        m = re.search(r"(idev-?std|standards\.py)\S*\s+(load|resolve)\b", cmd)
        if not m or "--help" in cmd: continue
        pairs = re.findall(r"(--task(?:-class)?)[ =]+['\"]?([\w.-]+)", cmd)
        out = (item.get("stdout") or "") + (item.get("stderr") or "")
        ok = item.get("exit_code") in (0, None) and "error:" not in out and "TASK_CLASS_UNSAFE_UNKNOWN" not in out
        names = []
        for fl, v in pairs:
            raw[v] += 1; flag[fl] += 1
            kind = "canonical" if v in canon else ("alias→" + alias[v] if v in alias else "unknown")
            outcome[v]["ok" if ok else "fail"] += 1; outcome[v][kind] += 1
            names.append(alias.get(v, v))
        cn = sorted(set(names))
        for n in cn: canon_cnt[n] += 1
        combos["+".join(cn) or "(none)"] += 1
        if m.group(2) == "load":
            sess_tasks[f].update(cn)
            if len(msgs[tuple(cn)]) < 3 and 0 < len(last_user.strip()) <= 120:
                msgs[tuple(cn)].append(re.sub(r"\s+", " ", last_user).strip()[:90])
print(f"# Codex 传入的任务名（最近 {DAYS} 天，load+resolve）\n")
print(f"- 参数形式: " + ", ".join(f"{k} {v}" for k, v in flag.items()))
print("\n## 原始任务名（次数 / 归类 / 成功:失败）")
for v, n in raw.most_common():
    o = outcome[v]; kind = next(k for k in o if k not in ("ok", "fail"))
    print(f"- {n:4d} × `{v}` — {kind} — {o['ok']}:{o['fail']}")
print("\n## 归一后的任务出现次数")
for v, n in canon_cnt.most_common(): print(f"- {n:4d} × {v}")
print("\n## 归一后的组合（前 25）及样例请求")
for k, n in combos.most_common(25):
    ex = msgs.get(tuple(k.split("+")) if k != "(none)" else tuple(), [])
    print(f"- {n:4d} × {k}" + ("".join(f"\n    「{e}」" for e in ex[:2])))
print(f"\n## 每会话用到的不同任务数")
d = collections.Counter(len(s) for s in sess_tasks.values())
for k in sorted(d): print(f"- {k} 种: {d[k]} 个会话")
