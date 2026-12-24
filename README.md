# Olist text-to-SQL analytics assistant

This project builds a local SQLite database and a guarded Gemini text-to-SQL query pipeline, with a Streamlit interface for asking analytics questions.

## What is included

- `scripts/load_olist.py` builds `data/olist.db`.
- `scripts/verify_database.py` checks the database using read-only SQLite access.
- `src/validator.py` accepts a restricted, read-only subset of SQLite SELECT statements.
- `src/db.py` executes validated SQL read-only and restores the active database from `data/olist.db.gz` if it is missing.
- `src/config.py`, `src/llm.py`, `src/prompt.py`, and `src/pipeline.py` configure Gemini, define structured output, build the schema-aware prompt, and run/retry validated queries.
- `scripts/ask.py` is a command-line question runner.
- `app.py` provides the dark Streamlit question-and-answer interface; `src/ui.py` stores local question history and thumbs feedback in `data/log.db`.
- The app allows 10 submitted questions per browser session and 30 across the app per UTC day. Failed attempts count, and the shared count is reserved before calling Gemini.
- `eval/questions.yaml` contains a separate 50-question evaluation set, and `eval/run.py` supports offline reference review and explicitly opted-in live evaluation.
- `tests/` uses a fake LLM, so the test suite needs no API key.
- The raw CSVs stay in `data/raw/` and are never modified by these scripts.

## Set up and run (Windows PowerShell)

Run these commands from the existing project folder. They use the project virtual environment directly, so activating it is optional.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.load_olist
.\.venv\Scripts\python.exe -m scripts.verify_database
.\.venv\Scripts\python.exe -m pytest
Copy-Item .env.example .env
# Add your Gemini API key to .env, then run:
.\.venv\Scripts\python.exe -m scripts.ask "Top 5 categories by revenue last month"
```

To start the Streamlit interface from the project folder:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The interface shows the latest delivered-order purchase date and notes that the dataset is historical. It offers sample questions, session history, validated SQL, results, a suitable chart, a two-sentence summary derived from returned rows, CSV download, and thumbs feedback. Interaction metadata and feedback are written to `data/log.db`; the existing `*.db` ignore rule keeps this log database out of Git.

## Prepare and deploy to Streamlit Community Cloud

The project is prepared for a fresh cloud install. Git tracks the compressed database `data/olist.db.gz`, not the expanded `data/olist.db`, the raw CSVs, the question log, or your secrets. If the expanded database is missing, the app verifies and restores it from the gzip backup the first time it is queried.

### Local settings

Copy the example file and add your own API key locally:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set these values in `.env` and replace only the API-key placeholder with your own Google AI Studio key:

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=YOUR_GOOGLE_AI_STUDIO_API_KEY
```

The app loads these values from `.env` for local work. `.env` is ignored by Git; do not paste your key into source code, this README, or a chat. You can run locally with:

```powershell
Set-Location D:\projects\new_project
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Create a GitHub repository

Do this only after checking and approving the proposed file list for this project:

1. Sign in to [GitHub](https://github.com), choose **New repository**, enter a repository name (for example, `olist-text-to-sql`), and choose Public or Private. A public repository is simpler to connect; the dataset is licensed CC BY-NC-SA 4.0, so keep its attribution and license in this README if you make it public.
2. Leave **Add a README**, **.gitignore**, and **license** unchecked. This folder already contains project files, and starting with an empty repository avoids a first-push conflict.
3. In PowerShell, go to the existing project folder, initialize Git, add only the approved file list, and inspect what is staged before committing:

   ```powershell
   Set-Location D:\projects\new_project
   git init -b main
   git add <the approved file paths>
   git status --short
   git diff --cached --name-only
   ```

4. Confirm the staged list contains `data/olist.db.gz` and does not contain `.env`, `.streamlit/secrets.toml`, any `.db`/log file, or `data/raw/`. Then commit and connect the empty GitHub repository:

   ```powershell
   git commit -m "Prepare Olist analytics assistant"
   git remote add origin https://github.com/<your-github-name>/<repository-name>.git
   git push -u origin main
   ```

Do not include your API key in GitHub. The compressed database contains the Olist dataset and is about 48.7 MB; the license and attribution are documented below.

### Deploy the repository

1. Open [Streamlit Community Cloud](https://share.streamlit.io/) and sign in with GitHub. Authorize access to the repository (private repositories require granting Streamlit access).
2. Choose **Create app**, select the repository, the `main` branch, and `app.py` as the main file path.
3. In **Advanced settings**, choose Python 3.13 if it is offered, and enter the following in the **Secrets** box in TOML format. Replace the API-key placeholder privately; never commit this value:

   ```toml
   LLM_PROVIDER = "gemini"
   LLM_MODEL = "gemini-3.5-flash-lite"
   LLM_API_KEY = "YOUR_GOOGLE_AI_STUDIO_API_KEY"
   ```

4. Deploy the app. It installs dependencies from `requirements.txt`; the database is restored from `data/olist.db.gz` automatically. If you update secrets later, use the app's settings in Community Cloud.

The code prefers Streamlit secrets when running in Streamlit and falls back to `.env` for local work. The secrets file `.streamlit/secrets.toml` is also excluded from Git. Read the official [Community Cloud deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), [secrets guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management), and [dependency guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies) if the interface changes.

### Limits and guardrails

- Each browser session can submit at most 10 questions. The shared app counter allows at most 30 submitted questions per UTC day; failed model or query attempts consume a slot.
- The shared counter is held in SQLite at `data/log.db` and uses an atomic reservation. If the counter cannot be checked, the app blocks the Gemini request. This is a simple per-instance quota guard, not a durable billing limit: Community Cloud may discard local files on restart or redeploy, which resets the shared counter.
- SQL must pass the SQLGlot validator, which permits one allowlisted `SELECT` statement over project tables and the `sales` view. SQLite separately runs in read-only mode with an authorizer, a 10-second timeout, and a 500-row result cap. SQL retries are validated as well.
- The API key is never written to the app's query log. Questions, generated SQL, outcomes, errors, latency, retries, and feedback are stored in the local `data/log.db`; because Community Cloud's local filesystem is not a permanent log store, logs can be lost when the app restarts.
- Only use this assistant with non-sensitive analytics questions. The request is sent to Google Gemini, subject to Google's terms and privacy policies.

## Evaluation result

The self-written evaluation set scored **44/50 (88%) on 24 December 2026**. It contains 15 easy, 20 medium, and 15 hard questions. The known failures included category-language mismatches, row multiplication from joining reviews, grouping at the wrong level, treating the text `'NULL'` as SQL `NULL`, and references to a seller column not present in the `sales` view or an incorrect join. This is a small self-authored test set, not a guarantee of accuracy; review generated SQL and results before relying on them.

## Review and run the evaluation

Build the reference review without making any LLM requests:

```powershell
.\.venv\Scripts\python.exe -m eval.run --build-review
```

This runs every reference query through the same SQL validator and read-only database access used by the app, then writes each question, its SQL, and up to five result rows to `eval/review.md`. The live Gemini evaluation is a separate, explicit action and must only be run after the question set is reviewed and approved:

```powershell
.\.venv\Scripts\python.exe -m eval.run --run
```

Live mode pauses between questions and checkpoints to the Git-ignored `data/eval-progress.json`. Each outcome stores the generated SQL attempts and the returned result columns/rows (up to the database's 500-row cap), alongside errors and scores; it never stores the API key. Live evaluation reports to `eval/results.md`. If Gemini's quota is reached, that question is recorded as an API-limit event—not a wrong answer—and the run pauses. Continue later with:

```powershell
.\.venv\Scripts\python.exe -m eval.run --run --resume
```

The `.env` values are:

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
LLM_API_KEY=YOUR_GOOGLE_AI_STUDIO_API_KEY
```

Replace the final value with your key, without quotes. Do not share or commit `.env`; `.gitignore` excludes it. The example file leaves the key empty.

As checked on 2026-12-24, Google's official model page lists `gemini-3.5-flash-lite` as stable and shows free-tier input/output. Google's free-tier terms state that prompts and responses may be used to improve Google products; review the [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) and [model details](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) before sending information. The official [structured-output guide](https://ai.google.dev/gemini-api/docs/structured-output?lang=python) demonstrates Pydantic JSON schemas. This project requires `google-genai` 2.x or newer because older SDK versions are incompatible with the current Interactions API; the [migration guide](https://aistudio.google.com/docs/interactions-breaking-changes-may-2026) documents the change.

The loader checks for all nine CSV files before it starts. It builds a temporary database beside `data/olist.db` and replaces the target only after all records load and integrity, foreign-key, and view checks pass. If any step fails, the temporary file is cleaned up and the previous database is left in place. If there is no previous database, no final database is installed on failure.

The loader reads CSVs in pandas chunks. A row-count mismatch or invalid value stops the build rather than silently dropping data. Geolocation is the intentional exception to one-source-row/one-database-row loading: the raw rows are grouped by postal-code prefix into one summary row per prefix.

The SQLite database is 113,106,944 bytes (113.1 MB). Its gzip backup, `data/olist.db.gz`, is 48,726,630 bytes (48.73 MB; 46.47 MiB). The backup is lossless and has been round-trip checked. The ignore rules exclude gzip files generally but allow this specific backup to be tracked. The active `.db` remains ignored.

## Tables, keys, and relationships

The nine database tables are `customers`, `geolocation`, `orders`, `order_items`, `order_payments`, `order_reviews`, `products`, `sellers`, and `category_translation`. IDs and labels are stored as text, timestamps as ISO-formatted text, measures as SQLite `REAL`, and counts/scores as `INTEGER`. SQLite does not have a dedicated timestamp type; keeping the original timestamp strings preserves their displayed values.

| Table | Key / relationship decision |
|---|---|
| `customers` | `customer_id` is the primary key. `customer_unique_id` is not unique in this data. |
| `geolocation` | One row per `geolocation_zip_code_prefix`, which is the primary key. Latitude and longitude are arithmetic means across that prefix's source rows. City and state come from the most frequent city/state pair; ties are broken alphabetically by city, then state. |
| `orders` | `order_id` is the primary key; `customer_id` references `customers`. |
| `order_items` | Composite primary key `(order_id, order_item_id)`; order, product, and seller references are enforced. |
| `order_payments` | Composite primary key `(order_id, payment_sequential)`; order references are enforced. |
| `order_reviews` | Composite primary key `(review_id, order_id)` because `review_id` alone repeats; order references are enforced. |
| `products` | `product_id` is the primary key. Category text has no translation foreign key because the translation file is incomplete. |
| `sellers` | `seller_id` is the primary key. |
| `category_translation` | `product_category_name` is the primary key. |

Tables with natural or composite primary keys use SQLite `WITHOUT ROWID` storage, so SQLite does not keep a separate rowid plus a duplicate primary-key index. The payment primary key begins with `order_id`, so no duplicate single-column payment-order index is created. Other indexes support order/customer/item/product/seller joins and postal-code/category lookups. Postal codes are not constrained to geolocation: profiling found customer and seller postal codes that have no matching geolocation prefix in the supplied file. The loader also checks measured values against observed ranges: item prices/freight are nonnegative, payment values/installments are nonnegative, payment sequence numbers are positive, and review scores are from 1 through 5.

## `sales` view

`sales` has exactly these columns, in this order: `order_id`, `order_date`, `category_english`, `customer_state`, `seller_state`, `price`, `freight_value`, `order_status`. It has one row per order item. `order_date` comes from `order_purchase_timestamp`; category names use the English translation when available and otherwise the original category name. If the original category itself is missing, the view value remains `NULL`.

## Validated SQL

`src/validator.py` parses with SQLGlot's SQLite dialect. It accepts one SELECT statement (including CTEs and set operations), only the project's nine tables and `sales`, and only functions in its explicit allowlist. It rejects writes, schema changes, multiple statements, qualified/system tables, table-valued functions, and non-allowlisted functions.

`src/db.py` opens the database with SQLite URI `mode=ro`, enables `query_only`, and installs a SQLite authorizer that independently denies writes, PRAGMA, ATTACH, unlisted tables, and unlisted functions. Queries have a 10-second execution timeout and return at most 500 rows; the result reports whether it was truncated. If `data/olist.db` is absent, the module decompresses the checked gzip backup to a temporary file, validates the SQLite integrity/schema, and installs it without overwriting an existing file.

`src/prompt.py` provides the database schema, relationships, business rules, delivered-order as-of date, and eight question/SQL examples. Revenue means delivered item `price` (not freight); “last month” is the previous calendar month relative to the as-of date. `src/pipeline.py` validates each generated query before calling `src/db.py`; it allows at most two repair retries after a failed query. `scripts/ask.py` runs the pipeline before a UI is available.

## Profile of the supplied CSVs

The files were profiled before choosing the constraints. Counts below describe the supplied files; exact duplicate counts are complete-row duplicates.

| CSV | Source rows | Exact duplicate rows | Missing values found |
|---|---:|---:|---|
| customers | 99,441 | 0 | None |
| geolocation | 1,000,163 | 261,831 | None |
| orders | 99,441 | 0 | `order_approved_at`: 160; `order_delivered_carrier_date`: 1,783; `order_delivered_customer_date`: 2,965 |
| order_items | 112,650 | 0 | None |
| order_payments | 103,886 | 0 | None |
| order_reviews | 99,224 | 0 | `review_comment_title`: 87,658; `review_comment_message`: 58,274 |
| products | 32,951 | 0 | Category, name length, description length, and photos quantity: 610 each; weight and each dimension: 2 each |
| sellers | 3,095 | 0 | None |
| category translation | 71 | 0 | None |

Key and relationship findings:

- The three order-item, payment, and review composite keys listed above were unique across all source rows. `review_id` by itself had repeats; `customer_unique_id` had 96,096 distinct values among 99,441 rows.
- All order-to-customer, item-to-order/product/seller, payment-to-order, and review-to-order references matched source parent IDs.
- The geolocation source has 1,000,163 rows and 19,015 distinct postal-code prefixes; the database therefore has 19,015 geolocation rows. Coordinates are averaged per prefix and the city/state pair is selected by frequency as documented above.
- The product CSV contains 73 distinct nonblank category names; two category names (appearing on 13 product rows) have no translation entry. The 610 products with a missing category remain valid.
- 278 customer rows and 7 seller rows have postal prefixes absent from geolocation, so those prefixes are indexed but not foreign keys.
- Purchase timestamps run from `2016-09-04 21:15:19` through `2018-10-17 17:30:18`. The delivered-order as-of date is the latest purchase date among orders with status `delivered`: `2018-08-29`. The verifier checks this definition against the raw orders CSV.
- Delivered orders in 2018: January 7,069; February 6,555; March 7,003; April 6,798; May 6,749; June 6,099; July 6,159; August 6,351; September through December 0 each. There are 775 orders without items, so the latest order in the full `orders` table need not appear in the `sales` view.
- Observed measure ranges include item price `0.85–6735.00`, freight `0.00–409.68`, payment value `0.00–13664.08`, review score `1–5`, and payment installments `0–24`. Product dimensions and weights retain their available source precision; geolocation coordinates are averaged per postal-code prefix.
- Other observed date ranges: approvals `2016-09-15`–`2018-09-03`; carrier handoff `2016-10-08`–`2018-09-11`; customer delivery `2016-10-11`–`2018-10-17`; estimated delivery `2016-09-30`–`2018-11-12`; shipping limit `2016-09-19`–`2020-04-09`; review creation `2016-10-02`–`2018-08-31`; review answer `2016-10-07`–`2018-10-29`.
- Other observed numeric ranges: payment sequence `1–29`; geolocation latitude `-36.6054–45.0659` and longitude `-101.4668–121.1054`; product name length `5–76`, description length `4–3992`, photo count `1–20`, weight `0–40,425 g`, length `7–105 cm`, height `2–105 cm`, and width `6–118 cm`.

## Dataset attribution and license

Dataset: **Brazilian E-Commerce Public Dataset by Olist**, provided by Olist and hosted on Kaggle. Kaggle identifies its license as **CC BY-NC-SA 4.0**. Attribution is required; the license is non-commercial and share-alike. Review the [full license terms](https://creativecommons.org/licenses/by-nc-sa/4.0/) before sharing or reusing the dataset or derived material.

Source page and license metadata: [Olist dataset on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce).
