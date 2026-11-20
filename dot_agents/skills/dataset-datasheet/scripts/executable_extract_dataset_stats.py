#!/usr/bin/env python3
"""
extract_dataset_stats.py — Auto-extract statistics from a dataset file.

Supports: CSV, TSV, JSONL, Parquet.

Outputs a JSON object with:
  format, file_size_bytes, file_size_human, num_rows, num_columns,
  schema (column name → dtype), statistics (per-column summaries),
  detected_languages (if text columns exist), pii_scan (counts of
  emails, phone numbers, IP addresses found).

Usage:
  python3 extract_dataset_stats.py <path_to_dataset>
"""

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

def human_size(nbytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if nbytes < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} PB"


def load_dataframe(path: str):
    """Load dataset into a pandas DataFrame, detecting format from extension."""
    import pandas as pd

    ext = Path(path).suffix.lower()
    if ext == ".csv":
        return pd.read_csv(path), "CSV"
    elif ext == ".tsv":
        return pd.read_csv(path, sep="\t"), "TSV"
    elif ext in (".jsonl", ".ndjson"):
        return pd.read_json(path, lines=True), "JSONL"
    elif ext in (".parquet", ".pq"):
        return pd.read_parquet(path), "Parquet"
    else:
        # Try CSV as fallback
        try:
            df = pd.read_csv(path)
            if len(df.columns) > 1:
                return df, "CSV (inferred)"
        except Exception:
            pass
        # Try JSONL
        try:
            df = pd.read_json(path, lines=True)
            return df, "JSONL (inferred)"
        except Exception:
            pass
        raise ValueError(
            f"Unsupported file extension '{ext}'. "
            "Supported: .csv, .tsv, .jsonl, .ndjson, .parquet, .pq"
        )


def column_stats(df, col):
    """Compute summary statistics for a single column."""
    import pandas as pd
    import numpy as np

    stats = {"name": col, "dtype": str(df[col].dtype), "null_count": int(df[col].isna().sum())}

    if pd.api.types.is_numeric_dtype(df[col]):
        desc = df[col].describe()
        stats["type"] = "numeric"
        stats["mean"] = round(float(desc.get("mean", 0)), 4)
        stats["std"] = round(float(desc.get("std", 0)), 4)
        stats["min"] = float(desc.get("min", 0))
        stats["25%"] = float(desc.get("25%", 0))
        stats["50%"] = float(desc.get("50%", 0))
        stats["75%"] = float(desc.get("75%", 0))
        stats["max"] = float(desc.get("max", 0))
    elif pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
        non_null = df[col].dropna().astype(str)
        stats["type"] = "text"
        stats["unique_count"] = int(non_null.nunique())

        # Text length statistics
        lengths = non_null.str.len()
        if len(lengths) > 0:
            stats["text_length"] = {
                "min": int(lengths.min()),
                "median": int(lengths.median()),
                "mean": round(float(lengths.mean()), 1),
                "max": int(lengths.max()),
                "p95": int(lengths.quantile(0.95)) if len(lengths) >= 20 else int(lengths.max()),
            }

        # Top categories (for low-cardinality columns)
        if stats["unique_count"] <= 100:
            value_counts = non_null.value_counts().head(20)
            stats["top_values"] = {str(k): int(v) for k, v in value_counts.items()}
            stats["label_balance"] = {
                "most_common_frac": round(float(value_counts.iloc[0] / len(non_null)), 4),
                "least_common_frac": round(float(value_counts.iloc[-1] / len(non_null)), 4),
            }
    elif pd.api.types.is_bool_dtype(df[col]):
        stats["type"] = "boolean"
        vc = df[col].value_counts()
        stats["value_counts"] = {str(k): int(v) for k, v in vc.items()}
    else:
        stats["type"] = "other"

    return stats


def detect_languages(df, max_sample=500):
    """Detect languages in text columns. Returns dict of lang → count."""
    try:
        from langdetect import detect, LangDetectException
    except ImportError:
        return {"_note": "langdetect not installed — skipping language detection"}

    import pandas as pd

    text_cols = [
        c for c in df.columns
        if pd.api.types.is_string_dtype(df[c]) or df[c].dtype == object
    ]
    if not text_cols:
        return {}

    # Use the longest-average-length text column
    avg_lengths = {c: df[c].dropna().astype(str).str.len().mean() for c in text_cols}
    best_col = max(avg_lengths, key=avg_lengths.get)

    sample = df[best_col].dropna().astype(str)
    if len(sample) > max_sample:
        sample = sample.sample(max_sample, random_state=42)

    lang_counts = Counter()
    for text in sample:
        if len(text.strip()) < 20:
            continue
        try:
            lang_counts[detect(text)] += 1
        except LangDetectException:
            lang_counts["unknown"] += 1

    total = sum(lang_counts.values())
    return {
        "detected_column": best_col,
        "sample_size": total,
        "languages": {
            lang: {"count": cnt, "fraction": round(cnt / total, 4)}
            for lang, cnt in lang_counts.most_common(10)
        },
    }


def scan_pii(df, max_sample=2000):
    """Scan text columns for common PII patterns."""
    import pandas as pd

    patterns = {
        "email": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
        "phone": re.compile(
            r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}"
        ),
        "ip_address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
        "ssn_like": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    }

    text_cols = [
        c for c in df.columns
        if pd.api.types.is_string_dtype(df[c]) or df[c].dtype == object
    ]

    results = {ptype: 0 for ptype in patterns}
    results["columns_scanned"] = text_cols

    for col in text_cols:
        sample = df[col].dropna().astype(str)
        if len(sample) > max_sample:
            sample = sample.sample(max_sample, random_state=42)
        blob = "\n".join(sample)
        for ptype, pat in patterns.items():
            results[ptype] += len(pat.findall(blob))

    results["pii_detected"] = any(results[p] > 0 for p in patterns)
    return results


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: extract_dataset_stats.py <path>"}))
        sys.exit(1)

    path = sys.argv[1]
    if not os.path.isfile(path):
        print(json.dumps({"error": f"File not found: {path}"}))
        sys.exit(1)

    try:
        df, fmt = load_dataframe(path)
    except Exception as e:
        print(json.dumps({"error": f"Failed to load dataset: {e}"}))
        sys.exit(1)

    file_size = os.path.getsize(path)

    result = {
        "file": os.path.basename(path),
        "path": os.path.abspath(path),
        "format": fmt,
        "file_size_bytes": file_size,
        "file_size_human": human_size(file_size),
        "num_rows": len(df),
        "num_columns": len(df.columns),
        "schema": {col: str(df[col].dtype) for col in df.columns},
        "statistics": [column_stats(df, col) for col in df.columns],
        "language_detection": detect_languages(df),
        "pii_scan": scan_pii(df),
    }

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
