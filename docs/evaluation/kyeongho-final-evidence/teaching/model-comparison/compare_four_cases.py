"""Repeat the offline comparison and measure scikit-learn preprocessing + MLP."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from compare_models import (CATEGORICAL, CUTS, FEATURES, FPR_CAP, SEEDS,
                            assess, prepare_frames, train_mlp)
import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler


def prepare_with_sklearn(train, validation, test):
    categories = [sorted(train[name].fillna('__MISSING__').unique().tolist()) for name in CATEGORICAL]
    amount = Pipeline([
        ('log', FunctionTransformer(np.log1p)),
        ('scale', StandardScaler()),
        ('impute', SimpleImputer(strategy='constant', fill_value=0)),
    ])
    categorical = Pipeline([
        ('impute', SimpleImputer(strategy='constant', fill_value='__MISSING__')),
        ('encode', OneHotEncoder(categories=categories, handle_unknown='ignore',
                                 sparse_output=False, dtype=np.float32)),
    ])
    prep = ColumnTransformer([('amount', amount, ['TransactionAmt']),
                              ('categorical', categorical, CATEGORICAL)])

    def prepare_input(frame):
        return frame[FEATURES].astype({name: object for name in CATEGORICAL}).replace({pd.NA: np.nan})

    prep.fit(prepare_input(train))
    return [np.ascontiguousarray(prep.transform(prepare_input(frame)), dtype=np.float32)
            for frame in (train, validation, test)]


def paired_day_intervals(test_time, y, left_scores, left_cut, right_scores, right_cut):
    """Paired descriptive confidence interval, resampling held-out transaction days."""
    _, day = np.unique(test_time // 86_400, return_inverse=True)
    days = int(day.max()) + 1
    pos, neg = y == 1, y == 0
    left_pred = left_scores >= left_cut
    right_pred = right_scores >= right_cut
    difference = right_pred.astype(int) - left_pred.astype(int)
    positives = np.bincount(day, weights=pos, minlength=days)
    negatives = np.bincount(day, weights=neg, minlength=days)
    diff_tp = np.bincount(day, weights=difference*pos, minlength=days)
    diff_fp = np.bincount(day, weights=difference*neg, minlength=days)
    sample = np.random.default_rng(20261211).integers(0, days, size=(4000, days))
    recall_gap = diff_tp[sample].sum(axis=1) / positives[sample].sum(axis=1)
    fpr_gap = diff_fp[sample].sum(axis=1) / negatives[sample].sum(axis=1)
    return {'days': days, 'resamples': len(sample),
            'recall_gap_pp_ci95': (100*np.quantile(recall_gap, [.025, .975])).tolist(),
            'fpr_gap_pp_ci95': (100*np.quantile(fpr_gap, [.025, .975])).tolist()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    with args.archive.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    csv_types = {name: 'string' for name in CATEGORICAL}
    with ZipFile(args.archive) as archive, archive.open('train_transaction.csv') as csv_file:
        df = pd.read_csv(csv_file, usecols=['TransactionDT', 'isFraud', *FEATURES], dtype=csv_types)
    assert df.TransactionDT.is_monotonic_increasing and df.isFraud.isin([0, 1]).all()
    t = df.TransactionDT
    train, val, test = df[t < CUTS[0]], df[(t >= CUTS[0]) & (t < CUTS[1])], df[t >= CUTS[1]]
    assert sum(map(len, [train, val, test])) == len(df)
    y_train, y_val, y_test = [frame.isFraud.to_numpy() for frame in [train, val, test]]
    original = prepare_frames(train, val, test)
    sk_prepared = prepare_with_sklearn(train, val, test)
    parity = [bool(np.array_equal(left, right)) for left, right in zip(original, sk_prepared)]
    differences = [float(np.max(np.abs(left-right))) if not exact else 0.0
                   for exact, left, right in zip(parity, original, sk_prepared)]
    logistic = LogisticRegression(max_iter=300, solver='lbfgs').fit(original[0], y_train)
    assert logistic.n_iter_.max() < logistic.max_iter
    log_val = logistic.predict_proba(original[1])[:, 1]
    log_test = logistic.predict_proba(original[2])[:, 1]
    single = assess(log_val, log_test, y_val, y_test)
    data = {'sha256': digest, 'features': FEATURES, 'encoded_features': original[0].shape[1],
            'time_cuts': list(CUTS), 'validation_fpr_cap': FPR_CAP,
            'seeds': list(SEEDS), 'blend_weights': [0.5, 0.5],
            'splits': {n: {'rows': len(y), 'fraud': int(y.sum())}
                       for n, y in [('train', y_train), ('validation', y_val), ('test', y_test)]},
            'versions': {'numpy': np.__version__, 'pandas': pd.__version__,
                         'scikit_learn': sklearn.__version__, 'torch': torch.__version__},
            'preprocessing_bitwise_equal_train_val_test': parity,
            'preprocessing_max_abs_difference_train_val_test': differences,
            'case_1_logistic': single, 'case_2_mlp': {}, 'case_3_sklearn_preprocessor_mlp': {},
            'case_4_ensemble': {}, 'case_2_3_test_score_max_abs_difference': {}}
    print('Prepared both preprocessors; parity:', parity, differences, flush=True)
    for seed in SEEDS:
        key = str(seed)
        val_ml, test_ml = train_mlp(original[0], y_train, original[1], original[2], seed)
        val_sk, test_sk = train_mlp(sk_prepared[0], y_train, sk_prepared[1], sk_prepared[2], seed)
        data['case_2_mlp'][key] = assess(val_ml, test_ml, y_val, y_test)
        data['case_3_sklearn_preprocessor_mlp'][key] = assess(val_sk, test_sk, y_val, y_test)
        data['case_4_ensemble'][key] = assess((log_val+val_ml)/2, (log_test+test_ml)/2, y_val, y_test)
        data['case_2_3_test_score_max_abs_difference'][key] = float(np.max(np.abs(test_ml-test_sk)))
        if seed == SEEDS[0]:
            data['paired_case_2_minus_case_1'] = paired_day_intervals(
                test.TransactionDT.to_numpy(), y_test, log_test, single['test_fixed_threshold']['threshold'],
                test_ml, data['case_2_mlp'][key]['test_fixed_threshold']['threshold'])
        print(f'All four cases evaluated for seed {seed}', flush=True)
    args.output.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
