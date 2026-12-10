-- Optional PostgreSQL smoke-test data.
-- Run after sql/schema.sql:
-- psql -U your_postgres_user -d cs439_ai_roi -f sql/sample_data.sql

INSERT INTO companies (cik, ticker, company_name, sector)
VALUES
    ('0000320193', 'AAPL', 'Apple Inc.', 'Technology'),
    ('0000789019', 'MSFT', 'Microsoft Corporation', 'Technology')
ON CONFLICT (cik) DO UPDATE
SET ticker = EXCLUDED.ticker,
    company_name = EXCLUDED.company_name,
    sector = EXCLUDED.sector;

INSERT INTO quarterly_financials (
    company_id,
    fiscal_year,
    fiscal_quarter,
    calendar_year,
    calendar_quarter,
    period_end_date,
    revenue,
    capex,
    rnd_expense,
    ai_spend_proxy,
    ai_spend_share,
    yoy_rev_growth,
    fwd_4q_rev_growth
)
SELECT company_id, fiscal_year, fiscal_quarter, calendar_year,
       calendar_quarter, period_end_date::date, revenue, capex, rnd_expense,
       ai_spend_proxy, ai_spend_share, yoy_rev_growth, fwd_4q_rev_growth
FROM (
    VALUES
        ('0000320193', 2023, 1, 2023, 1, '2023-03-31', 90000000000::NUMERIC, 3000000000::NUMERIC, 7000000000::NUMERIC, 10000000000::NUMERIC, 0.111111::NUMERIC, 0.020000::NUMERIC, 0.050000::NUMERIC),
        ('0000320193', 2023, 2, 2023, 2, '2023-06-30', 95000000000::NUMERIC, 3200000000::NUMERIC, 7200000000::NUMERIC, 10400000000::NUMERIC, 0.109474::NUMERIC, 0.030000::NUMERIC, 0.060000::NUMERIC),
        ('0000789019', 2023, 1, 2023, 1, '2023-03-31', 528857000000::NUMERIC, 9000000000::NUMERIC, 22000000000::NUMERIC, 31000000000::NUMERIC, 0.058617::NUMERIC, 0.077000::NUMERIC, 0.120000::NUMERIC),
        ('0000789019', 2023, 2, 2023, 2, '2023-06-30', 560000000000::NUMERIC, 9500000000::NUMERIC, 23000000000::NUMERIC, 32500000000::NUMERIC, 0.058036::NUMERIC, 0.081000::NUMERIC, 0.125000::NUMERIC)
) AS sample(
    cik, fiscal_year, fiscal_quarter, calendar_year, calendar_quarter,
    period_end_date, revenue, capex, rnd_expense, ai_spend_proxy,
    ai_spend_share, yoy_rev_growth, fwd_4q_rev_growth
)
JOIN companies USING (cik)
ON CONFLICT DO NOTHING;
