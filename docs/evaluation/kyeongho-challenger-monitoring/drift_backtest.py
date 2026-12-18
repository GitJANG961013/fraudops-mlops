"""Measure fixed-window amount drift and late-label v1 recall from saved evidence."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    columns = ['TransactionID', 'day', 'TransactionAmt', 'isFraud']
    paths = [args.snapshot / name for name in ('train.parquet', 'calibration.parquet',
                                                'validation.parquet', 'reference_scores.csv')]
    rows = pd.concat([pd.read_parquet(path, columns=columns) for path in paths[:3]], ignore_index=True)
    rows.TransactionID = rows.TransactionID.astype('string')
    if rows.TransactionID.isna().any() or rows.TransactionID.duplicated().any():
        raise ValueError('Expected unique evaluation IDs')
    amounts = rows.TransactionAmt.to_numpy(dtype=float)
    if not (np.isfinite(amounts) & (amounts >= 0)).all():
        raise ValueError('Expected finite, nonnegative transaction amounts')
    baseline = rows[rows.day.between(102, 130)]
    if len(baseline) < 1000:
        raise ValueError('Insufficient baseline transactions')
    internal_edges = np.unique(np.quantile(baseline.TransactionAmt, np.arange(1, 10) / 10))
    edges = np.r_[-np.inf, internal_edges, np.inf]

    def proportions(values):
        counts = np.histogram(values, bins=edges)[0]
        return (counts + 0.5) / (counts.sum() + 0.5 * len(counts))

    base = proportions(baseline.TransactionAmt)
    scores = pd.read_csv(paths[3], dtype={'TransactionID': 'string'})
    evaluation = rows[rows.day.between(162, 182)]
    if set(scores.TransactionID) != set(evaluation.TransactionID):
        raise ValueError('Saved v1 scores must match all evaluation IDs')
    scored = evaluation.merge(scores, on='TransactionID', validate='one_to_one')
    risk = scored.risk_score.to_numpy()
    if not (np.isfinite(risk) & (risk >= 0) & (risk <= 1)).all():
        raise ValueError('Expected valid v1 scores')
    scored['points'] = np.floor(risk * 100)
    windows = []
    for start, end in [(131, 137), (138, 144), (145, 151), (152, 158), (159, 161),
                       (162, 168), (169, 175), (176, 182)]:
        current = rows[rows.day.between(start, end)]
        sufficient = len(current) >= 1000 and end - start == 6
        prop = proportions(current.TransactionAmt)
        period = {'days': [start, end], 'transactions': len(current),
                  'amount_psi': float(np.sum((prop - base) * np.log(prop / base))) if sufficient else None,
                  'status': 'measured' if sufficient else 'partial_window_or_insufficient_rows'}
        recent = scored[scored.day.between(start, end)]
        if not recent.empty:
            fraud = recent[recent.isFraud.eq(1)]
            period['v1_fixed_backtest'] = {
                'scored': len(recent), 'fraud_labels': len(fraud),
                'flag_rate_at_71': float(recent.points.ge(71).mean()),
                'flag_rate_at_81': float(recent.points.ge(81).mean()),
                'recall_at_71': float(fraud.points.ge(71).mean()) if len(fraud) else None,
                'recall_at_81': float(fraud.points.ge(81).mean()) if len(fraud) else None,
            }
        windows.append(period)
    hashes = {}
    for path in paths:
        with path.open('rb') as stream:
            hashes[path.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    report = {'scope': 'historical fixed backtest only', 'baseline_days': [102, 130],
              'baseline_rows': len(baseline), 'transaction_amount_bin_edges_internal': internal_edges.tolist(),
              'psi_alert_threshold': None, 'minimum_rows': 1000,
              'v1_score_drift_status': 'baseline_v1_scores_missing',
              'recall_label_scope': 'historical IEEE-CIS labels, not live DB',
              'windows': windows, 'input_sha256': hashes}
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
