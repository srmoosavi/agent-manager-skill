# agent-manager

[English](README.md)

**مهارتی (skill) که عامل کدنویسی شما را به یک مدیر تبدیل می‌کند: کار را برنامه‌ریزی می‌کند، بسته‌های کاری مشخص را به کارگزاران هوش مصنوعی ارزان‌تر یا رایگان می‌سپارد، و چیزی را که تأیید نکرده باشد نمی‌پذیرد.**

مجوز MIT · پایتون با کتابخانه‌ی استاندارد، بدون هیچ وابستگی

قوی‌ترین مدلِ شما در عین حال گران‌ترین آن است، و context آن کمیاب‌ترین منبع در کل جلسه است. بیشترِ کارِ واقعی به آن نیاز ندارد: کدهای تکراری (boilerplate)، تست بر اساس مشخصات، ترجمه، فایل‌های داده، خلاصه‌ی لاگ‌ها، و جست‌وجو در کدبیس. `agent-manager` به عامل اصلی یاد می‌دهد که کارهای قضاوت‌محور (تجزیه‌ی کار، تصمیم‌گیری، بازبینی، و گفتگو با شما) را خودش نگه دارد و بقیه را به ارزان‌ترین کارگزاری بسپارد که بتواند آن را خوب انجام دهد:

- **Claude subagents:** haiku و sonnet، از طریق ابزار Agent.
- **Agentic CLIs:** `claude`، `codex`، `gemini` و `copilot`، به‌صورت headless اجرا می‌شوند.
- **OpenAI-compatible APIs:** OpenAI، Anthropic، Gemini، DeepSeek، Groq، OpenRouter، Mistral، Together، xAI و Qwen، یا هر gateway‌ای که خودتان اضافه کنید.
- **Local models:** LM Studio، Ollama، یا هر سرور محلی سازگار با OpenAI.

این ابزار بدون افت کیفیت توکن ذخیره می‌کند، زیرا هر بسته‌ی کاری **یک acceptance check دارد که پیش از ارسال اعلام می‌شود**، و مدیر خودش آن check را اجرا می‌کند و diff را می‌خواند و بعد می‌پذیرد.

## نحوه‌ی کار

```
 you ──► manager (your main agent)
           │ 0. worth splitting?    1. discover workers    2. privacy gate
           │ 3. plan packages: owner, inputs, outputs, acceptance check
           │ 4. brief each worker (cold start, narrow, files out, 15-line report)
           ├──► subagent:haiku ──┐
           ├──► cli:codex ───────┤  in parallel, disjoint files
           ├──► api:deepseek ────┤
           └──► local:ollama ────┘
           │ 5. run each check yourself, read the diff → accept / retry once / escalate
           │ 6. integrate, run full checks, report; log the outcome to the track record
           ▼
          you
```

ایده‌های اصلی:

- **Decide whether to split at all.** هزینه‌ی ثابتی برای واگذاری وجود دارد. کارهای کوچک یا به‌شدت به هم وابسته نزد مدیر می‌مانند؛ کارهای بزرگ، جداشدنی، پرخواندن یا مکانیکی بیرون فرستاده می‌شوند. ([گزارش Anthropic درباره‌ی multi-agent](https://www.anthropic.com/engineering/multi-agent-research-system) نشان داده که اجراهای چندعاملی تقریباً ۱۵ برابر توکنِ یک گفتگوی معمولی مصرف می‌کنند، پس تقسیم کار باید سودش را ثابت کند.)
- **Context firewall.** یک کارگزار ارزان ۵۰ هزار توکن را می‌خواند و ۲۰ خط برمی‌گرداند. نتایج در فایل نوشته می‌شوند و فقط یک گزارش کوتاه برمی‌گردد.
- **Cheapest tier whose failure the check would catch.** ارزان‌ترین سطحی که اگر شکست بخورد، check آن را تشخیص می‌دهد. فقط پس از شکست ارتقا بده، نه پیش از آن. همیشه مدل subagent را صریحاً تعیین کنید، وگرنه ممکن است مدل گران را به ارث ببرد.
- **Verify, don't trust.** «تست‌ها پاس شدند» یک ادعاست. مدیر check را اجرا می‌کند و diff را می‌خواند، با فهرستی از خطاهای رایج کارگزاران: APIهای ساختگی، تست‌های تضعیف‌شده، انحراف از محدوده، و الزامات بی‌سروصدا حذف‌شده.
- **Privacy gate.** هر پروژه پیش از ارسال هر کدی به سرویس خارجی، روی `allow`، `local-only` یا `ask` تنظیم می‌شود. اسکریپت بریف‌ها و پیوست‌ها را برای اطلاعات محرمانه اسکن می‌کند و از ارسال آن‌ها خودداری می‌کند.
- **Track record.** هر نتیجه ثبت می‌شود (`worker`، `task class`، `ok/retry/fail`، `lesson`) تا مسیردهی با گذشت زمان روی کارهای خود شما بهتر شود.

## نصب

آن را در پوشه‌ی skills خود clone کنید.

**Claude Code (همه‌ی پروژه‌ها):**

```bash
git clone https://github.com/srmoosavi/agent-manager-skill ~/.claude/skills/agent-manager
```

**فقط یک پروژه:**

```bash
git clone https://github.com/srmoosavi/agent-manager-skill .claude/skills/agent-manager
```

عامل‌های دیگری که مهارت‌های `SKILL.md` (قالب بازِ Agent Skills) را می‌خوانند هم می‌توانند از همین پوشه استفاده کنند. آن را در همان مسیری قرار دهید که آن عامل برای مهارت‌ها جست‌وجو می‌کند.

پیش‌نیازها: Python نسخه‌ی 3.10 به بالا برای اسکریپت‌ها. همچنین به هر کارگزاری که می‌خواهید استفاده کنید نیاز دارید. هیچ‌کدام الزامی نیست، چون subagentهای Claude بدون هیچ تنظیمی کار می‌کنند.

### پیش‌فرض کردن آن (اختیاری)

این را به `~/.claude/CLAUDE.md` (یا `CLAUDE.md` یک پروژه) اضافه کنید:

```markdown
## Agent manager
For any task with more than one step, use the `agent-manager` skill. You are the manager:
plan packages, brief workers, verify every result yourself (run the check, read the diff),
integrate, and talk to me. Delegate well-defined packages to the cheapest capable worker.
Never send secrets or personal data to external workers.
```

## شروع سریع

از عامل خود چیزی شبیه این بخواهید: *"از agent-manager استفاده کن تا endpointهای CRUD و تست‌ها را برای سه مدل جدید اضافه کنی"*، یا اگر آن را پیش‌فرض کرده‌اید، مثل همیشه کار کنید. در پشت صحنه، اسکریپت‌ها این کارها را انجام می‌دهند:

```bash
python scripts/discover.py --ping                 # کدام کارگزارها روی این دستگاه آماده‌اند؟
python scripts/delegate.py policy . allow         # کد این پروژه می‌تواند به APIهای خارجی برود
python scripts/delegate.py run --worker api:deepseek --brief brief.md --file src/models.py --dry-run
python scripts/delegate.py run --worker api:deepseek --brief brief.md --file src/models.py --package crud
python scripts/delegate.py batch plan.json --parallel 4
python scripts/delegate.py note api:deepseek "tests from spec" ok "fine with a fixture example in the brief"
python scripts/delegate.py notes --task tests      # چه چیزی قبلاً برای این نوع کار خوب جواب داده
python scripts/delegate.py ledger                  # تماس‌ها، دقیقه‌ها، توکن‌ها و هزینه برای هر کارگزار
```

### افزودن کلیدهای API

کلیدها را در متغیرهای محیطی یا در `~/.agent-manager/keys.env` قرار دهید، هر خط یک `NAME=value`، برای مثال `DEEPSEEK_API_KEY=...`. هرگز آن‌ها را در یک repo نگذارید. `discover.py` گزارش می‌دهد که هر کلید از کدام متغیر خوانده می‌شود و هرگز مقدار آن را چاپ نمی‌کند. برای هر ارائه‌دهنده و نحوه‌ی افزودن gateway یا سرور محلی خودتان، [references/providers.md](references/providers.md) را ببینید.

## فایل‌ها

| مسیر | کاربرد |
|---|---|
| [SKILL.md](SKILL.md) | دفترچه‌ی راهنمای مدیر که عامل آن را بارگذاری می‌کند |
| [references/routing.md](references/routing.md) | کدام کارگزار برای کدام بسته؛ شکل کارها؛ هزینه‌های ثابت |
| [references/brief-template.md](references/brief-template.md) | بریف بسته‌ی کاری که هر کارگزار دریافت می‌کند |
| [references/review.md](references/review.md) | فهرست بازبینی خروجی کارگزار |
| [references/providers.md](references/providers.md) | ارائه‌دهندگان، متغیرهای کلید، gateway‌های سفارشی |
| [scripts/discover.py](scripts/discover.py) | CLIها، کلیدهای API و سرورهای محلی این دستگاه را پیدا می‌کند |
| [scripts/delegate.py](scripts/delegate.py) | اجرای بسته‌ها (`run`، `batch`)، سیاست حریم خصوصی، ledger، سابقه‌ی عملکرد |
| [scripts/common.py](scripts/common.py) | تنظیمات، کلیدها، ارائه‌دهندگان، اسکنر اطلاعات محرمانه |

وضعیت در `~/.agent-manager/` ذخیره می‌شود: `config.json` (سیاست‌های پروژه و ارائه‌دهندگان سفارشی)، `keys.env`، `workers.json`، `ledger.jsonl`، `notes.md`، و پوشه‌های `runs/` و `results/` برای متن‌های اجرا و خروجی‌ها. برای تغییر محل آن، متغیر `AGENT_MANAGER_HOME` را تنظیم کنید.

## نکات ایمنی

- کارگزاران خارجی هر چیزی را که در بریف و فایل‌های پیوست باشد دریافت می‌کنند، و CLIهای agentic می‌توانند کل پوشه‌ی کاری را بخوانند. آن‌ها را به محدودترین پوشه هدایت کنید، یا برای پروژه‌های حساس از `local-only` استفاده کنید.
- اسکنر اطلاعات محرمانه یک شبکه‌ی ایمنی مبتنی بر الگو است، نه تضمین. از ابتدا اطلاعات محرمانه را بیرون از repo نگه دارید.
- با `--edit`، کارگزارهای CLI می‌توانند فایل‌ها را تغییر دهند و دستورها را در `--cwd` اجرا کنند. از آن در یک working tree گیت استفاده کنید تا بتوانید تغییرات را بازبینی و برگردانید.

## مشارکت

issue و pull request خوش‌آمدند، به‌ویژه برای ارائه‌دهندگان جدید، به‌روزرسانی flagهای CLI (که اغلب تغییر می‌کنند) و تجربه‌هایی درباره‌ی مسیردهی. تست‌ها را با این دستور اجرا کنید:

```bash
python -m unittest discover -s tests -v
```

## مجوز

[MIT](LICENSE)
