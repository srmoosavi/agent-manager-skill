"""Shared paths, configuration, keys and secret scanning for the agent-manager scripts (stdlib only)."""
import json
import os
import re
from pathlib import Path

HOME = Path(os.environ.get("AGENT_MANAGER_HOME", Path.home() / ".agent-manager"))
CONFIG = HOME / "config.json"
KEYS = HOME / "keys.env"
WORKERS = HOME / "workers.json"
LEDGER = HOME / "ledger.jsonl"
NOTES = HOME / "notes.md"

PROVIDERS = {
    "openai": {"base_url": "https://api.openai.com/v1", "key_env": ["OPENAI_API_KEY"], "default": "gpt-5-mini"},
    "anthropic": {"base_url": "https://api.anthropic.com/v1", "key_env": ["ANTHROPIC_API_KEY"],
                  "style": "anthropic", "default": "claude-haiku-5-5"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "key_env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"], "default": "gemini-2.5-flash"},
    "deepseek": {"base_url": "https://api.deepseek.com/v1", "key_env": ["DEEPSEEK_API_KEY"], "default": "deepseek-chat"},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "key_env": ["GROQ_API_KEY"]},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "key_env": ["OPENROUTER_API_KEY"]},
    "mistral": {"base_url": "https://api.mistral.ai/v1", "key_env": ["MISTRAL_API_KEY"],
                "default": "mistral-small-latest"},
    "together": {"base_url": "https://api.together.xyz/v1", "key_env": ["TOGETHER_API_KEY"]},
    "xai": {"base_url": "https://api.x.ai/v1", "key_env": ["XAI_API_KEY"]},
    "qwen": {"base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "key_env": ["DASHSCOPE_API_KEY"],
             "default": "qwen-plus"},
    "lmstudio": {"base_url": "http://127.0.0.1:1234/v1", "key_env": [], "local": True},
    "ollama": {"base_url": "http://127.0.0.1:11434/v1", "key_env": [], "local": True},
}

CLIS = {
    "claude": {"vendor": "Anthropic (Claude Code subscription)"},
    "codex": {"vendor": "OpenAI"},
    "gemini": {"vendor": "Google", "key_env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"]},
    "copilot": {"vendor": "GitHub Copilot"},
}


def load_config():
    cfg = {}
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    providers = dict(PROVIDERS)
    for name, extra in (cfg.get("providers") or {}).items():
        providers[name] = {**providers.get(name, {}), **extra}
        if isinstance(providers[name].get("key_env"), str):
            providers[name]["key_env"] = [providers[name]["key_env"]]
    cfg["providers"] = providers
    cfg.setdefault("projects", {})
    return cfg


def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    out = {k: v for k, v in cfg.items() if k != "providers"}
    custom = {k: v for k, v in cfg["providers"].items() if PROVIDERS.get(k) != v}
    if custom:
        out["providers"] = custom
    CONFIG.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")


def load_keys():
    """Environment first, then ~/.agent-manager/keys.env. Values are never printed."""
    keys = {}
    if KEYS.exists():
        for line in KEYS.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                keys[k.strip()] = v.strip().strip('"').strip("'")
    for k, v in os.environ.items():
        if v:
            keys[k] = v
    return keys


def key_for(provider_cfg, keys):
    for name in provider_cfg.get("key_env") or []:
        if keys.get(name):
            return name, keys[name]
    return None, None


def project_policy(cfg, path):
    """allow | local-only | ask, from the longest matching path prefix."""
    p = str(Path(path).resolve()).replace("\\", "/").lower()
    best, policy = -1, "ask"
    for prefix, value in cfg.get("projects", {}).items():
        q = str(Path(prefix).expanduser().resolve()).replace("\\", "/").lower()
        if (p == q or p.startswith(q.rstrip("/") + "/")) and len(q) > best:
            best, policy = len(q), value
    return policy


SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("password literal", re.compile(
        r"(?i)\b(pass(word)?|passwd|secret|api[_-]?key|token|admin_passwd)\b['\"]?\s*[:=]\s*['\"][^\s'\"]{8,}['\"]")),
    ("Stripe key", re.compile(r"\b[rs]k_(live|test)_[A-Za-z0-9]{10,}")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("Azure account key", re.compile(r"AccountKey=[A-Za-z0-9+/]{40,}={0,2}")),
    ("URL with credentials", re.compile(
        r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s:/@<>${}'\"]+:"
        r"(?!(?:pass(?:word)?|pwd|secret|changeme|x{3,}|\*+|\.{3,})@)[^\s:/@<>${}'\"]{3,}@[^\s/]+")),
    ("env secret", re.compile(r"^\s*(export\s+)?[A-Z0-9_]*(PASS|PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE)[A-Z0-9_]*\s*=\s*[^\s$]{8,}")),
]
SECRET_FILES = re.compile(
    r"(?i)(^|[\\/])(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|.*\.p12|.*\.pfx|keys\.env|\.npmrc|\.pypirc"
    r"|credentials\.json|.*\.kdbx|secrets\.(json|ya?ml|toml)|\.netrc)$")


def extra_secret_files(cfg=None):
    """Compiled regexes from config.json key "secret_files" (invalid ones are ignored)."""
    try:
        cfg = cfg if cfg is not None else load_config()
    except (OSError, ValueError):
        return []
    out = []
    for rx in cfg.get("secret_files") or []:
        try:
            out.append(re.compile(rx))
        except re.error:
            pass
    return out


def scan_secrets(name, text, extra_files=None):
    """List of (name, line number, kind) for likely secrets; the values themselves are not returned."""
    hits = []
    if extra_files is None:
        extra_files = extra_secret_files()
    if SECRET_FILES.search(name) or any(rx.search(name) for rx in extra_files):
        hits.append((name, 0, "secret file type"))
    for no, line in enumerate(text.splitlines(), 1):
        for kind, rx in SECRET_PATTERNS:
            if rx.search(line):
                hits.append((name, no, kind))
    return hits
