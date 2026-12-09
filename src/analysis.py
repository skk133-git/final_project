# src/analysis.py
import numpy as np
import pandas as pd
from psycopg2.extras import execute_values
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score


def load_panel_data(conn) -> pd.DataFrame:
    """Load joined company-quarter panel ordered chronologically per company."""
    query = """
        SELECT
            qf.financial_id,
            qf.company_id,
            c.ticker,
            c.company_name,
            c.sector,
            qf.calendar_year,
            qf.calendar_quarter,
            qf.period_end_date,
            qf.revenue,
            qf.capex,
            qf.rnd_expense,
            qf.net_income,
            qf.ai_spend_proxy,
            qf.ai_spend_share,
            qf.yoy_rev_growth,
            qf.fwd_4q_rev_growth
        FROM quarterly_financials qf
        JOIN companies c ON qf.company_id = c.company_id
        ORDER BY qf.company_id, qf.calendar_year, qf.calendar_quarter;
    """
    df = pd.read_sql(query, conn)
    df["period_order"] = df["calendar_year"] * 4 + df["calendar_quarter"]
    df["quarter_label"] = df["calendar_year"].astype(str) + "Q" + df["calendar_quarter"].astype(str)
    return df


def pearson_ci(r: float, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Fisher z-transform confidence interval for Pearson correlation."""
    if n <= 3 or abs(r) >= 0.9999:
        return (np.nan, np.nan)
    z = np.arctanh(r)
    se = 1.0 / np.sqrt(n - 3)
    z_crit = stats.norm.ppf(1.0 - alpha / 2.0)
    lo = np.tanh(z - z_crit * se)
    hi = np.tanh(z + z_crit * se)
    return (float(lo), float(hi))


def run_lag_correlations(df: pd.DataFrame, max_lag: int = 4) -> pd.DataFrame:
    """Test correlation between AI spending share at time t and YoY revenue growth at t + lag."""
    results = []
    work = df.sort_values(["company_id", "period_order"]).copy()

    for lag in range(0, max_lag + 1):
        work["future_growth"] = work.groupby("company_id")["yoy_rev_growth"].shift(-lag)
        sub = work[["ai_spend_share", "future_growth"]].dropna()

        if len(sub) < 10:
            results.append({
                "lag": lag,
                "r": np.nan,
                "ci_low": np.nan,
                "ci_high": np.nan,
                "p_val": np.nan,
                "n": len(sub),
            })
            continue

        r, p_val = stats.pearsonr(sub["ai_spend_share"], sub["future_growth"])
        ci_low, ci_high = pearson_ci(float(r), len(sub))
        results.append({
            "lag": lag,
            "r": float(r),
            "ci_low": ci_low,
            "ci_high": ci_high,
            "p_val": float(p_val),
            "n": int(len(sub)),
        })

    return pd.DataFrame(results)


def run_high_low_ttest(df: pd.DataFrame) -> dict:
    """Compare top vs bottom quartile AI spend share on subsequent 4Q revenue growth."""
    sub = df[["ai_spend_share", "fwd_4q_rev_growth"]].dropna().copy()
    if len(sub) < 20:
        return {"error": "Insufficient non-null rows for t-test."}

    q75 = sub["ai_spend_share"].quantile(0.75)
    q25 = sub["ai_spend_share"].quantile(0.25)

    high_grp = sub[sub["ai_spend_share"] >= q75]["fwd_4q_rev_growth"]
    low_grp = sub[sub["ai_spend_share"] <= q25]["fwd_4q_rev_growth"]

    t_stat, p_val = stats.ttest_ind(high_grp, low_grp, equal_var=False)

    n1, n2 = len(high_grp), len(low_grp)
    s1, s2 = high_grp.std(ddof=1), low_grp.std(ddof=1)
    pooled_sd = np.sqrt(((n1 - 1) * s1**2 + (n2 - 1) * s2**2) / (n1 + n2 - 2))
    cohens_d = (high_grp.mean() - low_grp.mean()) / pooled_sd if pooled_sd > 0 else np.nan

    diff = high_grp.mean() - low_grp.mean()
    se_diff = np.sqrt(s1**2 / n1 + s2**2 / n2)
    df_welch = (s1**2 / n1 + s2**2 / n2)**2 / (
        (s1**2 / n1)**2 / (n1 - 1) + (s2**2 / n2)**2 / (n2 - 1)
    )
    t_crit = stats.t.ppf(0.975, df=df_welch)
    ci_low, ci_high = diff - t_crit * se_diff, diff + t_crit * se_diff

    return {
        "high_mean": float(high_grp.mean()),
        "low_mean": float(low_grp.mean()),
        "mean_diff": float(diff),
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "t_stat": float(t_stat),
        "p_val": float(p_val),
        "cohens_d": float(cohens_d),
        "n_high": int(n1),
        "n_low": int(n2),
    }


def train_and_evaluate_rf(df: pd.DataFrame, test_fraction: float = 0.25):
    """Time-ordered train/test split Random Forest predicting above-median 4Q growth."""
    model_df = df.dropna(subset=["ai_spend_share", "fwd_4q_rev_growth", "revenue"]).copy()
    if len(model_df) < 100:
        raise ValueError("Not enough rows with non-null features and forward target.")

    q_medians = model_df.groupby("period_order")["fwd_4q_rev_growth"].transform("median")
    model_df["above_median_growth"] = (model_df["fwd_4q_rev_growth"] > q_medians).astype(int)
    model_df["log_revenue"] = np.log1p(model_df["revenue"].clip(lower=0))
    mkt_cond = model_df.groupby("period_order")["yoy_rev_growth"].transform("mean")
    model_df["market_avg_growth"] = mkt_cond.fillna(0.0)
    model_df["capex_share"] = (model_df["capex"].clip(lower=0).fillna(0.0)) / model_df["revenue"]
    model_df["rnd_share"] = (model_df["rnd_expense"].clip(lower=0).fillna(0.0)) / model_df["revenue"]

    sector_dummies = pd.get_dummies(model_df["sector"].fillna("Unknown"), prefix="sector")
    feature_cols = [
        "ai_spend_share",
        "capex_share",
        "rnd_share",
        "log_revenue",
        "market_avg_growth",
    ] + list(sector_dummies.columns)

    X = pd.concat([model_df[["ai_spend_share", "capex_share", "rnd_share", "log_revenue", "market_avg_growth"]], sector_dummies], axis=1)
    y = model_df["above_median_growth"]

    unique_periods = sorted(model_df["period_order"].unique())
    split_idx = max(1, int(len(unique_periods) * (1.0 - test_fraction)))
    train_periods = set(unique_periods[:split_idx])
    test_periods = set(unique_periods[split_idx:])

    train_mask = model_df["period_order"].isin(train_periods)
    test_mask = model_df["period_order"].isin(test_periods)

    X_train, y_train = X[train_mask], y[train_mask]
    X_test, y_test = X[test_mask], y[test_mask]

    rf = RandomForestClassifier(
        n_estimators=200,
        max_depth=8,
        min_samples_leaf=10,
        random_state=42,
        n_jobs=-1,
    )
    rf.fit(X_train, y_train)
    preds = rf.predict(X_test)

    majority_class = int(y_train.mode()[0])
    baseline_preds = np.full(shape=len(y_test), fill_value=majority_class)

    metrics = {
        "rf_accuracy": float(accuracy_score(y_test, preds)),
        "rf_precision": float(precision_score(y_test, preds, zero_division=0)),
        "rf_recall": float(recall_score(y_test, preds, zero_division=0)),
        "rf_f1": float(f1_score(y_test, preds, zero_division=0)),
        "baseline_accuracy": float(accuracy_score(y_test, baseline_preds)),
        "baseline_f1": float(f1_score(y_test, baseline_preds, zero_division=0)),
        "n_train": int(len(X_train)),
        "n_test": int(len(X_test)),
    }

    feat_imp = pd.DataFrame({
        "feature": feature_cols,
        "importance": rf.feature_importances_,
    }).sort_values("importance", ascending=False).reset_index(drop=True)

    return metrics, feat_imp


def format_results_table(ttest_res: dict, rf_metrics: dict) -> str:
    """Format group-comparison and test-set metrics for console output."""
    def fmt(value, digits: int = 4) -> str:
        if value is None or (isinstance(value, (int, float)) and not np.isfinite(value)):
            return "[ ]"
        return f"{float(value):.{digits}f}"

    if "error" in ttest_res:
        high_mean = low_mean = mean_diff = ci_low = ci_high = p_val = cohens_d = None
    else:
        high_mean = ttest_res["high_mean"]
        low_mean = ttest_res["low_mean"]
        mean_diff = ttest_res["mean_diff"]
        ci_low = ttest_res["ci_low"]
        ci_high = ttest_res["ci_high"]
        p_val = ttest_res["p_val"]
        cohens_d = ttest_res["cohens_d"]

    diff_ci = (
        f"{fmt(mean_diff)} ({fmt(ci_low)}, {fmt(ci_high)})"
        if mean_diff is not None
        else "[ ]"
    )

    lines = [
        "| Group comparison (forward 4-quarter growth) | Value |",
        "|---|---:|",
        f"| Mean, top spending quartile | {fmt(high_mean)} |",
        f"| Mean, bottom spending quartile | {fmt(low_mean)} |",
        f"| Difference and 95% CI | {diff_ci} |",
        f"| p-value | {fmt(p_val)} |",
        f"| Cohen's d | {fmt(cohens_d)} |",
        "",
        "| Test-set metric | Random forest | Majority baseline |",
        "|---|---:|---:|",
        f"| Accuracy | {fmt(rf_metrics.get('rf_accuracy'))} | {fmt(rf_metrics.get('baseline_accuracy'))} |",
        f"| F1 | {fmt(rf_metrics.get('rf_f1'))} | {fmt(rf_metrics.get('baseline_f1'))} |",
        f"| Precision | {fmt(rf_metrics.get('rf_precision'))} | not computed |",
        f"| Recall | {fmt(rf_metrics.get('rf_recall'))} | not computed |",
    ]
    return "\n".join(lines)


def save_results_to_db(conn, lag_df: pd.DataFrame, ttest_res: dict, rf_metrics: dict, feat_imp: pd.DataFrame):
    """Persist evaluation outputs to analysis_results table."""
    rows = []

    for _, r in lag_df.iterrows():
        rows.append((
            "lag_correlation",
            f"ai_share_vs_yoy_growth_lag_{int(r['lag'])}",
            int(r["lag"]),
            None if pd.isna(r["r"]) else float(r["r"]),
            None if pd.isna(r["ci_low"]) else float(r["ci_low"]),
            None if pd.isna(r["ci_high"]) else float(r["ci_high"]),
            None if pd.isna(r["p_val"]) else float(r["p_val"]),
            int(r["n"]),
            "Pearson correlation across panel",
        ))

    if "error" not in ttest_res:
        rows.append((
            "ttest_group",
            "high_vs_low_ai_spend_fwd4q_growth_diff",
            4,
            ttest_res["mean_diff"],
            ttest_res["ci_low"],
            ttest_res["ci_high"],
            ttest_res["p_val"],
            ttest_res["n_high"] + ttest_res["n_low"],
            f"high_mean={ttest_res['high_mean']:.4f}, low_mean={ttest_res['low_mean']:.4f}, cohens_d={ttest_res['cohens_d']:.4f}",
        ))
        rows.extend([
            (
                "ttest_group",
                "top_quartile_mean_fwd4q_growth",
                4,
                ttest_res["high_mean"],
                None,
                None,
                None,
                ttest_res["n_high"],
                "Top AI spending quartile",
            ),
            (
                "ttest_group",
                "bottom_quartile_mean_fwd4q_growth",
                4,
                ttest_res["low_mean"],
                None,
                None,
                None,
                ttest_res["n_low"],
                "Bottom AI spending quartile",
            ),
            (
                "ttest_group",
                "cohens_d",
                4,
                ttest_res["cohens_d"],
                None,
                None,
                None,
                ttest_res["n_high"] + ttest_res["n_low"],
                "Pooled Cohen's d",
            ),
        ])

    for k, v in rf_metrics.items():
        if isinstance(v, float):
            rows.append((
                "rf_evaluation",
                k,
                4,
                v,
                None,
                None,
                None,
                rf_metrics["n_test"],
                f"train_n={rf_metrics['n_train']}, test_n={rf_metrics['n_test']}",
            ))

    for _, row in feat_imp.head(15).iterrows():
        rows.append((
            "feature_importance",
            str(row["feature"]),
            4,
            float(row["importance"]),
            None,
            None,
            None,
            rf_metrics["n_train"],
            "Gini importance from time-split Random Forest",
        ))

    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO analysis_results (
                analysis_type, metric_name, lag_quarters, metric_value,
                ci_lower, ci_upper, p_value, sample_size, notes
            )
            VALUES %s;
            """,
            rows,
        )
    conn.commit()
