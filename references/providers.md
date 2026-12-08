# Providers known to delegate.py

Keys come from the environment or `~/.agent-manager/keys.env` (`NAME=value` lines). Add new OpenAI-compatible providers in `~/.agent-manager/config.json` under `"providers"` with `base_url`, `key_env` and optional `models`.

| id | API | Key variable | Example models |
|---|---|---|---|
| openai | https://api.openai.com/v1 | OPENAI_API_KEY | gpt-5-mini, gpt-5 |
| anthropic | native Messages API | ANTHROPIC_API_KEY | claude-haiku-5-5, claude-sonnet-5-5 |
| gemini | https://generativelanguage.googleapis.com/v1beta/openai | GEMINI_API_KEY (or GOOGLE_API_KEY) | gemini-2.5-flash, gemini-2.5-pro |
| deepseek | https://api.deepseek.com/v1 | DEEPSEEK_API_KEY | deepseek-chat, deepseek-reasoner |
| groq | https://api.groq.com/openai/v1 | GROQ_API_KEY | (fast open models) |
| openrouter | https://openrouter.ai/api/v1 | OPENROUTER_API_KEY | any `vendor/model` |
| mistral | https://api.mistral.ai/v1 | MISTRAL_API_KEY | mistral-small-latest, codestral-latest |
| together | https://api.together.xyz/v1 | TOGETHER_API_KEY | open models |
| xai | https://api.x.ai/v1 | XAI_API_KEY | grok models |
| qwen | https://dashscope-intl.aliyuncs.com/compatible-mode/v1 | DASHSCOPE_API_KEY | qwen-plus, qwen-coder |
| lmstudio (local) | http://127.0.0.1:1234/v1 | none | whatever is loaded (`lms load <model>`) |
| ollama (local) | http://127.0.0.1:11434/v1 | none | `ollama list` |

The CLIs are found on PATH.
- **claude:** Claude Code subscription.
- **codex:** `codex login`, or OPENAI_API_KEY.
- **gemini:** GEMINI_API_KEY. The personal Google sign-in no longer works for this CLI.
- **copilot:** GitHub Copilot subscription. `--model auto`, or a model id from `/model`.

Model names in this table are examples and change often. If a call fails with "model not found", list the provider's models (`GET <base_url>/models`) and update the config.

Any other OpenAI-compatible server (vLLM, llama.cpp server, LiteLLM proxy, a company gateway) can be added the same way, for example:

```json
{
  "providers": {
    "mygateway": {"base_url": "https://llm.example.com/v1", "key_env": "MYGATEWAY_KEY", "default": "some-model"},
    "vllm": {"base_url": "http://127.0.0.1:8000/v1", "key_env": [], "local": true}
  }
}
```

Then use `api:mygateway` or `local:vllm` as the worker id. Mark a provider `"local": true` only when it runs on this machine or a network you trust, since local workers skip the privacy gate.
