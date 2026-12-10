# run_all.py
from pathlib import Path
import sqlite3
import requests

from src.config import get_database_path
from src.analysis import (
    format_results_table,
    load_panel_data,
    run_high_low_ttest,
    run_lag_correlations,
    save_results_to_db,
    train_and_evaluate_rf,
)
from src.fetch_universe import build_companies_csv
from src.pipeline import (
    load_companies_csv,
    seed_fallback_financials,
    upsert_companies_and_financials,
)
from src.plots import (
    plot_by_industry,
    plot_feature_importance,
    plot_high_vs_low_growth_over_time,
    plot_lag_correlations,
    plot_spend_vs_future_growth_scatter,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FIGURES_DIR = BASE_DIR / "figures"
SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"
COMPANIES_CSV = DATA_DIR / "companies.csv"
FALLBACK_CSV = DATA_DIR / "fallback_companies.csv"

DB_PATH = get_database_path()


def apply_schema(conn, schema_file: Path = SCHEMA_PATH) -> None:
    if schema_file.exists():
        sql_text = schema_file.read_text(encoding="utf-8")
        conn.executescript(sql_text)
        conn.commit()


def ensure_companies_csv() -> None:
    try:
        build_companies_csv(output_path=str(COMPANIES_CSV), max_companies=800)
    except (requests.RequestException, RuntimeError) as exc:
        if FALLBACK_CSV.is_file():
            COMPANIES_CSV.write_text(
                FALLBACK_CSV.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            print(
                f"[WARN] Could not download the company universe; using "
                f"{FALLBACK_CSV} and writing it to {COMPANIES_CSV}: {exc}"
            )
        elif COMPANIES_CSV.is_file():
            print(
                f"[WARN] Could not download the company universe; using existing "
                f"{COMPANIES_CSV}: {exc}"
            )
        else:
            raise RuntimeError(
                "Could not download the company universe and no local company CSV "
                "is available. If SEC returned HTTP 403, wait for its rate limit "
                "to clear and try again, or provide data/fallback_companies.csv."
            ) from exc


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    ensure_companies_csv()

    companies_df = load_companies_csv(COMPANIES_CSV)
    with sqlite3.connect(DB_PATH) as conn:
        apply_schema(conn)
        total_rows = upsert_companies_and_financials(conn, companies_df)
        print(f"Loaded/updated {total_rows} quarterly rows.")

        panel = load_panel_data(conn)
        if panel.empty:
            fallback_rows = seed_fallback_financials(conn, companies_df)
            if fallback_rows:
                print(
                    f"[WARN] SEC data unavailable; using "
                    f"{FALLBACK_CSV.name} and loaded {fallback_rows} clearly "
                    "marked deterministic demo financial rows so charts can "
                    "still be displayed."
                )
                panel = load_panel_data(conn)
        if panel.empty:
            raise RuntimeError("No quarterly financial data could be loaded.")
        lag_df = run_lag_correlations(panel, max_lag=4)
        ttest_res = run_high_low_ttest(panel)
        rf_metrics, feat_imp = train_and_evaluate_rf(panel)
        save_results_to_db(conn, lag_df, ttest_res, rf_metrics, feat_imp)
        print("\n" + format_results_table(ttest_res, rf_metrics))

    plot_high_vs_low_growth_over_time(panel, out_path=str(FIGURES_DIR / "fig1_high_vs_low_growth.png"))
    plot_spend_vs_future_growth_scatter(panel, out_path=str(FIGURES_DIR / "fig2_scatter_spend_vs_growth.png"))
    plot_lag_correlations(lag_df, out_path=str(FIGURES_DIR / "fig3_lag_correlation.png"))
    plot_by_industry(panel, out_path=str(FIGURES_DIR / "fig4_by_industry.png"))
    plot_feature_importance(feat_imp, out_path=str(FIGURES_DIR / "fig5_feature_importance.png"))
    print(f"Finished analysis and saved charts to {FIGURES_DIR}.")


if __name__ == "__main__":
    main()
