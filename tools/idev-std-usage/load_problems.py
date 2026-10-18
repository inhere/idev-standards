"""--help calls, loads without a receipt, and hint-less repeat FULL loads (read-only)."""
import collections, glob, json, os, re, sys, time
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 14
root = os.path.expandvars(r"%USERPROFILE%\.codex\sessions")
cutoff = time.time() - DAYS * 86400
files = [f for f in glob.glob(root + r"\**\*.jsonl", recursive=True) if os.path.getmtime(f) >= cutoff]
noreceipt = collections.Counter(); help_prev = collections.Counter(); help_cmd = collections.Counter()
repeat = collections.Counter(); repeat_bytes = 0; samples = {}
args_seen = collections.Counter()
def norm(t):
    t = re.sub(r"s2:[A-Za-z0-9_-]{22}", "<id>", t); t = re.sub(r"[A-Z]:\\[^\s'\"]+|/[a-z]/[^\s'\"]+", "<path>", t)
    return re.sub(r"\s+", " ", t).strip()[:160]
for f in files:
    prev = None; seen = {}
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"CommandExecution"' not in line:
                continue
            try:
                item = json.loads(line)["payload"]["item"]
            except (ValueError, KeyError, TypeError):
                continue
            if item.get("type") != "CommandExecution" or item.get("status") not in ("completed", "failed"):
                continue
            cmd = " ".join(item.get("command") or [])
            out = (item.get("stdout") or "") + (item.get("stderr") or "")
            is_std = re.search(r"(idev-?std|standards\.py)\S*\s+(load|probe|resolve|which|doctor)", cmd)
            if is_std and "--help" in cmd:
                help_cmd[norm(re.sub(r".*?((idev-?std|standards\.py)\S*\s+\w+).*", r"\1", cmd))] += 1
                help_prev["prev_failed" if prev and prev[1] else ("prev_ok:" + prev[0] if prev else "first_cmd")] += 1
            elif is_std and re.search(r"\sload", cmd):
                for a in re.findall(r"(--[a-z-]+)", cmd):
                    args_seen[a] += 1
                rec = None
                for m in re.finditer(r"\{[^\n]*\"delivery_contract\"[^\n]*\}", out):
                    try: rec = json.loads(m.group(0)); break
                    except ValueError: pass
                if rec is None:
                    err = re.search(r"(IDEV_STD_\w+|[A-Z_]{6,}_[A-Z_]+|error: [^\n]+|Error[^\n]*)", out)
                    key = norm(err.group(0)) if err else ("EMPTY" if not out.strip() else norm(out.splitlines()[0]))
                    noreceipt[key] += 1; samples.setdefault(key, norm(cmd))
                else:
                    ws = rec.get("resolution_scope_digest", "")[:0] + str(rec.get("resource_reuse_domain_digest"))
                    if rec.get("status") == "FULL" and rec.get("resident_state") == "NONE":
                        k = (ws, rec.get("payload_sha256"))
                        if k in seen:
                            repeat["same_payload_again"] += 1; repeat_bytes += rec.get("payload_bytes", 0)
                        elif any(s[0] == ws for s in seen):
                            repeat["same_domain_new_set_no_hint"] += 1
                        else:
                            repeat["first_in_domain"] += 1
                        seen[k] = 1
            if is_std:
                prev = (("help" if "--help" in cmd else "std"), item.get("status") == "failed" or bool(item.get("exit_code")))
            else:
                prev = ("other", item.get("status") == "failed" or bool(item.get("exit_code")))
print("## 无 receipt 的 load（按首个错误归类）")
for k, v in noreceipt.most_common(15): print(f"- {v} × {k}\n    例: {samples[k]}")
print("\n## --help 调用（子命令）"); [print(f"- {v} × {k}") for k, v in help_cmd.most_common(8)]
print("\n## --help 前一条命令"); [print(f"- {v} × {k}") for k, v in help_prev.most_common(8)]
print("\n## 无 hint 的 FULL/NONE 分类"); [print(f"- {v} × {k}") for k, v in repeat.most_common()]
print(f"- same_payload_again 重读字节: {repeat_bytes}")
print("\n## load 参数出现次数"); [print(f"- {v} × {k}") for k, v in args_seen.most_common(15)]
