# Kestrel account health

Shows a sales rep how healthy each client is, why, and what to do next.

Live app: https://kestrel-account-health.streamlit.app. Pick a demo user, there is no password. If the app is asleep, one button wakes it.

Kestrel Industrial Supplies, its people and its clients are fictional. This is a proof of concept, not a product.

## What is real and what is mocked

| Part | In this demo |
|---|---|
| Score and health of a client | Real. Code calculates them from the records, never AI |
| Summary, evidence and email draft | Written by AI during a scan, then checked by code and by a second AI step. The app shows the saved scan |
| "Run it now" on the page "How it works" | Real: one client goes through all steps while you watch. Without an AI key it uses the AI answers of the saved scan, and says so. Nothing is saved |
| Reports in Excel | Real files, filled by code. The layout is a sample |
| Later phases (deal dates, call notes, forecast, proposals) | Planned, not built |
| Who may see which client | Real rule: a rep sees only their own clients, a manager only their region. The head of sales and the admin see all |
| Data | Mocked: fictional records in `data/`, not Salesforce. Rows marked `synthetic` were added for the demo |
| Sign-in | Mocked: pick a demo user. The real product would use Microsoft Entra ID |
| Alerts and emails | Mocked: a preview, nothing is sent |

The mobile number in one call note is a dummy, 90000 00000. The tests use the same one.

## Run it

Needs [uv](https://docs.astral.sh/uv/). It installs Python 3.13 if it is missing.

```
uv sync --no-dev
uv run --no-dev streamlit run app.py
```

Then open http://localhost:8501 and pick a demo user. No AI key is needed.

All visitors of the live app share one demo database. If somebody answers an alert there, everybody sees the answer until the app restarts.

## Look inside

The app explains itself:

| Page | What it shows |
|---|---|
| Clients | All clients in one table, the most urgent first. A click opens the reasons and the next steps |
| Reports | The quarterly review, the delivery performance and the internal files, as Excel |
| How it works | The workflow with every system, examples that move through it, and the plan by phase |
| Data | The records platform by platform, and which ones are made up |
| Evaluation | What is checked, and what nobody has measured yet |
| The case | Each question of the case study with a short answer, the business case with a calculator, and how AI was used |

`ARCHITECTURE.md` says what belongs where, and which rules the checks enforce.

```
uv sync
uv run pytest -n 6
uv run lint-imports
```

The tests need no AI key and no network.
