"""Offline IEEE-CIS comparison. Takes the unmodified Kaggle ZIP as input."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from zipfile import ZipFile

os.environ.setdefault('OMP_NUM_THREADS', '2')
os.environ.setdefault('MKL_NUM_THREADS', '2')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')

import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from torch import nn


CATEGORICAL = ['ProductCD', 'card4', 'card6', 'P_emaildomain', 'R_emaildomain']
FEATURES = ['TransactionAmt', *CATEGORICAL]
CUTS = (10_438_003, 13_151_880)
SEEDS = (42, 11, 101)
FPR_CAP = 0.01
EPOCHS = 10
BATCH_SIZE = 4096


def prepare_frames(train, validation, test):
    """Fit feature encoding on train and apply the same matrix to both models."""
    training_amount = np.log1p(train['TransactionAmt'])
    center = training_amount.mean()
    scale = training_amount.std(ddof=0)
    levels = {
        column: sorted(train[column].fillna('__MISSING__').unique().tolist())
        for column in CATEGORICAL
    }
    matrices = []
    for frame in (train, validation, test):
        amount = (np.log1p(frame['TransactionAmt']).fillna(center)-center) / scale
        parts = [amount.to_numpy(dtype=np.float32)[:, None]]
        for column, categories in levels.items():
            values = pd.Categorical(frame[column].fillna('__MISSING__'), categories=categories)
            encoded = np.zeros((len(frame), len(categories)), dtype=np.float32)
            codes = values.codes
            known = codes >= 0
            encoded[np.flatnonzero(known), codes[known]] = 1
            parts.append(encoded)
        matrices.append(np.concatenate(parts, axis=1))
    return matrices


def train_mlp(train_x, train_y, validation_x, test_x, seed):
    torch.manual_seed(seed)
    shuffle = torch.Generator().manual_seed(seed)
    network = nn.Sequential(nn.Linear(train_x.shape[1], 32), nn.ReLU(),
                            nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1))
    optimizer = torch.optim.Adam(network.parameters(), lr=0.002)
    criterion = nn.BCEWithLogitsLoss()
    tensors = torch.from_numpy(train_x), torch.from_numpy(train_y.astype(np.float32))
    network.train()
    for _ in range(EPOCHS):
        for batch in torch.randperm(len(train_y), generator=shuffle).split(BATCH_SIZE):
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(network(tensors[0][batch]).squeeze(1), tensors[1][batch])
            loss.backward()
            optimizer.step()
    network.eval()
    with torch.inference_mode():
        return tuple(torch.sigmoid(network(torch.from_numpy(x))).squeeze(1).numpy().astype(np.float64)
                     for x in (validation_x, test_x))


def threshold_at_fpr_cap(scores, labels):
    negatives = np.sort(scores[labels == 0])[::-1]
    allowed = math.floor(FPR_CAP * len(negatives))
    return float(np.nextafter(negatives[allowed], np.inf))


def metrics(scores, labels, threshold):
    decision = scores >= threshold
    positive = labels == 1
    tp = int((decision & positive).sum())
    fp = int((decision & ~positive).sum())
    n_positive = int(positive.sum())
    fn, tn = n_positive - tp, len(labels) - n_positive - fp
    return dict(ap=float(average_precision_score(labels, scores)),
                roc_auc=float(roc_auc_score(labels, scores)), threshold=threshold,
                recall=tp / (tp + fn), precision=tp / max(1, tp + fp),
                f1=2 * tp / (2 * tp + fp + fn), fpr=fp / (fp + tn),
                tp=tp, fp=fp, fn=fn, tn=tn)


def assess(validation_scores, test_scores, validation_y, test_y):
    threshold = threshold_at_fpr_cap(validation_scores, validation_y)
    validation = metrics(validation_scores, validation_y, threshold)
    assert validation['fpr'] <= FPR_CAP
    test = metrics(test_scores, test_y, threshold)
    assert sum(test[k] for k in ['tp', 'fp', 'fn', 'tn']) == len(test_y)
    # Curve diagnostic uses the held-out labels, so its threshold is not deployed.
    comparison_threshold = threshold_at_fpr_cap(test_scores, test_y)
    comparison = metrics(test_scores, test_y, comparison_threshold)
    assert comparison['fpr'] <= FPR_CAP
    return {'validation': validation, 'test_fixed_threshold': test,
            'test_matched_fpr_curve_diagnostic': comparison}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    with args.archive.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    with ZipFile(args.archive) as archive, archive.open('train_transaction.csv') as stream:
        df = pd.read_csv(stream, usecols=['TransactionDT', 'isFraud', *FEATURES],
                         dtype={column: 'string' for column in CATEGORICAL})
    time = df['TransactionDT']
    assert time.is_monotonic_increasing and not time.isna().any()
    assert set(df['isFraud'].unique()) == {0, 1}
    assert (df['TransactionAmt'].dropna() >= 0).all()
    train = df.loc[time < CUTS[0]]
    validation = df.loc[(time >= CUTS[0]) & (time < CUTS[1])]
    test = df.loc[time >= CUTS[1]]
    assert len(train) + len(validation) + len(test) == len(df)
    train_x, val_x, test_x = prepare_frames(train, validation, test)
    train_y, val_y, test_y = (frame['isFraud'].to_numpy() for frame in (train, validation, test))
    logistic = LogisticRegression(max_iter=300, solver='lbfgs')
    logistic.fit(train_x, train_y)
    assert logistic.n_iter_.max() < logistic.max_iter
    log_val, log_test = logistic.predict_proba(val_x)[:, 1], logistic.predict_proba(test_x)[:, 1]
    report = dict(zip_sha256=digest, time_cuts=list(CUTS), features=FEATURES,
                  encoded_features=int(train_x.shape[1]), fpr_cap_validation=FPR_CAP,
                  versions=dict(sklearn=sklearn.__version__, torch=torch.__version__,
                                pandas=pd.__version__, numpy=np.__version__),
                  slices={name: {'n': len(labels), 'fraud': int(labels.sum())}
                          for name, labels in [('train', train_y), ('validation', val_y), ('test', test_y)]},
                  mlp_config=dict(hidden=[32, 16], epochs=EPOCHS, batch=BATCH_SIZE,
                                  optimizer='Adam', lr=0.002, seeds=list(SEEDS)),
                  blend_weights=[0.5, 0.5],
                  logistic=assess(log_val, log_test, val_y, test_y),
                  torch_mlp={}, ensemble={})
    print('scikit-learn fitted', flush=True)
    for seed in SEEDS:
        torch_val, torch_test = train_mlp(train_x, train_y, val_x, test_x, seed)
        report['torch_mlp'][str(seed)] = assess(torch_val, torch_test, val_y, test_y)
        report['ensemble'][str(seed)] = assess((log_val+torch_val)/2, (log_test+torch_test)/2, val_y, test_y)
        print(f'PyTorch and ensemble evaluated for seed {seed}', flush=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
