"""Make a reproducible IEEE-CIS snapshot with simulated delayed labels."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pandas as pd

from fraudops_retraining_candidate import sha256


def build_demo(source, output):
    names = ['TransactionAmt', 'C1', 'C2', 'C5', 'C6', 'dist1']
    with ZipFile(source) as archive, archive.open('train_transaction.csv') as transactions:
        frame = pd.read_csv(transactions, usecols=['TransactionID', 'TransactionDT', 'isFraud', *names])
    day = frame.pop('TransactionDT') // 86_400
    demo = frame.assign(day=day, label_available_day=day + 120, label_status='confirmed', is_new=day.gt(30).astype(int))
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='demo-', dir=output.parent) as directory:
        staging = Path(directory)
        for name, left, right in (('train', 1, 45), ('calibration', 46, 53), ('validation', 54, 63)):
            demo[demo.day.between(left, right)].to_csv(staging / f'{name}.csv', index=False)
        (staging / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
        audit = {'source': 'IEEE-CIS train_transaction.csv', 'source_zip_sha256': sha256(source),
                 'simulated_label_delay_days': 120, 'age_unit': 'TransactionDT // 86400',
                 'new_training_transactions_after_day': 30, 'joined_to_mysql': False}
        (staging / 'snapshot_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
        staging.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build_demo(args.zip, args.output)
