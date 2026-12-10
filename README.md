# CS 439: AI Spending & Subsequent Revenue Growth

## Overview
This project tests whether corporate AI spending proxies (CapEx and R&D relative
to revenue) are associated with subsequent revenue growth across Nasdaq/tech-heavy
public companies. It downloads SEC EDGAR XBRL data, stores the panel in PostgreSQL,
runs lag correlations and group comparisons, trains a random-forest classifier,
and saves the charts below under `figures/`.

## Requirements

- Python 3.10 or newer
- PostgreSQL 14 or newer is recommended
- `psql` and a PostgreSQL account with permission to create the project database,
  tables, indexes, and insert rows
- Network access to `data.sec.gov` for live SEC data(if its not available the project will use fallback_companies.csv instead)

The Python dependencies are listed in `requirements.txt`.

## PostgreSQL setup

Start PostgreSQL using the method for the local operating system, then create the
database. Replace `DB_USER` if the database role has a different name.

macOS example using Homebrew:

```bash
brew install postgresql@14
brew services start postgresql@14
createdb cs439_ai_roi
```

Other PostgreSQL installations can use:

```bash
psql -U postgres
CREATE DATABASE cs439_ai_roi;
\q
```

## Environment configuration

Create a `.env` file in the project root:

```dotenv
DB_NAME=cs439_ai_roi
DB_USER=your_postgres_user
DB_PASSWORD=your_password_if_required
DB_HOST=localhost
DB_PORT=5432
SEC_USER_AGENT=CS439 final project your_email@example.edu
```

`DB_PASSWORD` may be omitted when the local PostgreSQL authentication method does
not require a password. `SEC_USER_AGENT` is required by the SEC and must contain a
real project/contact email.
(I have already included my own .env file)

## Python setup

```bash
cd /path/to/final_project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Windows, activate the virtual environment with
`.venv\Scripts\activate` instead.

## Initialize the schema

The schema is in [`sql/schema.sql`](sql/schema.sql). `python run_all.py` applies
it automatically before loading data, but it can also be initialized directly:

```bash
psql -U "$DB_USER" -d cs439_ai_roi -f sql/schema.sql
```

If `DB_USER` is a shell variable, set it first or replace it with the PostgreSQL
role name. The schema creates:

- `companies`
- `quarterly_financials`
- `analysis_results`
- indexes on the financial and analysis tables

## Load a small sample

This optional smoke test adds two companies and four quarterly observations.
Run it after initializing the schema.

A standalone copy is available at
[`sql/sample_data.sql`](sql/sample_data.sql):

```bash
psql -U your_postgres_user -d cs439_ai_roi -f sql/sample_data.sql
```

### Run the sample without PostgreSQL

CodeBench or another environment without PostgreSQL can run the bundled sample
directly. It uses only the Python standard library and does not connect to a
database:

```bash
python run_sample.py
```

The standalone sample is in [`data/sample_quarterly_financials.csv`](data/sample_quarterly_financials.csv).
It prints the loaded rows, AI spending summary, forward-growth summary, and
company/quarter record count. This is a data smoke test, not the full SEC
analysis in `run_all.py`.

```bash
psql -U your_postgres_user -d cs439_ai_roi <<'SQL'
INSERT INTO companies (cik, ticker, company_name, sector)
VALUES ('0000320193', 'AAPL', 'Apple Inc.', 'Technology')
ON CONFLICT (cik) DO UPDATE
SET ticker = EXCLUDED.ticker,
    company_name = EXCLUDED.company_name,
    sector = EXCLUDED.sector;

INSERT INTO quarterly_financials (
  company_id, fiscal_year, fiscal_quarter, calendar_year, calendar_quarter,
  period_end_date, revenue, capex, rnd_expense, ai_spend_proxy,
  ai_spend_share, yoy_rev_growth, fwd_4q_rev_growth
)
SELECT company_id, 2023, 1, 2023, 1, '2023-03-31',
       90000000000, 3000000000, 7000000000, 10000000000,
       0.111111, 0.020000, 0.050000
FROM companies WHERE cik = '0000320193'
ON CONFLICT DO NOTHING;

INSERT INTO quarterly_financials (
  company_id, fiscal_year, fiscal_quarter, calendar_year, calendar_quarter,
  period_end_date, revenue, capex, rnd_expense, ai_spend_proxy,
  ai_spend_share, yoy_rev_growth, fwd_4q_rev_growth
)
SELECT company_id, 2023, 2, 2023, 2, '2023-06-30',
       95000000000, 3200000000, 7200000000, 10400000000,
       0.109474, 0.030000, 0.060000
FROM companies WHERE cik = '0000320193'
ON CONFLICT DO NOTHING;
SQL
```

Verify the rows:

```bash
psql -U your_postgres_user -d cs439_ai_roi -c \
  "SELECT c.ticker, q.calendar_year, q.calendar_quarter, q.revenue
   FROM quarterly_financials q JOIN companies c USING (company_id)
   ORDER BY q.calendar_year, q.calendar_quarter;"
```

The two-row sample verifies the database connection and schema only; it is too
small for the statistical analyses and random-forest run.

## Run the project

With PostgreSQL running and `.env` configured:

```bash
python run_all.py
```

The run downloads the SEC company universe or uses `data/fallback_companies.csv`
when network access fails, applies the SQL schema, loads or updates financial
rows, calculates lag correlations and high/low spending comparisons, trains the
random forest, writes results to `analysis_results`, and creates five PNG charts.

## Successful-run walkthrough

A successful run has this general console flow:

```text
Loaded/updated N quarterly rows.

| Group comparison (forward 4-quarter growth) | Value |
|---|---:|
| Mean, top spending quartile | ... |
| Mean, bottom spending quartile | ... |
| Difference and 95% CI | ... |
| p-value | ... |
| Cohen's d | ... |

| Test-set metric | Random forest | Majority baseline |
|---|---:|---:|
| Accuracy | ... | ... |
| F1 | ... | ... |

Finished analysis and saved charts to /path/to/final_project/figures.
```

The exact values depend on the SEC observations available in the run. A run is
also considered successful only if it produces these reviewable outputs:

- `figures/fig1_high_vs_low_growth.png`
- `figures/fig2_scatter_spend_vs_growth.png`
- `figures/fig3_lag_correlation.png`
- `figures/fig4_by_industry.png`
- `figures/fig5_feature_importance.png`

These chart files are included in the repository and can be used to review the
project without starting PostgreSQL. Stored analysis output can also be queried
after a run:

```sql
SELECT analysis_type, metric_name, lag_quarters, metric_value,
       ci_lower, ci_upper, p_value, sample_size
FROM analysis_results
ORDER BY run_timestamp DESC, result_id;
```