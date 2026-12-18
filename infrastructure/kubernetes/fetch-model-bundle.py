"""Download the fixed reference version's serving bundle before starting a Pod."""

import os
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from mlflow.tracking import MlflowClient


def main():
    version = os.getenv('FRAUDOPS_DEPLOYED_MODEL_VERSION') or os.environ['FRAUDOPS_REFERENCE_VERSION']
    root = Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS'])
    target = root / version
    manifest = {'meta.json', 'feature_builder.pkl', 'feature_list.json', 'input_schema.json', 'samples.json'}
    if all((target / name).is_file() for name in manifest):
        return
    client = MlflowClient()
    model = client.get_model_version('fraud-model', version)
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        source = Path(client.download_artifacts(model.run_id, 'serving', directory))
        if not all((source / name).is_file() for name in manifest):
            raise RuntimeError(f'Incomplete serving bundle for fraud-model/{version}')
        copytree(source, target, dirs_exist_ok=True)


if __name__ == '__main__':
    main()
