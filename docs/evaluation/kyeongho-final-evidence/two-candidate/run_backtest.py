import json
import subprocess
from pathlib import Path
subprocess.run(["airflow","db","migrate"],check=True)
subprocess.run(["airflow","dags","test","fraudops_retraining","2026-12-16","--conf",json.dumps({"as_of_day":302,"candidate_model":"both"})],check=True)
