"""Export synthetic evidence; never reports a real backend DB read."""
import json
from pathlib import Path
import sys

sys.path.insert(0,'/repo/tests')
from test_fraudops_retraining_service import ServiceRequestTests

case=ServiceRequestTests()
case.setUp()
try:
    result=case.run_service()
    result['fixture_note']='Synthetic transaction 4 with a pending label; not the team MySQL record'
    result['status_path']='local synthetic fixture output (temporary)'
    Path('/out/transaction-4-fixture.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
finally:
    case.doCleanups()
