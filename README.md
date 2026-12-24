# Olist Text-to-SQL Analytics Assistant

Ask questions in plain English about the historical Olist e-commerce dataset. The app uses Gemini to generate SQL and a Streamlit interface to show results.

[Open the live demo](https://text-to-sql-777.streamlit.app/)

![Screenshot of the Olist Text-to-SQL Analytics Assistant showing a revenue chart and insight](docs/screenshot.png)

## Features

- Explore orders, products, sellers, payments, and reviews.
- View generated SQL, result tables, charts, short insights, and downloadable CSVs.
- Browse question history and submit feedback.
- Upload and analyze one CSV in an isolated temporary database.
- Restore the SQLite database from the included compressed backup when needed.
- See the historical delivered-order as-of date: **2018-08-29**.

## Run locally

Use Python 3.13 and PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Add your Gemini settings to `.env`:

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=YOUR_GOOGLE_AI_STUDIO_API_KEY
```

Start the app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

For Streamlit Community Cloud, deploy `app.py` from your repository and add these values in the app's **Secrets** settings:

```toml
LLM_PROVIDER = "gemini"
LLM_MODEL = "gemini-3.5-flash-lite"
LLM_API_KEY = "YOUR_GOOGLE_AI_STUDIO_API_KEY"
```

Keep the API key private. Use `.env` locally or Streamlit Secrets in the cloud; neither belongs in Git.

## Guardrails

- Only one allowlisted `SELECT` query is accepted. SQLite uses read-only access and an authorizer; queries time out after 10 seconds and return at most 500 rows.
- SQL repair attempts are validated before execution.
- The app allows 10 submitted questions per browser session and 30 per app instance per UTC day. Failed attempts count. The local counter can reset when the cloud app restarts.
- Questions and generated SQL are sent to Gemini. Do not submit sensitive information.

## CSV upload privacy

CSV uploads are limited to 10 MB, 100,000 rows, and 50 columns. Each active upload uses a separate temporary SQLite database; uploaded rows are not sent to Gemini or saved in query logs. The question and normalized column names/types are sent to Gemini, and upload questions use the same session and daily limits as Olist questions. Temporary databases are cleaned up after 60 minutes of inactivity or 4 hours total while the app is active; stale files are cleared when CSV mode starts. The design assumes one app instance; session isolation is not account authentication. The shared public demo is not appropriate for confidential or regulated data.

## Evaluation

The self-written evaluation scored **44/50 (88%) on 24 December 2026**. Known failure types included category-name language mismatches, inflated results from review joins, incorrect grouping levels, confusing text `'NULL'` with SQL `NULL`, and invalid seller-column references or joins.

## Dataset credit and license

This project uses the **Brazilian E-Commerce Public Dataset by Olist**, hosted on [Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). The dataset is licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/): provide attribution, use it non-commercially, and share adaptations under the same license.
