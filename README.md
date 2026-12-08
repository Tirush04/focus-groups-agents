# Focus Groups Agents

**Run a focus group in five minutes.** Describe a product, ad or idea (optionally attach a PDF), and a panel of
AI personas (Claude, or Google Gemini's free tier) discusses it in a moderated, multi-round session that you watch live. You then get
a research readout and can interview any panelist one-on-one.

> Panelists are synthetic. Use the results to stress-test ideas and sharpen hypotheses before talking to real
> customers, not to replace them.

**See a real run:** [examples/mealmate-study.md](examples/mealmate-study.md): 8 personas debating an AI meal-planner
for grad students, with the exit poll, a 1:1 interview with the strongest skeptic, and the generated report. It ran in
about a minute at $0 on Gemini's free tier.

## How it works

```mermaid
flowchart LR
  B[Brief + optional PDF] --> A[Brief analyst<br/>→ study spec]
  A --> R[Recruiter<br/>→ N diverse personas]
  R --> G{{Person reviews<br/>and edits}}
  G --> F[Round 0<br/>independent first impressions]
  F --> M{Moderator<br/>picks question + panelists}
  M --> P[Panelists answer,<br/>seeing the transcript]
  P -->|next round| M
  P --> X[Exit poll<br/>intent · WTP · objection]
  X --> W[Report writer<br/>Markdown readout]
  W --> I[1:1 persona interviews]
```

| Stage | What it does | Effort |
|---|---|---|
| Brief analyst | Turns the brief into product, audience, research questions and segments (structured output) | medium |
| Recruiter | Builds a mixed panel, asked for a spread of supporters, neutrals and skeptics | medium |
| **Review gate** | The study stops until a person approves the plan and panel. They can edit the summary, the research questions and any panelist, or remove panelists (at least 4 stay) | a person |
| Panelists | Stay in character, push back, and reference each other by name. First impressions run in parallel and blind to each other, so no one anchors the group | low |
| Moderator | Chooses each next question and who answers, probing disagreements and quiet panelists | medium |
| Exit poll | Each persona privately scores purchase intent (1–5), willingness to pay, top driver and top objection. For free programs it asks about likelihood to use instead of price | low |
| Report | Readout with themes, segment differences, objections and recommendations, with verbatim quotes. Stats are computed, and every quote checked word for word, in code, not by the model | high |

The workflow idea (seed → personas → simulation → report → talk to agents) is inspired by
[MiroFish](https://github.com/666ghj/MiroFish). None of its code is used; this is a small, focus-group-specific
reimplementation on the Claude API.

## The live room

A study takes 1–5 minutes, so the screen is built to be worth watching instead of a spinner:

- **Progress you can read:** six steps, the current one named ("Discussion, round 2 of 3", "Final vote, 5 of 8 in"), a timer, and the same line in the browser tab.
- **Who is talking:** a live view of the panelist speaking now, or a rotating profile of each panelist (background, what they care about, how they buy) with Previous / Pause / Next.
- **Good, bad, and "your app could be…":** points pulled from what panelists say, each with a short label and their own words. A mood meter shows the balance. The same words are highlighted in the transcript.
- **Nothing is invented:** the model proposes highlights, then plain code keeps only quotes that appear word for word in that panelist's own answer.
- **Call the room:** before the panel votes, guess the average score, the toughest critic and the biggest complaint. Afterwards you see how well you read your customers. Guesses survive a page reload.

If a highlight call fails, the study carries on without it. The extra work is 5 small model calls per study.

## Quick start (local)

Requirements: Python 3.12+, Node 20+, and **either** a free [Gemini API key](https://aistudio.google.com/api-keys)
(no cost, the default in `.env.example`) **or** an [Anthropic API key](https://console.anthropic.com/) (paid, best persona quality).

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # macOS/Linux: .venv/bin/pip
cp .env.example .env                        # then set GEMINI_API_KEY (or PROVIDER=anthropic + ANTHROPIC_API_KEY)
.venv/Scripts/uvicorn app.main:create_app --factory --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev                                 # http://localhost:5173 (proxies /api to :8000)
```

## Docker

```bash
cp backend/.env.example backend/.env        # add your key; set APP_TOKEN if this host is reachable by others
docker compose up --build                   # http://localhost:8080 (bound to localhost only)
```

nginx serves the UI and proxies `/api` with buffering off, so the live stream works. SQLite lives in the `data` volume.

## Put it online

[docs/launch.md](docs/launch.md) walks through free hosting (Render and Neon). The root `Dockerfile` is the whole app in one container. With
`GOOGLE_CLIENT_ID` set, people sign in with Google, bring their own model key and see only their own studies. The addresses in
`ADMIN_EMAILS` get a **Users** page: who uses the app, how often, and a mailing list of those who agreed to be emailed. Run one instance only: live
studies are held in memory.

## Configuration (`backend/.env`)

| Variable | Default | Notes |
|---|---|---|
| `PROVIDER` | `anthropic` | `gemini` (free tier) or `anthropic` (Claude) |
| `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` | — | The server's key for the chosen provider. Leave it empty to run a **shared server**: each visitor adds their own Gemini, Groq or ChatGPT (OpenAI) key in the app and sees only their own studies |
| `MODEL` | per provider | `gemini-3.5-flash-lite` / `claude-opus-5-5`. Gemini's larger free models (e.g. `gemini-3.6-flash`) write richer personas but often stall on the free tier. Cheaper Claude: `claude-sonnet-5-5`, `claude-haiku-5-5` |
| `BUDGET_USD` | `3.0` | Claude only: per-study spend cap, shared by the study and its interviews. When it's hit the study stops cleanly and is marked failed. Gemini assumes the free tier and isn't metered; on a paid Gemini key, set a spend limit in Google AI Studio |
| `APP_TOKEN` | unset | When set (16+ characters, e.g. `openssl rand -hex 32`), every `/api` route except `/api/health` requires `Authorization: Bearer <token>` |
| `DB_URL` | `backend/focus.db` (SQLite) | Or a `postgresql://` address |
| `GOOGLE_CLIENT_ID` | unset | Turns on sign-in, as above. The server's own model key is then never used |
| `ADMIN_EMAILS` / `CONTACT_EMAIL` | unset | Who sees the Users page (comma-separated) / shown on the privacy page |
| `WEB_DIR` | unset | Folder of the built web page, when the API should serve it too |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Only needed when the UI is served from another origin |

**Cost:** $0 on Gemini's free tier (rate-limited: the app runs at most 3 calls at once and retries when throttled, so a
study takes about a minute on the default `gemini-3.5-flash-lite`; when a model stalls or is overloaded the next free Gemini model takes over, and the study fails cleanly if none answers). On Claude, a typical study (8–10 personas, 3 rounds) costs about $0.70–1.20 on Opus 5.5,
or a few cents on Haiku 5.5. The live room shows spend as it
accrues. Every call uses prompt caching: the transcript is sent as one block per turn, so each panelist's growing
context stays a cached prefix.

## Security

- **Spend:** each study has a hard budget, shared with its follow-up interviews, and at most 3 studies or interview
  replies run at once (HTTP 429 beyond that). Also set a monthly spend limit on your API key in the Anthropic Console.
- **Visitors' keys:** a key entered in the app stays in that browser and is sent only to check it, start a study or interview a panelist. The server holds it in memory while that work runs and never saves or logs it. Serve a shared site over HTTPS only. A server that has its own key is private: everyone who can open it sees every study.
- **Sign-in:** Google confirms who someone is; the app keeps a session cookie (HttpOnly, Secure, only its hash is stored) for 30 days. Admins see who uses the app, not their studies. People can delete their account and everything in it.
- **Local use:** the backend refuses requests that browsers label cross-site, so a malicious page can't start paid
  studies against your local server. Docker publishes the UI on `127.0.0.1` only.
- **Exposing it on a server:** set `APP_TOKEN`, and put a TLS-terminating proxy (e.g. Caddy) in front of port 8080,
  because the token must not travel over plain HTTP. nginx already rate-limits `/api` and sends CSP and nosniff headers.
- **Gemini free tier:** Google may use free-tier prompts to improve its products, so don't put confidential briefs
  through it. Requests are sent with `store=false`, so conversations aren't kept server-side for reuse.
- **Untrusted inputs:** briefs and PDFs can contain prompt injections. The model has no tools or secrets, so the worst
  case is a skewed report. The UI renders model Markdown without raw HTML or remote images.

## Development

```bash
cd backend  && .venv/Scripts/python -m pytest -q && .venv/Scripts/python -m ruff check .
cd frontend && npm test && npm run build && npx playwright test
```

Tests never call the real API: the backend uses a fake LLM, and the Playwright e2e test mocks `/api`. CI
(`.github/workflows/ci.yml`) runs all of it and builds the Docker images.

Code layout: `backend/app/llm.py` is the only module that talks to Claude (structured output, streaming, refusal
handling, server-side fallbacks, cost metering). `panel.py` runs a study and `report.py` writes the readout and handles
interviews. `routes.py` holds the HTTP API, SSE and the event channel. `accounts.py` is sign-in and the Users page. A study page is driven by a pure
event reducer (`src/studyState.ts`).

### API

| Method | Path | |
|---|---|---|
| `POST` | `/api/studies` | multipart: `brief`, `panel_size` (4–12), `rounds` (1–5), optional `pdf` (≤10 MB) → `{id}` |
| `GET` | `/api/studies` · `/api/studies/{id}` | list · full study (spec, personas, turns, scores, report, interviews) |
| `POST` | `/api/studies/{id}/approve` | approve a study in `review`: `{summary, research_questions, is_free, personas}` |
| `GET` | `/api/studies/{id}/events` | SSE: live replay of the run, or a snapshot if it finished earlier |
| `POST` | `/api/studies/{id}/personas/{idx}/chat` | `{message}` → streamed plain-text reply |
| `POST` | `/api/signin` · `/api/signout` | `{credential, wants_email}` (Google ID token) · end the session |
| `PATCH` · `DELETE` | `/api/me` | `{wants_email}` · delete the account and its studies |
| `GET` | `/api/admin/users` · `/api/admin/users.csv` | admins: everyone · only those who agreed to email |
| `GET` | `/api/health` | liveness |

## Credits

- Workflow inspiration: [666ghj/MiroFish](https://github.com/666ghj/MiroFish) (AGPL-3.0, no code reused).
- Engineering guidelines in `CLAUDE.md`: [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) (MIT).
- Claude Code skills in `.claude/skills/`: [obra/superpowers](https://github.com/obra/superpowers) (MIT).
- Interface design rules: [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) (MIT; the v1 skill from its `taste-skill-classics` sibling repo is in `.claude/skills/taste-skill-v1`).
