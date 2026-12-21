"""Compare before/after result.json files: every value present before must be unchanged."""
import json
import sys
from pathlib import Path

ALLOWED = {'policy_version'}  # 'backend-draft-2026-12-11' -> 'default-51-71-81' (label only)


def walk(before, after, path, differences, added):
    if isinstance(before, dict):
        for key in after:
            if key not in before:
                added.append(f'{path}.{key}')
        for key, value in before.items():
            if key not in after:
                differences.append(f'{path}.{key} missing')
            elif key in ALLOWED:
                continue
            else:
                walk(value, after[key], f'{path}.{key}', differences, added)
    elif isinstance(before, list):
        if len(before) != len(after):
            differences.append(f'{path} length')
        for index, (x, y) in enumerate(zip(before, after)):
            walk(x, y, f'{path}[{index}]', differences, added)
    elif before != after:
        differences.append(f'{path}: {before!r} -> {after!r}')


report = {}
for name in ('result.json', 'lightgbm/result.json', 'xgboost/result.json'):
    before = json.loads((Path(sys.argv[1]) / name).read_text())
    after = json.loads((Path(sys.argv[2]) / name).read_text())
    differences, added = [], []
    walk(before, after, '$', differences, added)
    versions = sorted({str(v) for v in [before.get('policy_metrics', {}).get('policy_version'),
                                         after.get('policy_metrics', {}).get('policy_version')] if v})
    report[name] = {'changed_values': differences, 'added_keys': sorted(set(added)),
                    'policy_version_labels': versions}
print(json.dumps(report, indent=2, ensure_ascii=False))
