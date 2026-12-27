# Kestrel account health

Shows a sales rep how healthy each client is, why, and what to do next.

Live app: https://kestrel-account-health.streamlit.app. Pick a demo user, there is no password. If the app is asleep, one button wakes it.

Kestrel Industrial Supplies, its people and its clients are fictional. This is a proof of concept, not a product.

## What is real and what is mocked

| Part | In this demo |
|---|---|
| Score and health of a client | Real. Code calculates them from the records, never AI |
| Summary, evidence and email draft | Written by AI during a scan, then checked by code and by a second AI step. The app shows the saved scan |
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

Three pages of the app explain it: "Data" shows the records platform by platform, which ones are made up, and how they come together for one client. "How it works" has the flow charts, and "Evaluation" shows what is checked and what nobody has measured yet.

`ARCHITECTURE.md` says what belongs where, and which rules the checks enforce.

```
uv sync
uv run pytest -n 6
uv run lint-imports
```

The tests need no AI key and no network.
