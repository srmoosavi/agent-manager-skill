"""Run work packages on workers, and keep a ledger of calls (stdlib only).

  delegate.py run --worker ID --brief FILE|- [--cwd DIR] [--file PATH ...] [--model M] [--out FILE]
                  [--timeout SEC] [--package NAME] [--edit] [--print] [--max-tokens N] [--dry-run]
      --brief -      read the brief from stdin
      --dry-run      do the policy and secret checks, print worker/cwd/policy/files/size/estimated tokens
                     (chars/4), then exit 0 without calling the worker or writing the ledger
      --max-tokens   output limit for HTTP workers (anthropic style default 16000; OpenAI style only if given)
      A real run warns on stderr when the input is estimated above 100k tokens.
  delegate.py batch PLAN.json [--parallel N] [--dry-run]
      PLAN.json is a list of {worker, brief, cwd?, files?, model?, out?, package?, edit?, timeout?, max_tokens?};
      relative paths (and the default cwd) resolve against the
      plan file's folder. Runs N at a time (default 4), prints one line per
      package (OK/FAILED/REFUSED) and exits non-zero if any did not succeed.
  delegate.py policy PATH allow|local-only|ask
  delegate.py ledger [--since YYYY-MM-DD]
  delegate.py note WORKER "task class" ok|retry|fail "lesson"
  delegate.py notes [--worker SUBSTR] [--task SUBSTR]     matching track-record rows and a per-worker tally

Worker ids: cli:claude cli:codex cli:gemini cli:copilot
            api:<provider>[:<model>]   local:lmstudio[:<model>]   local:ollama[:<model>]
Extra secret-file regexes can be listed in config.json under "secret_files".
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (HOME, LEDGER, NOTES, key_for, load_config, load_keys, project_policy,  # noqa: E402
                    extra_secret_files, save_config, scan_secrets)

SYSTEM = ("You are a careful worker on one well-defined work package handed to you by a lead engineer. "
          "Follow the brief exactly; do not widen the scope; never invent APIs; say plainly what you could not do. "
          "When asked for code changes as text, give unified diffs in ```diff blocks or whole files in fenced blocks "
          "headed by their path.")
CLI_PROMPT = ("Your work brief follows. Carry it out completely, run its acceptance check, and end with the short "
              "report the brief asks for.")


LEDGER_LOCK = threading.Lock()


class WorkerError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------- workers
def parse_worker(worker_id):
    parts = worker_id.split(":", 2)
    kind = parts[0]
    name = parts[1] if len(parts) > 1 else ""
    model = parts[2] if len(parts) > 2 else None
    if kind not in ("cli", "api", "local") or not name:
        raise WorkerError(f"unknown worker id {worker_id!r}")
    return kind, name, model


def is_external(worker_id):
    """Internal only when kind is local AND the provider is configured with local=true."""
    kind, name, _ = parse_worker(worker_id)
    if kind != "local":
        return True
    return not (load_config()["providers"].get(name) or {}).get("local")


def call_worker(worker_id, brief, files, model, cwd, timeout, edit, max_tokens=None):
    """Returns (text, usage dict)."""
    kind, name, id_model = parse_worker(worker_id)
    model = model or id_model
    if kind == "cli":
        return call_cli(name, brief, files, model, Path(cwd), timeout, edit)
    return call_http(name, brief, files, model, timeout, max_tokens)


def attach(brief, files):
    parts = [brief]
    for f in files:
        p = Path(f)
        parts.append(f"\n\n--- file: {p.as_posix()} ---\n```\n{p.read_text(encoding='utf-8', errors='replace')}\n```")
    return "".join(parts)


def call_http(provider, brief, files, model, timeout, max_tokens=None):
    cfg, keys = load_config(), load_keys()
    p = cfg["providers"].get(provider)
    if not p:
        raise WorkerError(f"unknown provider {provider!r}")
    key_name, key = key_for(p, keys)
    if p.get("key_env") and not key:
        raise WorkerError(f"no key for {provider}: set one of {p['key_env']} in the environment or {HOME / 'keys.env'}")
    content = attach(brief, files)
    if p.get("style") == "anthropic":
        url = p["base_url"] + "/messages"
        body = {"model": model or p.get("default"), "max_tokens": int(max_tokens or p.get("max_tokens", 16000)), "system": SYSTEM,
                "messages": [{"role": "user", "content": content}]}
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    else:
        if not model and p.get("local"):
            models = http(p["base_url"] + "/models", None, None, 10).get("data", [])
            if not models:
                raise WorkerError(f"{provider}: no model loaded")
            model = models[0]["id"]
        url = p["base_url"] + "/chat/completions"
        body = {"model": model or p.get("default"),
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]}
        if max_tokens:
            body["max_tokens"] = int(max_tokens)
        if p.get("temperature") is not None:
            body["temperature"] = p["temperature"]
        headers = {"Authorization": f"Bearer {key}"} if key else {}
    if not body["model"]:
        raise WorkerError(f"{provider}: give a model (--model or api:{provider}:<model>)")
    data = None
    for attempt in range(3):
        try:
            data = http(url, body, headers, timeout)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:400]
            if e.code in (429, 500, 502, 503, 529) and attempt < 2:
                time.sleep(10 * (attempt + 1))
                continue
            raise WorkerError(f"{provider} HTTP {e.code}: {msg}") from None
    if p.get("style") == "anthropic":
        text = "".join(b.get("text", "") for b in data.get("content", []))
        u = data.get("usage", {})
        usage = {"in": u.get("input_tokens"), "out": u.get("output_tokens")}
    else:
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        u = data.get("usage") or {}
        usage = {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}
    usage["model"] = body["model"]
    return text, usage


def http(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def call_cli(name, brief, files, model, cwd, timeout, edit):
    exe = shutil.which(name)
    if not exe:
        raise WorkerError(f"{name} is not on PATH")
    run_dir = HOME / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    full = brief + ("\n\nFiles to read first:\n" + "\n".join(f"- {f}" for f in files) if files else "")
    (run_dir / "brief.md").write_text(full, encoding="utf-8")
    stdin = CLI_PROMPT + "\n\n" + full
    usage = {"model": model}
    if name == "claude":
        # no MCP servers or skills: a worker needs the repo tools only, and each loaded server costs context
        cmd = [exe, "-p", "--output-format", "json", "--strict-mcp-config", "--disable-slash-commands",
               "--no-session-persistence"]
        cmd += ["--permission-mode", "acceptEdits", "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash"] if edit \
            else ["--allowedTools", "Read,Glob,Grep"]
        if model:
            cmd += ["--model", model]
    elif name == "codex":
        last = run_dir / "last.txt"
        cmd = [exe, "exec", "--skip-git-repo-check", "--json", "-o", str(last), "-C", str(cwd),
               "-s", "workspace-write" if edit else "read-only"]
        if model:
            cmd += ["-m", model]
        cmd += ["-"]
    elif name == "gemini":
        cmd = [exe, "-p", "Follow the work brief given on stdin.", "-o", "json", "--skip-trust",
               "--approval-mode", "yolo" if edit else "plan"]
        if model:
            cmd += ["-m", model]
    elif name == "copilot":
        cmd = [exe, "-p", f"{CLI_PROMPT} The brief is in the file {(run_dir / 'brief.md').as_posix()}; read it first.",
               "-s", "--no-color", "--add-dir", str(run_dir)]
        cmd += ["--allow-all-tools"] if edit else ["--deny-tool", "write", "--deny-tool", "shell"]
        if model:
            cmd += ["--model", model]
        stdin = None
    else:
        raise WorkerError(f"unknown CLI {name}")
    try:
        proc = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              cwd=str(cwd), timeout=timeout, stdin=None if stdin is not None else subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise WorkerError(f"{name} timed out after {timeout}s (run dir {run_dir})") from None
    out, err = proc.stdout or "", proc.stderr or ""
    (run_dir / "stdout.txt").write_text(out, encoding="utf-8")
    (run_dir / "stderr.txt").write_text(err, encoding="utf-8")
    if proc.returncode != 0:
        tail = "\n".join((err or out).strip().splitlines()[-8:])
        raise WorkerError(f"{name} exited {proc.returncode}: {tail[:800]}")
    text = out
    if name == "claude":
        try:
            d = json.loads(out)
            text = d.get("result", "")
            u = d.get("usage") or {}
            usage.update({"in": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                          + (u.get("cache_creation_input_tokens") or 0),
                          "out": u.get("output_tokens"), "cost_usd": d.get("total_cost_usd")})
        except ValueError:
            pass
    elif name == "codex":
        text = last.read_text(encoding="utf-8") if last.exists() else out
        tin = tout = 0
        for line in out.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            u = ev.get("usage") or (ev.get("msg") or {}).get("usage") or {}
            tin += u.get("input_tokens") or 0
            tout += u.get("output_tokens") or 0
        usage.update({"in": tin or None, "out": tout or None})
    elif name == "gemini":
        try:
            d = json.loads(out[out.index("{"):])
            text = d.get("response", "")
            for m in ((d.get("stats") or {}).get("models") or {}).values():
                t = m.get("tokens") or {}
                usage["in"] = (usage.get("in") or 0) + (t.get("prompt") or 0)
                usage["out"] = (usage.get("out") or 0) + (t.get("candidates") or 0)
        except ValueError:
            pass
    usage["run_dir"] = str(run_dir)
    return text.strip(), usage


def extract_patches(text):
    """Join the bodies of all ```diff / ```patch blocks; empty string if there are none."""
    return "\n".join(re.findall(r"```(?:diff|patch)\n(.*?)```", text, re.S))


def estimate_tokens(chars):
    return (chars + 3) // 4


def run_package(spec, dry_run=False):
    """Run (or dry-run) one work package. Never exits; returns a result record.

    spec keys: worker, brief (path) or brief_text, cwd, files, model, out, package, edit, timeout, max_tokens.
    """
    worker = spec["worker"]
    package = spec.get("package")
    res = {"package": package, "worker": worker, "ok": False, "refused": None, "error": None, "out": None,
           "patch": None, "seconds": 0.0, "tokens_in": None, "tokens_out": None, "model": spec.get("model"),
           "text": "", "dry_run": dry_run, "cwd": None, "policy": None, "files": [], "chars": 0, "est_tokens": 0}
    try:
        brief = spec["brief_text"] if spec.get("brief_text") is not None \
            else Path(spec["brief"]).read_text(encoding="utf-8")
        cwd = Path(spec.get("cwd") or ".").resolve()
        files = [str(Path(f).resolve()) for f in spec.get("files") or []]
        texts = [Path(f).read_text(encoding="utf-8", errors="replace") for f in files]
        parse_worker(worker)
    except (OSError, WorkerError) as e:
        res["error"] = str(e)
        return res
    res["cwd"] = str(cwd)
    res["files"] = [(f, len(t)) for f, t in zip(files, texts)]
    res["chars"] = len(brief) + sum(len(t) for t in texts)
    res["est_tokens"] = estimate_tokens(res["chars"])
    if is_external(worker):
        cfg = load_config()
        policy = res["policy"] = project_policy(cfg, cwd)
        if policy == "local-only":
            res["refused"] = f"{cwd} is local-only; use a local:* worker or a Claude subagent."
            return res
        if policy == "ask":
            res["refused"] = (f"no policy for {cwd}. Ask the user whether this project's code may go to external AI "
                              f"services, then: delegate.py policy \"{cwd}\" allow|local-only")
            return res
        extra = extra_secret_files(cfg)
        hits = scan_secrets("brief", brief, extra)
        for f, t in zip(files, texts):
            hits += scan_secrets(f, t, extra)
        if hits:
            lines = "\n".join(f"  {n}:{ln} {kind}" for n, ln, kind in hits[:20])
            res["refused"] = f"possible secrets (values not shown):\n{lines}\nRemove them and run again."
            return res
    else:
        res["policy"] = "n/a (local worker)"
    if dry_run:
        res["ok"] = True
        return res
    if res["est_tokens"] > 100000:
        print(f"WARNING: package {package or worker} is about {res['est_tokens']} tokens (> 100k); "
              f"consider splitting it.", file=sys.stderr)
    t0 = time.time()
    ok, err, text, usage = True, None, "", {}
    try:
        text, usage = call_worker(worker, brief, files, spec.get("model"), cwd, spec.get("timeout") or 1800,
                                  spec.get("edit"), spec.get("max_tokens"))
    except (WorkerError, OSError, urllib.error.URLError) as e:
        ok, err = False, str(e)
    seconds = round(time.time() - t0, 1)
    out = Path(spec["out"]) if spec.get("out") else \
        HOME / "results" / f"{package or 'pkg'}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    if ok:
        out.write_text(text, encoding="utf-8")
        patches = extract_patches(text)
        if patches:
            res["patch"] = str(out) + ".patch"
            Path(res["patch"]).write_text(patches, encoding="utf-8")
    model = usage.get("model") or spec.get("model")
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "package": package, "worker": worker,
             "model": model, "ok": ok, "seconds": seconds,
             "tokens_in": usage.get("in"), "tokens_out": usage.get("out"), "cost_usd": usage.get("cost_usd"),
             "brief_chars": len(brief), "result_chars": len(text), "cwd": str(cwd), "error": err}
    with LEDGER_LOCK:
        HOME.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    res.update({"ok": ok, "error": err, "out": str(out), "seconds": seconds, "tokens_in": entry["tokens_in"],
                "tokens_out": entry["tokens_out"], "model": model, "text": text})
    return res


# ---------------------------------------------------------------------------------------------- commands
def cmd_run(a):
    if a.brief == "-":
        spec_brief = {"brief_text": sys.stdin.buffer.read().decode("utf-8", errors="replace")}
    else:
        spec_brief = {"brief": a.brief}
    spec = {"worker": a.worker, "cwd": a.cwd, "files": a.file or [], "model": a.model, "out": a.out,
            "timeout": a.timeout, "package": a.package, "edit": a.edit, "max_tokens": a.max_tokens, **spec_brief}
    r = run_package(spec, dry_run=a.dry_run)
    if r["refused"]:
        sys.exit(f"REFUSED: {r['refused']}")
    if r["dry_run"] and r["ok"]:
        print(f"DRY RUN (nothing sent, no ledger entry)\nworker: {r['worker']}\ncwd: {r['cwd']}\npolicy: {r['policy']}")
        print(f"files: {len(r['files'])}")
        for f, n in r["files"]:
            print(f"  {f} ({n} chars)")
        print(f"total characters: {r['chars']}\nestimated tokens: ~{r['est_tokens']} (chars/4)")
        return
    if not r["ok"]:
        if r["seconds"]:
            sys.exit(f"FAILED {a.worker} after {r['seconds']}s: {r['error']}")
        sys.exit(f"FAILED {a.worker}: {r['error']}")
    text, out = r["text"], r["out"]
    print(f"OK {a.worker} model={r['model']} {r['seconds']}s tokens in/out={r['tokens_in']}/{r['tokens_out']}"
          f" -> {out}" + (" (+ .patch)" if r["patch"] else ""))
    lines = text.splitlines()
    if a.print or len(lines) <= 25:
        print(text)
    else:
        print("\n".join(lines[-15:]))
        print(f"[{len(lines)} lines; showing the last 15 — read {out} for the rest]")


def load_plan(plan_path):
    """Read a batch plan; relative paths resolve against the plan file's folder."""
    plan_path = Path(plan_path).resolve()
    base = plan_path.parent
    items = json.loads(plan_path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise WorkerError("plan must be a JSON list of package objects")

    def rel(p):
        return str(p if Path(p).is_absolute() else (base / p).resolve())

    specs, seen = [], {}
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict) or not it.get("worker") or not it.get("brief"):
            raise WorkerError(f"plan item {i}: needs at least 'worker' and 'brief'")
        s = dict(it)
        s["brief"] = rel(it["brief"])
        s["cwd"] = rel(it["cwd"]) if it.get("cwd") else str(base)
        s["files"] = [rel(f) for f in it.get("files") or []]
        if it.get("out"):
            s["out"] = rel(it["out"])
        name = it.get("package") or Path(it["brief"]).stem
        seen[name] = seen.get(name, 0) + 1
        s["package"] = name if seen[name] == 1 else f"{name}-{seen[name]}"
        specs.append(s)
    return specs


def cmd_batch(a):
    try:
        specs = load_plan(a.plan)
    except (OSError, ValueError, WorkerError) as e:
        sys.exit(f"FAILED to read plan: {e}")
    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        results = list(ex.map(lambda s: run_package(s, dry_run=a.dry_run), specs))
    bad = 0
    for r in results:
        status = "REFUSED" if r["refused"] else ("OK" if r["ok"] else "FAILED")
        bad += status != "OK"
        if r["dry_run"] and status == "OK":
            info = f"dry-run ~{r['est_tokens']} tokens (est.)"
        else:
            info = f"{r['seconds']}s tokens in/out={r['tokens_in']}/{r['tokens_out']} -> {r['out']}"
        print(f"{r['package']}  {r['worker']}  {status}  {info}")
        why = r["refused"] or (None if r["ok"] else r["error"])
        if why:
            print("    " + why.replace("\n", "\n    "))
    print(f"{len(results) - bad}/{len(results)} succeeded")
    if bad:
        sys.exit(1)


def cmd_policy(a):
    cfg = load_config()
    cfg["projects"][str(Path(a.path).expanduser().resolve())] = a.value
    save_config(cfg)
    print(f"{a.path}: {a.value}")


def cmd_ledger(a):
    if not LEDGER.exists():
        print("no calls yet")
        return
    agg = {}
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if a.since and e["ts"] < a.since:
            continue
        g = agg.setdefault(e["worker"], {"calls": 0, "ok": 0, "sec": 0.0, "in": 0, "out": 0, "usd": 0.0})
        g["calls"] += 1
        g["ok"] += bool(e["ok"])
        g["sec"] += e["seconds"] or 0
        g["in"] += e.get("tokens_in") or 0
        g["out"] += e.get("tokens_out") or 0
        g["usd"] += e.get("cost_usd") or 0
    print(f"{'worker':<28}{'calls':>6}{'ok':>5}{'minutes':>9}{'tok in':>11}{'tok out':>10}{'usd':>8}")
    for w, g in sorted(agg.items()):
        print(f"{w:<28}{g['calls']:>6}{g['ok']:>5}{g['sec'] / 60:>9.1f}{g['in']:>11}{g['out']:>10}{g['usd']:>8.2f}")


def _esc(s):
    """Make a value safe for one markdown table cell: newlines become spaces, | becomes \\|."""
    return " ".join(str(s).split()).replace("|", "\\|")


def _split_row(line):
    cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
    return [c.strip().replace("\\|", "|") for c in cells]


def cmd_note(a):
    HOME.mkdir(parents=True, exist_ok=True)
    new = not NOTES.exists()
    with NOTES.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("# Worker track record\n\n| date | worker | task class | result | lesson |\n|---|---|---|---|---|\n")
        row = " | ".join(_esc(x) for x in (time.strftime("%Y-%m-%d"), a.worker, a.task_class, a.result, a.lesson))
        fh.write(f"| {row} |\n")
    print("noted")


def cmd_notes(a):
    if not NOTES.exists():
        print("no notes yet")
        return
    tally = {}
    for line in NOTES.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        row = _split_row(line)
        if len(row) < 5 or row[0] == "date" or set(row[0]) <= set("-: "):
            continue
        date, worker, task, result, lesson = row[:5]
        if a.worker and a.worker.lower() not in worker.lower():
            continue
        if a.task and a.task.lower() not in task.lower():
            continue
        print(f"{date}  {worker}  [{task}]  {result}: {lesson}")
        t = tally.setdefault(worker, {"ok": 0, "retry": 0, "fail": 0})
        if result in t:
            t[result] += 1
    if not tally:
        print("no matching notes")
        return
    print(f"\n{'worker':<30}{'ok':>4}{'retry':>7}{'fail':>6}")
    for w, t in sorted(tally.items()):
        print(f"{w:<30}{t['ok']:>4}{t['retry']:>7}{t['fail']:>6}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--worker", required=True)
    r.add_argument("--brief", required=True)
    r.add_argument("--cwd")
    r.add_argument("--file", action="append")
    r.add_argument("--model")
    r.add_argument("--out")
    r.add_argument("--timeout", type=int, default=1800)
    r.add_argument("--package")
    r.add_argument("--edit", action="store_true", help="CLI workers may modify files in --cwd and run commands")
    r.add_argument("--print", action="store_true", help="print the whole result")
    r.add_argument("--max-tokens", type=int, dest="max_tokens", help="output token limit for HTTP workers")
    r.add_argument("--dry-run", action="store_true", dest="dry_run",
                   help="run the policy and secret checks, show what would be sent, call nothing")
    bt = sub.add_parser("batch")
    bt.add_argument("plan")
    bt.add_argument("--parallel", type=int, default=4)
    bt.add_argument("--dry-run", action="store_true", dest="dry_run")
    p = sub.add_parser("policy")
    p.add_argument("path")
    p.add_argument("value", choices=["allow", "local-only", "ask"])
    lg = sub.add_parser("ledger")
    lg.add_argument("--since")
    n = sub.add_parser("note")
    n.add_argument("worker")
    n.add_argument("task_class")
    n.add_argument("result", choices=["ok", "retry", "fail"])
    n.add_argument("lesson")
    ns = sub.add_parser("notes")
    ns.add_argument("--worker")
    ns.add_argument("--task")
    a = ap.parse_args()
    {"run": cmd_run, "batch": cmd_batch, "notes": cmd_notes, "policy": cmd_policy, "ledger": cmd_ledger, "note": cmd_note}[a.cmd](a)


if __name__ == "__main__":
    main()
