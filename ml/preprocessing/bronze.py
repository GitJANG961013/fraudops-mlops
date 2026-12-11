"""Bronze: Kaggle CSV 를 바꾸지 않고 parquet 로 보관 (+ 적재 메타 2칸)."""
from datetime import datetime, timezone

import pandas as pd

from config import BRONZE_DIR, RAW_DIR

FILES = ["train_transaction", "train_identity"]


def run(chunksize: int = 100_000) -> None:
    BRONZE_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    for name in FILES:
        src = RAW_DIR / f"{name}.csv"
        if not src.exists():
            src = RAW_DIR / f"{name}.csv.gz"
        parts = []
        for ch in pd.read_csv(src, chunksize=chunksize, low_memory=False):
            parts.append(ch.assign(_ingested_at=now, _source_file=src.name))
        df = pd.concat(parts, ignore_index=True)
        df.to_parquet(BRONZE_DIR / f"{name}.parquet", index=False)
        print(f"[bronze] {name}: {df.shape}")


if __name__ == "__main__":
    run()
