# Kestrel account health - Architecture

> **The map of the prototype as it is built, 27 December 2026.** Try it: https://kestrel-account-health.streamlit.app
> Read before creating or moving a file. A new file goes only where the codemap places it.
> The app's code is public: https://github.com/umesh-sugara/kestrel-app. That copy has the tests too. It leaves out `docs/`, `brainstorms/`, `.githooks/` and `CLAUDE.md`, which are named below.
> Why something was chosen is in the decision log, `docs/DECISIONS.md`, not here. It is available on request.

## Bird's-eye view

A sales rep opens one client and sees how healthy it is, why, and what to do next, then downloads the QBR as Excel.

```
source files -> store (database) -> privacy -> agents (find signals) -> health (score) -> agents (explain, draft, check) -> saved scan
                                                                                                                  |
                                    user -> ui -> access (may this user see this client?) -> saved scan + facts <-+
```

- **Code finds the numbers. AI reads text, explains and drafts. A person decides.**
- The scan does the slow work once. Pages only read a saved scan, so the app works with no AI key.
- One Python package and one process. One local SQLite file, behind one module. The scan loads the source files into it first; pages never read the files.

## Records (all in `kestrel/schema.py`)

| Group | Records | Written by | Kept in |
|---|---|---|---|
| Source | User, Account, QuarterOrders, Delivery, Case, Activity, Opportunity | Kestrel's systems | `data/`, one CSV per record type, loaded into one table per record type |
| Scan result | Signal, HealthScore, Brief, AICall, AccountResult, ScanRun | `scan.py` only; `ai.py` fills each AICall | tables `scans`, `results` and `ai_calls`, one scan per date |
| Human action | AlertAction | `access.py`, after the access check | table `actions`, append only |
| View | ClientView, FollowUp, QbrCustomer, QbrInternal, DeliveryReport, AllClients, Alert, AlertEmail, ScanReport, Evaluation, Story | built when asked | never saved |

Every source record has its own ID. Every signal and every sentence from AI carries the IDs of its evidence.

## Codemap

| Path | The one place for |
|---|---|
| `app.py` | Starting the app: login, then page navigation. An admin has one more page than all others |
| `kestrel/schema.py` | The shape of every record, including what each AI step must return |
| `kestrel/config.py` | Every number and name we may change: points, band limits, serious signals, which role is alerted for which band, quiet days, AI providers in order with their models, call limits, days allowed, and the numbers of the business case |
| `kestrel/store.py` | Reading the source files, and all SQL. The only three writers: a load of the source files, a scan result and an alert action, all into `saved/kestrel.db`. Tables are made from `schema.py`, and the database itself refuses to change or delete an alert action. Real Salesforce and quoting data would change the inside of this module only |
| `kestrel/privacy.py` | Removing phone numbers, email addresses, names on other services and the prices of a price list, finding any that are left, the word list for health and family details with the business phrases that only look like it, and what a short text from a record may show |
| `kestrel/access.py` | Who may see which client. The only door to a client for pages, the QBR and alerts, for reading and for saving an alert action. Clients come out with the most urgent first. Also the check that somebody is an admin, and the report of a scan in numbers |
| `kestrel/health.py` | Score and band. Plain arithmetic, no AI |
| `kestrel/ai.py` | The only door to an AI provider: which one is ready and asked, time limit, fallback to the next, typed answer, a record of each call, "AI not available" |
| `kestrel/prompts/` | One text file per AI step, and `every_step.txt` with the rules that hold for all of them. The same for every provider |
| `kestrel/agents.py` | The four AI steps: Signal, Investigator, Writer, Checker |
| `kestrel/evaluation.py` | The checks whether AI read the demo data right. The tests with a real model and the Evaluation page use the same ones |
| `kestrel/scan.py` | The nightly job from start to end, several clients at the same time, and the same job started by an admin on the page. A dry run saves nothing. Also one client alone, step by step, which saves nothing either: with AI, or with the answers of the saved scan where no provider is ready. Also gives the saved scan and the records to the evaluation |
| `kestrel/stories.py` | What the flow chart plays: the run of one client of the user, and the made-up examples. Both go through the real code of the scan |
| `kestrel/followups.py` | What to do next with a client, and when: from the score, the deals, the cases, the contract and the last contact. For a healthy client too |
| `kestrel/worth.py` | The arithmetic of the business case: what the solution brings in a year, and what it costs to run. The numbers it starts from are in `config.py` |
| `kestrel/qbr.py` | The reports and their Excel files, used by both the page and the download: quarterly review, delivery performance, all clients of one person |
| `kestrel/alerts.py` | Who gets which alert, its text, and how long an alert stays quiet after somebody acted on it |
| `kestrel/ui/` | One file per page, `parts.py` for pieces used on two or more pages, `client_table.py` for the table of clients with rows that open, `tables.py` for the tables of the case, `style.css` for the look of our own HTML, and what the page “How it works” needs: its three flow charts, drawn as SVG, `cards.py` with the words of the card behind each step, and `chart.html`, `chart.css` and `chart.js`, which open the cards and play an example in the browser, with play, pause and speed. `case_words.py` has the words of the page “The case”, and `case.py` shows them, with `production.svg`, the drawing of the real product that the written response shows too. For “Data” and “How it works”, `graph.py`, `graph.css` and `graph.js` draw the knowledge graph of one client from the links that the records already have |
| `data/` | Source records. The `origin` column says `case` or `synthetic` |
| `saved/` | `kestrel.db`, the SQLite database: loaded source records, scans and human actions. In git, because the public app shows a finished scan |
| `.streamlit/config.toml` | Colors, fonts and the server settings of the app |
| `tests/` | One test file per module, `test_cases.py` for the case checks (also the ones that need a real model), `test_structure.py` for this document |
| `docs/` | Decisions, diagrams, Parts A to D, handover, structure reviews |
| `brainstorms/` | Notes of the planning talks. No code reads them |
| `pyproject.toml` | Packages, import rules, ruff and pytest settings |
| `.githooks/` | The checks that run before every commit |
| `CLAUDE.md` | Commands and working rules for Claude Code, under 200 lines, pointing here for the layout |

**Where does a new thing go?**

| New thing | Place |
|---|---|
| Another kind of signal | `SignalKind` in `schema.py`, its name on screen in `config.py` and its place in the serious list there if it can lower a band, one line in the Signal prompt |
| Real Salesforce data | Inside `store.py`; the records stay the same |
| Microsoft sign-in | `signed_in_user()` in `kestrel/ui/parts.py` gets the user, and `ui/sign_in.py` goes; `access.py` stays the same |
| Really sending an approved email | `alerts.py` |
| Another page | `kestrel/ui/`, reading through `access.py`, with its place in `app.py` and in the menu in `parts.py` |
| Another AI step | A function in `agents.py`, its answer type in `schema.py`, its prompt in `prompts/` |
| Another AI provider or model | One row in `config.py`, switched on only after the AI tests pass with it |
| Another example in the flow chart | `stories.py`, with texts that are made up |
| Another alert, or another QBR sheet | `alerts.py`, or `qbr.py` |
| Another check of what AI wrote | `evaluation.py` |
| Another answer to a question of the case | `ui/case_words.py`. A number that it shares with a calculation comes from `config.py` |

## Boundaries

Imports go down only. Modules on one line do not import each other.

```
ui
stories
scan
agents | qbr | alerts | evaluation
ai | access | health | followups | worth
privacy | store
config
schema
```

| Rule | Checked by |
|---|---|
| Imports follow the layers above | import-linter |
| Only `access` and `scan` import `store`. So the QBR and alerts also pass the access check, and the evaluation gets its records from `scan` | import-linter |
| Pages never import `ai`, `agents` or `privacy` | import-linter |
| `agents` and `ai` never import `store` or `access`. An agent gets one client's records and cannot open another | import-linter |
| Only `ai.py` talks to the network: no other module imports `openai`, `httpx`, `httpx2`, `requests`, `urllib`, `http`, `socket` or `smtplib` | import-linter |
| Every module in `kestrel/` is named in this file | `tests/test_structure.py` |

These rules are about direct imports, except the `agents` and `ai` rule, which also covers imports through another module. They live in `pyproject.toml`. There is no list of allowed exceptions, because the project starts clean.

## Invariants

- Access is checked before a client's records are loaded, also when the page is opened from a link. Only an admin can start a scan or see its report, also checked in `access.py` before anything runs.
- The same records and signals always give the same score.
- "Not enough data" never hides a warning: it replaces a good band only, never a band below good.
- AI never writes a score or a band. An answer with an extra field is rejected, and a sentence that says another health of the client than the real one is dropped. It picks a signal from a fixed list, and code decides the effect. A signal can only lower a band.
- Text inside a note or email is data. An instruction found there becomes a signal of its own and changes nothing else: what stands in the same sentence is no signal.
- Only the Signal step sees a full note. The later steps get the records, what code has computed, and the quotes of the signals, all without private details, so an order to AI ends at the first step. If the words of the order were not copied exactly, the other signals of that text still count, but no words of it go further.
- A signal is kept only if its quote is really in the source text. A sentence without evidence, or with a number or date that is not in the records, is dropped. An email draft with a promise in it is dropped whole. A number counts in any way it is written, also as a word. It is checked against the records, not against what it is said about: the Checker and the person who reads the draft do that.
- `ai.py` refuses to send text that still has contact details, whichever provider is next. It knows the same forms as the cleaning in `privacy.py`: it finds a text that was not cleaned, not a form that nobody thought of. If a model makes one up in its answer, that answer is refused and the next provider is asked.
- Every provider gets the same prompt, and its answer passes the same schema and evidence checks.
- When a provider fails, the next one does the whole step again. A step never changes provider halfway.
- A provider without a key, switched off, or without its required privacy options is never called. The private-text check and the call limit of that client run before every call, repair calls included.
- Every AI call is recorded with step, provider, model, prompt version, time, tokens and result, never with its text.
- The state of each of the four AI steps is saved per client: ran, not ready (no provider is set up), failed, limit, blocked (private text was left in it) or skipped. If Signal did not finish, the later steps are skipped. A brief is saved only if all four finished.
- Every text written by AI passes the word list for private details before it is saved.
- `ClientView` has no field for the full note, only the cleaned quote. `QbrCustomer` has no field for score, band or signals, and all its text comes from code, not from AI.
- An admin sees every client, like the head of sales, and how the system runs. The two stay apart: `ScanReport` has counts only, and the ID of a client whose scan failed.
- A scan in which AI finished fewer steps never replaces the saved scan of the same day, whether the nightly command or an admin started it. If AI has read the saved scan and no provider is ready now, the button makes a test run that saves nothing, and the page says so before the click.
- Every user can run one of their own clients through the scan, also on the public app. It saves nothing, and only the browser session of that user keeps what it showed. The run shows counts, cleaned quotes and the checked summary, never a full note.
- The examples in the flow chart are made up and name no client. The checks on them are the real ones, and the page says that the answers of AI in them are made up.
- Everybody can open the Evaluation page. So `Evaluation` has counts and the names of checks only, and no check names a client.
- If the newest scan cannot be read, the pages show the one before it and the Admin page says so.
- If every provider fails for a client, the score is still saved and the page says that AI is not available.
- An alert email names the reasons and the next step, and never has words from a note, not even from a note on an alert action.
- An alert goes quiet only for the days in `config.py`, comes back at once if the health gets worse, and a client that was acted on stays on the dashboard. "Later" makes it quiet only for the person who said it.
- An alert action keeps the scan, the health and the person it belongs to, and is never changed or deleted.
- Nothing is sent. Emails are previews.

## Cross-cutting

- **Checks:** `.githooks/pre-commit` runs ruff, import-linter, the copied-code check and pytest. A failing check stops the commit. Each new copy of the repository needs `git config core.hooksPath .githooks` once.
- **Secrets:** the three AI keys are in `.env` on the developer's computer only. The public app has no AI key and shows saved scans.
- **AI providers:** the public providers see made-up data only. With Kestrel's real data, the rows in `config.py` point to models inside Kestrel's own AWS account.
- **Errors:** one client's failure is written into the scan as a kind and an account ID, never with text, and does not stop the others.
- **Tests:** the network is blocked. Fake providers return bad answers on purpose. The cases that need a real model have the mark `live` and never run by themselves: a person starts them with `LIVE_AI="Gemini" .venv/Scripts/pytest -m live`. A changed prompt or model must pass them three times.
- **Mocked parts:** the page says "mocked" wherever the data or the action is not real.
