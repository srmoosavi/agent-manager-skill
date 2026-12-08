"""Run one work package on a worker, and keep a ledger of calls (stdlib only).

  delegate.py run --worker ID --brief FILE [--cwd DIR] [--file PATH ...] [--model M] [--out FILE]
                  [--timeout SEC] [--package NAME] [--edit] [--print]
  delegate.py policy PATH allow|local-only|ask
  delegate.py ledger [--since YYYY-MM-DD]
  delegate.py note WORKER "task class" ok|retry|fail "lesson"

Worker ids: cli:claude cli:codex cli:gemini cli:copilot
            api:<provider>[:<model>]   local:lmstudio[:<model>]   local:ollama[:<model>]
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import (HOME, LEDGER, NOTES, key_for, load_config, load_keys, project_policy,  # noqa: E402
                    save_config, scan_secrets)

SYSTEM = ("You are a careful worker on one well-defined work package handed to you by a lead engineer. "
          "Follow the brief exactly; do not widen the scope; never invent APIs; say plainly what you could not do. "
          "When asked for code changes as text, give unified diffs in ```diff blocks or whole files in fenced blocks "
          "headed by their path.")
CLI_PROMPT = ("Your work brief follows. Carry it out completely, run its acceptance check, and end with the short "
              "report the brief asks for.")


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
    return parse_worker(worker_id)[0] != "local"


def call_worker(worker_id, brief, files, model, cwd, timeout, edit):
    """Returns (text, usage dict)."""
    kind, name, id_model = parse_worker(worker_id)
    model = model or id_model
    if kind == "cli":
        return call_cli(name, brief, files, model, Path(cwd), timeout, edit)
    return call_http(name, brief, files, model, timeout)


def attach(brief, files):
    parts = [brief]
    for f in files:
        p = Path(f)
        parts.append(f"\n\n--- file: {p.as_posix()} ---\n```\n{p.read_text(encoding='utf-8', errors='replace')}\n```")
    return "".join(parts)


def call_http(provider, brief, files, model, timeout):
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
        body = {"model": model or p.get("default"), "max_tokens": int(p.get("max_tokens", 16000)), "system": SYSTEM,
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
    run_dir = HOME / "runs" / time.strftime("%Y%m%d-%H%M%S")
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


# ---------------------------------------------------------------------------------------------- commands
def cmd_run(a):
    brief = Path(a.brief).read_text(encoding="utf-8")
    cwd = Path(a.cwd or ".").resolve()
    files = [str(Path(f).resolve()) for f in a.file or []]
    if is_external(a.worker):
        cfg = load_config()
        policy = project_policy(cfg, cwd)
        if policy == "local-only":
            sys.exit(f"REFUSED: {cwd} is local-only; use a local:* worker or a Claude subagent.")
        if policy == "ask":
            sys.exit(f"REFUSED: no policy for {cwd}. Ask the user whether this project's code may go to external AI "
                     f"services, then: delegate.py policy \"{cwd}\" allow|local-only")
        hits = scan_secrets("brief", brief)
        for f in files:
            hits += scan_secrets(f, Path(f).read_text(encoding="utf-8", errors="replace"))
        if hits:
            lines = "\n".join(f"  {n}:{ln} {kind}" for n, ln, kind in hits[:20])
            sys.exit(f"REFUSED: possible secrets (values not shown):\n{lines}\nRemove them and run again.")
    t0 = time.time()
    ok, err, text, usage = True, None, "", {}
    try:
        text, usage = call_worker(a.worker, brief, files, a.model, cwd, a.timeout, a.edit)
    except (WorkerError, OSError, urllib.error.URLError) as e:
        ok, err = False, str(e)
    seconds = round(time.time() - t0, 1)
    out = Path(a.out) if a.out else HOME / "results" / f"{a.package or 'pkg'}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    if ok:
        out.write_text(text, encoding="utf-8")
        diffs = re.findall(r"```(?:diff|patch)\n(.*?)```", text, re.S)
        if diffs:
            Path(str(out) + ".patch").write_text("\n".join(diffs), encoding="utf-8")
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "package": a.package, "worker": a.worker,
             "model": usage.get("model") or a.model, "ok": ok, "seconds": seconds,
             "tokens_in": usage.get("in"), "tokens_out": usage.get("out"), "cost_usd": usage.get("cost_usd"),
             "brief_chars": len(brief), "result_chars": len(text), "cwd": str(cwd), "error": err}
    HOME.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if not ok:
        sys.exit(f"FAILED {a.worker} after {seconds}s: {err}")
    print(f"OK {a.worker} model={entry['model']} {seconds}s tokens in/out={entry['tokens_in']}/{entry['tokens_out']}"
          f" -> {out}" + (" (+ .patch)" if Path(str(out) + ".patch").exists() else ""))
    lines = text.splitlines()
    if a.print or len(lines) <= 25:
        print(text)
    else:
        print("\n".join(lines[-15:]))
        print(f"[{len(lines)} lines; showing the last 15 — read {out} for the rest]")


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


def cmd_note(a):
    HOME.mkdir(parents=True, exist_ok=True)
    new = not NOTES.exists()
    with NOTES.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("# Worker track record\n\n| date | worker | task class | result | lesson |\n|---|---|---|---|---|\n")
        fh.write(f"| {time.strftime('%Y-%m-%d')} | {a.worker} | {a.task_class} | {a.result} | {a.lesson} |\n")
    print("noted")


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
    a = ap.parse_args()
    {"run": cmd_run, "policy": cmd_policy, "ledger": cmd_ledger, "note": cmd_note}[a.cmd](a)


if __name__ == "__main__":
    main()
