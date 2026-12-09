#!/usr/bin/env python3
"""V35 reproducible data-quality audit for a V34 scanner CSV.

This is deliberately an audit/import tool, not a live global scanner. It never
converts missing values to zero and never labels an unverified field as verified.
"""
from __future__ import annotations
import argparse, json, hashlib
from pathlib import Path
import pandas as pd

MARKET_ALIASES = {
    "United States": "United States",
    "Australia ASX": "Australia ASX",
}
REQUIRED = ["Ticker", "Company", "Listing Market"]

def present(series: pd.Series) -> pd.Series:
    return series.notna() & series.astype(str).str.strip().ne("")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="V34 CSV artifact")
    ap.add_argument("--out", default="v35_test3_output")
    ap.add_argument("--us", type=int, default=80)
    ap.add_argument("--au", type=int, default=20)
    ap.add_argument("--seed", type=int, default=35)
    args = ap.parse_args()
    src = Path(args.input)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(src, low_memory=False)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise SystemExit(f"Input is missing required columns: {missing}")
    df["Listing Market"] = df["Listing Market"].fillna("Unknown")
    samples = []
    for market, n in [("United States", args.us), ("Australia ASX", args.au)]:
        pool = df[df["Listing Market"].astype(str).str.contains(
            "United States" if market == "United States" else "Australia ASX",
            case=False, na=False)]
        take = min(n, len(pool))
        if take:
            samples.append(pool.sample(n=take, random_state=args.seed))
    if not samples:
        raise SystemExit("No rows matched the configured market strata.")
    sample = pd.concat(samples).drop_duplicates(subset=["Ticker"], keep="first")
    sample.to_csv(out / "v35_sample_100.csv", index=False)
    checks = {
        "identity": ["Ticker", "Company"],
        "cash": ["SEC cash USD"],
        "runway": ["Runway months"],
        "clinical_phase": ["Best verified phase"],
        "clinical_query": ["CTG query status"],
        "dilution_status": ["Dilution Audit Status"],
    }
    for key, cols in checks.items():
        sample[key + "_present"] = (
            sample[cols].apply(present).all(axis=1) if all(c in sample for c in cols)
            else False
        )
    summary = []
    for market, group in sample.groupby("Listing Market", dropna=False):
        row = {"market": market, "sample_n": len(group)}
        for key in checks:
            col = key + "_present"
            row[key + "_count"] = int(group[col].sum())
            row[key + "_pct"] = round(100 * group[col].mean(), 1)
        summary.append(row)
    summary_df = pd.DataFrame(summary)
    summary_df.to_csv(out / "v35_market_summary.csv", index=False)
    overall = {"input_file": src.name, "input_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
               "source_rows": len(df), "sample_rows": len(sample),
               "markets": sample["Listing Market"].value_counts().to_dict(),
               "checks": {k: {"count": int(sample[k+"_present"].sum()),
                              "pct": round(100*sample[k+"_present"].mean(),1)}
                          for k in checks}}
    (out / "v35_test_metrics.json").write_text(json.dumps(overall, indent=2), encoding="utf-8")
    print(json.dumps(overall, indent=2))

if __name__ == "__main__":
    main()
