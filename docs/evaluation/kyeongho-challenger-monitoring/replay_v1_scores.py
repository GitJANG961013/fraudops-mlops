"""Replay the verified v1 bundle locally to obtain scores for days 102–182."""
import argparse
import hashlib
import json
import pickle
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd
from skops import io

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'ml'))
from preprocessing.silver import build
from serving.predictor import FraudPredictor

V1_BUNDLE_SHA256 = '1c5ed802184d573ff8860a1bb5396199f0b58b382dc0818b2d78228161f7b9d7'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--raw-dir', required=True, type=Path)
    parser.add_argument('--reference-scores', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.bundle.open('rb') as stream:
        bundle_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    if bundle_hash != V1_BUNDLE_SHA256:
        raise ValueError('The ZIP does not match the verified v1 handoff')
    with ZipFile(args.bundle) as bundle:
        (name,) = [name for name in bundle.namelist() if name.endswith('/model.skops')]
        payload = bundle.read(name)
        trusted_types = io.get_untrusted_types(data=payload)
        allowed = {'collections.OrderedDict', 'lightgbm.basic.Booster', 'lightgbm.sklearn.LGBMClassifier'}
        if not set(trusted_types) <= allowed:
            raise ValueError(f'Unexpected types in verified LightGBM bundle: {trusted_types}')
        model = io.loads(payload, trusted=trusted_types)
        directory = 'artifacts/models/1/'
        builder = pickle.loads(bundle.read(directory + 'feature_builder.pkl'))
        schema = json.loads(bundle.read(directory + 'input_schema.json'))
        meta = json.loads(bundle.read(directory + 'meta.json'))
        samples = json.loads(bundle.read(directory + 'samples.json'))
    model.set_params(n_jobs=2)
    predictor = FraudPredictor(model, builder, schema, meta, samples)
    sample_check = predictor.self_check()
    identity = pd.read_csv(args.raw_dir / 'train_identity.csv', low_memory=False)
    batches = []
    for batch in pd.read_csv(args.raw_dir / 'train_transaction.csv', chunksize=20000, low_memory=False):
        selected = batch.loc[(batch.TransactionDT // 86400).between(102, 182)]
        if selected.empty:
            continue
        silver = build(selected, identity.loc[identity.TransactionID.isin(selected.TransactionID)])
        features = builder.transform(silver)
        scores = model.predict_proba(features)[:, 1]
        batches.append(pd.DataFrame({'TransactionID': silver.TransactionID.astype('string'),
                                     'day': silver.day, 'risk_score': scores}))
    scored = pd.concat(batches, ignore_index=True)
    reference = pd.read_csv(args.reference_scores, dtype={'TransactionID': 'string'})
    final = scored[scored.day.between(162, 182)].merge(
        reference, on='TransactionID', how='outer', suffixes=('_replay', '_reference'),
        validate='one_to_one', indicator=True)
    if len(final) != 58731 or not final['_merge'].eq('both').all():
        raise ValueError('Replay and reference must cover the same 58,731 transactions')
    difference = np.abs(final.risk_score_replay - final.risk_score_reference).to_numpy()
    if not np.isfinite(difference).all() or difference.max() > 1e-6:
        raise ValueError(f'Replay scores differ from the v1 export, max delta {difference.max():.8g}')
    scored.to_csv(args.output, index=False)
    print(json.dumps({'sample_check': sample_check, 'final_rows': len(final),
                      'max_final_score_delta': float(difference.max()), 'total_rows': len(scored)}))


if __name__ == '__main__':
    main()
