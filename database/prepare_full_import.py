"""Build escaped TSV files for server-side LOAD DATA without changing CSVs."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEST = ROOT / '.import'
DEST.mkdir(exist_ok=True)
validation = json.loads((ROOT / 'full_csv_validation.json').read_text(encoding='utf-8'))
assert len(validation) == 5, 'Complete full validation before preparing import'
server_dir = 'C:/ProgramData/MySQL/MySQL Server 8.4/Uploads/'
sql = ['USE fraudops;', 'SET NAMES utf8mb4;']

def escape(value):
    if value == '':
        return r'\N'
    return value.replace('\\', '\\\\').replace('\0', r'\0').replace('\t', r'\t').replace('\r', r'\r').replace('\n', r'\n')

for name, info in validation.items():
    filename = f'fraudops_20261211_{name}.tsv'
    count = 0
    with (ROOT / f'{name}.csv').open(encoding='utf-8-sig', newline='') as src, (DEST / filename).open('w', encoding='utf-8', newline='') as dst:
        reader = csv.reader(src)
        header = next(reader)
        for row in reader:
            # These five complete source rows were already inserted and verified.
            if name == 'train_transaction' and 2987000 <= int(row[0]) <= 2987004:
                continue
            dst.write('\t'.join(map(escape, row)) + '\n')
            count += 1
    assert count == info['rows'] - (5 if name == 'train_transaction' else 0)
    columns = ', '.join(f'`{c}`' for c in header)
    sql += [f"LOAD DATA INFILE '{server_dir}{filename}' INTO TABLE `raw_{name}` CHARACTER SET utf8mb4 FIELDS TERMINATED BY '\\t' ESCAPED BY '\\\\' LINES TERMINATED BY '\\n' ({columns});", 'SHOW COUNT(*) WARNINGS;']
    print(name, count, 'rows prepared', flush=True)
(ROOT / '005_full_import.sql').write_text('\n\n'.join(sql)+'\n', encoding='utf-8')
