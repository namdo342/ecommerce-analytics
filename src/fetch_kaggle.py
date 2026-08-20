"""Fetch the Olist dataset from Kaggle into data/raw/.

Needs Kaggle credentials. Two ways to supply them, pick either:

  1. kagglehub (simplest)
       pip install kagglehub
       python -m src.fetch_kaggle
     On first run it opens a browser to authenticate.

  2. Kaggle API token
       pip install kaggle
       Kaggle -> Settings -> API -> Create New Token, saves kaggle.json
       mkdir -p ~/.kaggle && mv ~/Downloads/kaggle.json ~/.kaggle/
       chmod 600 ~/.kaggle/kaggle.json
       python -m src.fetch_kaggle

Manual download works fine too: grab the zip from the dataset page, unzip the
CSVs into data/raw/, and skip this script entirely.

Never commit kaggle.json. It is an API credential; .gitignore already covers it.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from src import config

DATASET = "olistbr/brazilian-ecommerce"


def _copy_wanted(source_dir: Path) -> int:
    """Copy only the five files the pipeline needs, ignore the rest."""
    config.ensure_dirs()
    copied = 0
    wanted = set(config.REQUIRED_TABLES.values())
    for path in Path(source_dir).rglob("*.csv"):
        if path.name in wanted:
            shutil.copy(path, config.RAW_DIR / path.name)
            print(f"  {path.name}")
            copied += 1
    return copied


def via_kagglehub() -> bool:
    try:
        import kagglehub
    except ImportError:
        return False
    print(f"Downloading {DATASET} via kagglehub...")
    path = kagglehub.dataset_download(DATASET)
    print(f"Cached at {path}\nCopying into {config.RAW_DIR}:")
    return _copy_wanted(Path(path)) > 0


def via_kaggle_api() -> bool:
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except (ImportError, OSError):
        return False
    api = KaggleApi()
    api.authenticate()
    tmp = config.ROOT / "data" / "_kaggle_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {DATASET} via kaggle API...")
    api.dataset_download_files(DATASET, path=str(tmp), unzip=True)
    print(f"Copying into {config.RAW_DIR}:")
    ok = _copy_wanted(tmp) > 0
    shutil.rmtree(tmp, ignore_errors=True)
    return ok


def main() -> int:
    for attempt in (via_kagglehub, via_kaggle_api):
        try:
            if attempt():
                print("\nDone. Next: python -m src.validate_raw")
                return 0
        except Exception as exc:
            print(f"{attempt.__name__} failed: {exc}")

    print(
        "\nCould not download automatically.\n"
        "Install one of the clients (pip install kagglehub) or download by hand:\n"
        f"  https://www.kaggle.com/datasets/{DATASET}\n"
        f"Unzip the CSVs into {config.RAW_DIR}"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
