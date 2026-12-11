"""Read-only full CSV validation before MySQL import."""
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from prepare_schema import dtype

ROOT = Path(__file__).resolve().parent
report = {}
for name in ['train_transaction', 'test_transaction', 'train_identity', 'test_identity', 'sample_submission']:
    path = ROOT / (name + '.csv')
    seen = set()
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        types = [dtype(c, name == 'sample_submission') for c in header]
        caches = [set() for c in header]
        nulls = [0] * len(header)
        count = 0
        amount_sum = Decimal(0)
        for row in reader:
            count += 1
            assert len(row) == len(header), (name, count, 'column count')
            tid = int(row[0])
            assert 0 <= tid < 2**64 and tid not in seen, (name, count, 'invalid/duplicate ID')
            seen.add(tid)
            if 'TransactionAmt' in header:
                amount_sum += Decimal(row[header.index('TransactionAmt')])
            for i, (value, typ) in enumerate(zip(row, types)):
                if not value:
                    nulls[i] += 1
                    continue
                if value in caches[i]:
                    continue
                if typ.startswith('DECIMAL'):
                    p, s = map(int, typ.split('(')[1].split(')')[0].split(','))
                    d = Decimal(value)
                    assert d.is_finite() and abs(d) < Decimal(10) ** (p-s), (name, count, header[i], value)
                    assert d == d.quantize(Decimal(1).scaleb(-s)), (name, count, header[i], value)
                elif typ.startswith('BIGINT'):
                    assert str(int(value)) == value, (name, count, header[i], value)
                elif typ.startswith('TINYINT'):
                    assert value in ('0', '1'), (name, count, header[i], value)
                else:
                    assert len(value.encode('utf-8')) <= 65535, (name, count, header[i], 'TEXT overflow')
                if len(caches[i]) < 20000:
                    caches[i].add(value)
            if count % 100000 == 0:
                print(name, count, 'rows validated', flush=True)
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    report[name] = dict(rows=count, columns=len(header), min_id=min(seen), max_id=max(seen),
                        amount_sum=str(amount_sum), null_counts=dict(zip(header, nulls)), sha256=digest)
    print(name, count, 'PASS', flush=True)
    (ROOT / 'full_csv_validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
