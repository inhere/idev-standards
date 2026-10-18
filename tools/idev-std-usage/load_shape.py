"""Load bytes by task combination, short requests with large payloads, domain-rule share (read-only)."""
import collections, glob, json, os, re, sys, time
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 14
root = os.path.expandvars(r"%USERPROFILE%\.codex\sessions")
cutoff = time.time() - DAYS * 86400
files = [f for f in glob.glob(root + r"\**\*.jsonl", recursive=True) if os.path.getmtime(f) >= cutoff]
SEC = re.compile(rb"<!-- BEGIN IDEV-STD SEMANTIC RESOURCE (\S+) (\S+) (sha256:[0-9a-f]{64}) -->\n")
DOMAIN = ("pack/", "rules-go.md")  # language modules and external rule-pack resources
dom_rows = []
anom = []; combos = collections.defaultdict(list); ntasks = collections.Counter(); rows = []
res_freq = collections.Counter(); res_bytes = {}; seen_payload = set()
def short(t, n): return re.sub(r"\s+", " ", t or "").strip()[:n]
for f in files:
    last_user = ""
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try: obj = json.loads(line)
            except ValueError: continue
            p = obj.get("payload") or {}
            item = p.get("item") if isinstance(p, dict) else None
            if isinstance(item, dict) and item.get("type") == "UserMessage":
                last_user = " ".join(c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict)); continue
            if not isinstance(item, dict) or item.get("type") != "CommandExecution" or item.get("status") not in ("completed", "failed"):
                continue
            cmd = " ".join(item.get("command") or [])
            if not re.search(r"(idev-?std|standards\.py)\S*\s+load", cmd) or "--help" in cmd:
                continue
            out = item.get("stdout") or ""
            rec = None
            for m in re.finditer(r"\{[^\n]*\"delivery_contract\"[^\n]*\}", out):
                try: rec = json.loads(m.group(0)); break
                except ValueError: pass
            if rec is None:
                if out.lstrip().startswith("<!-- BEGIN IDEV-STD"):
                    anom.append({"file": os.path.basename(f), "cmd": short(cmd, 400), "exit": item.get("exit_code"),
                                 "head": short(out[:200], 200), "len": len(out), "has_receipt_word": "payload_sha256" in out})
                continue
            tasks = re.findall(r"--task[ =]+['\"]?([\w-]+)", cmd)
            key = ("M " if "--mutating" in cmd else "  ") + "+".join(sorted(set(tasks)))
            b = rec.get("payload_bytes", 0); rc = rec.get("resource_count", 0)
            combos[key].append((b, rc)); ntasks[len(set(tasks))] += 1
            rows.append((len(last_user), b, rc, key, short(last_user, 70)))
            dom = None
            pp = rec.get("payload_path"); ws = re.search(r"--workspace[ =]+['\"]?([^'\"\s]+)", cmd)
            wsp = ws.group(1) if ws else (item.get("cwd") or "").replace("file:///", "")
            if pp and rec.get("status") == "FULL" and (wsp, pp) not in seen_payload:
                seen_payload.add((wsp, pp))
                try:
                    raw = open(os.path.join(wsp, pp), "rb").read()
                    heads = list(SEC.finditer(raw))
                    dom_b = 0
                    for i, m in enumerate(heads):
                        end = heads[i + 1].start() if i + 1 < len(heads) else len(raw)
                        path = m.group(2).decode()
                        path = "local:" + os.path.basename(path) if m.group(1) == b"local_context" else path
                        res_freq[path] += 1; res_bytes[path] = end - m.start()
                        if any(x in path for x in DOMAIN): dom_b += end - m.start()
                    dom_rows.append((key, len(raw), dom_b))
                except OSError:
                    pass
print("## 只有正文、无 receipt 的 load 样本")
print(f"- 共 {len(anom)} 次")
for a in anom[:6]:
    print(f"- {a['file']} exit={a['exit']} len={a['len']} 含payload_sha256={a['has_receipt_word']}\n    cmd: {a['cmd']}")
print("\n## 每次 load 的 task 数分布"); [print(f"- {k} 个 task: {v}") for k, v in sorted(ntasks.items())]
print("\n## task 组合（前 20，M=--mutating）：次数 / 平均字节 / 平均资源数")
for k, v in sorted(combos.items(), key=lambda kv: -len(kv[1]))[:20]:
    print(f"- {len(v):3d} × {k}: {sum(x for x,_ in v)//len(v)}B / {sum(y for _,y in v)/len(v):.1f}")
print("\n## 短请求（用户消息 1–60 字）却加载 ≥30KB 的样本")
small = [r for r in rows if 0 < r[0] <= 60 and r[1] >= 30000]
print(f"- {len(small)}/{len(rows)} 次")
for r in small[:12]: print(f"- {r[1]}B/{r[2]}res {r[3]} ← 「{r[4]}」")
print("\n## 字节分布"); bs = sorted(r[1] for r in rows)
if bs: print(f"- n={len(bs)} p50={bs[len(bs)//2]} p90={bs[int(len(bs)*.9)]} max={bs[-1]}")
print("\n## 领域规则（Profile 中间件/语言）占比，按 task 组合")
agg = collections.defaultdict(lambda: [0,0,0])
for k, tot, d in dom_rows:
    a = agg[k]; a[0] += 1; a[1] += tot; a[2] += d
for k, (n, tot, d) in sorted(agg.items(), key=lambda kv: -kv[1][2])[:12]:
    print(f"- {n:3d} × {k}: 领域 {d//n}B / 总 {tot//n}B = {d/max(tot,1):.0%}")
tn = sum(a[1] for a in agg.values()); td = sum(a[2] for a in agg.values())
print(f"- 合计领域占比 {td/max(tn,1):.0%}（去重 payload {len(dom_rows)} 份）")
print("\n## 资源出现频次与单份字节（仍在磁盘的 payload，前 30）")
for k, v in res_freq.most_common(30): print(f"- {v:3d} × {res_bytes[k]:6d}B {k}")
