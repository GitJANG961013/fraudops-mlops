"""Export a small, deterministic preview; labels remain outside model features."""
import csv
import json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
rows = []
with (root / 'ieee-fraud-detection/train_transaction.csv').open(newline='', encoding='utf-8') as source:
    for row in csv.DictReader(source):
        features = {}
        for key, value in row.items():
            if key in {'TransactionID', 'TransactionAmt', 'isFraud', 'label_status'}:
                continue
            if value == '':
                features[key] = None
            else:
                try:
                    features[key] = float(value) if '.' in value else int(value)
                except ValueError:
                    features[key] = value
        rows.append({'source_id': int(row['TransactionID']), 'amount': float(row['TransactionAmt']),
                     'label': int(row['isFraud']), 'features': features})
        if len(rows) == 30:
            break
output = root / 'frontend/public/card-samples.json'
output.write_text(json.dumps({'source': 'IEEE-CIS / train_transaction.csv', 'selection': '파일 순서상 첫 30건 · 대표 성능 평가용 아님', 'items': rows}, ensure_ascii=False, allow_nan=False), encoding='utf-8')
print(f'Exported {len(rows)} rows to {output}')
