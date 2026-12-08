"""Find the AI workers available on this machine and write ~/.agent-manager/workers.json.

Usage: python discover.py [--ping] [--json]
Never prints key values: only which variable supplies a key.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import CLIS, HOME, WORKERS, key_for, load_config, load_keys  # noqa: E402


def run(cmd, timeout=20):
    exe = shutil.which(cmd[0])
    if not exe:
        return None, ""
    try:
        p = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (subprocess.TimeoutExpired, OSError) as e:
        return -1, str(e)


def http_json(url, key=None, timeout=5):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def discover(ping=False):
    cfg, keys = load_config(), load_keys()
    workers = []

    # --- agentic CLIs
    for name, meta in CLIS.items():
        exe = shutil.which(name)
        if not exe:
            continue
        w = {"id": f"cli:{name}", "kind": "cli", "external": True, "vendor": meta["vendor"], "path": exe}
        if name == "codex":
            code, out = run(["codex", "login", "status"])
            w["status"] = "ready" if code == 0 and "not logged in" not in out.lower() else "needs login (codex login)"
            if w["status"] != "ready" and keys.get("OPENAI_API_KEY"):
                w["status"] = "ready (OPENAI_API_KEY)"
        elif name == "gemini":
            k, _ = key_for(meta, keys)
            w["status"] = f"ready ({k})" if k else "needs GEMINI_API_KEY (Google sign-in is no longer accepted)"
        else:
            w["status"] = "ready"
        workers.append(w)

    # --- HTTP providers
    for name, p in cfg["providers"].items():
        if p.get("local"):
            try:
                models = [m["id"] for m in http_json(p["base_url"] + "/models", timeout=2).get("data", [])]
                status = "ready" if models else "server up, no model loaded"
            except Exception:
                models, status = [], "server not running"
            if name == "lmstudio" and status == "server not running" and shutil.which("lms"):
                status += " (start: lms server start; lms load <model>)"
                _c, out = run(["lms", "ls"], timeout=15)
                found = [ln.split()[0] for ln in out.splitlines() if "/" in ln[:60] and not ln.startswith(" ")]
                models = found[:20]
            if name == "ollama" and status == "server not running" and not shutil.which("ollama"):
                continue
            if name == "lmstudio" and status == "server not running" and not shutil.which("lms"):
                continue
            workers.append({"id": f"local:{name}", "kind": "api", "external": False, "provider": name,
                            "status": status, "models": models})
            continue
        k, val = key_for(p, keys)
        if not k:
            continue
        w = {"id": f"api:{name}", "kind": "api", "external": True, "provider": name, "key_from": k,
             "default_model": p.get("default"), "status": "ready"}
        if p.get("style") != "anthropic":
            try:
                ids = [m["id"] for m in http_json(p["base_url"] + "/models", val, timeout=8).get("data", [])]
                w["models"] = sorted(ids)[:80]
            except urllib.error.HTTPError as e:
                w["status"] = f"key rejected ({e.code})" if e.code in (401, 403) else f"models list failed ({e.code})"
            except Exception as e:  # network
                w["status"] = f"unreachable ({type(e).__name__})"
        workers.append(w)

    if ping:
        import delegate  # noqa: PLC0415
        for w in workers:
            if not w["status"].startswith("ready"):
                continue
            t = time.time()
            try:
                text, _usage = delegate.call_worker(w["id"], "Reply with exactly: OK", [], model=None, cwd=HOME,
                                                    timeout=120, edit=False)
                w["ping"] = "ok" if "OK" in text else f"odd reply: {text[:60]!r}"
            except Exception as e:
                w["ping"] = f"failed: {str(e)[:120]}"
            w["ping_seconds"] = round(time.time() - t, 1)

    HOME.mkdir(parents=True, exist_ok=True)
    WORKERS.write_text(json.dumps({"updated": time.strftime("%Y-%m-%d %H:%M"), "workers": workers}, indent=2),
                       encoding="utf-8")
    return workers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ping", action="store_true", help="make a tiny test call to each ready worker")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    workers = discover(a.ping)
    if a.json:
        print(json.dumps(workers, indent=2))
        return
    print("Claude Code subagents (Agent tool): subagent:haiku, subagent:sonnet, subagent:opus (when the host has them)")
    for w in workers:
        extra = w.get("key_from") or ""
        models = w.get("models") or []
        line = f"{w['id']:<22} {'external' if w['external'] else 'local':<9} {w['status']}"
        if extra:
            line += f"  key: {extra}"
        if "ping" in w:
            line += f"  ping: {w['ping']} ({w['ping_seconds']}s)"
        print(line)
        if models:
            print(" " * 23 + "models: " + ", ".join(models[:12]) + (" …" if len(models) > 12 else ""))
    print(f"\nwritten: {WORKERS}")


if __name__ == "__main__":
    main()
