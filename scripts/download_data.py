"""Download real Kaggle claims datasets into data/kaggle/<name>/ (never overwrites data/claims.db).

Needs Kaggle credentials (kagglehub reads them natively): KAGGLE_API_TOKEN env var, or
~/.kaggle/access_token, or KAGGLE_USERNAME+KAGGLE_KEY, or ~/.kaggle/kaggle.json; and `pip install kagglehub`. Without them it exits with a clear DatasetUnavailable message.

Usage: python scripts/download_data.py [--list] [--dataset KEY]
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.errors import DatasetUnavailable  # noqa: E402

DATASETS = {
    "fraud": ("rohitrox/healthcare-provider-fraud-detection-analysis",
              "Medicare-style beneficiary/inpatient/outpatient claim files (BeneID, ClaimID, ClmDiagnosisCode_*)"),
    "claims": ("leandrenash/enhanced-health-insurance-claims-dataset",
               "Health insurance claims with demographics, codes and amounts"),
    "costs": ("mirichoi0218/insurance", "Medical Cost Personal Datasets (age/BMI/charges; no claim IDs)"),
}


def has_credentials() -> bool:
    """Presence check only: file contents / env values are never read into output or logs."""
    if os.environ.get("KAGGLE_API_TOKEN"):
        return True
    if os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"):
        return True
    home = Path.home() / ".kaggle"
    for name in ("access_token", "access_token.txt"):
        try:
            if (home / name).stat().st_size > 0:
                return True
        except OSError:
            pass
    try:
        j = json.loads((home / "kaggle.json").read_text())
        return bool(j.get("username") and j.get("key"))
    except (OSError, ValueError):
        return False


def download(key: str) -> Path:
    slug = DATASETS[key][0]
    if not has_credentials():
        raise DatasetUnavailable("No Kaggle credentials: set KAGGLE_API_TOKEN (or KAGGLE_USERNAME/KAGGLE_KEY), "
                                 "or save ~/.kaggle/access_token or ~/.kaggle/kaggle.json")
    # Keep downloads inside the gitignored data/ folder instead of ~/.cache.
    os.environ.setdefault("KAGGLEHUB_CACHE", str(config.data_dir() / "kaggle"))
    try:
        import kagglehub
    except ImportError as e:
        raise DatasetUnavailable("kagglehub not installed: pip install kagglehub") from e
    try:
        return Path(kagglehub.dataset_download(slug))
    except Exception as e:  # noqa: BLE001 - network/auth/slug errors; message never includes the token
        raise DatasetUnavailable(f"download of {slug} failed: {type(e).__name__}: {e}") from e


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dataset", choices=sorted(DATASETS) + ["all"], default="claims")
    a = ap.parse_args()
    if a.list:
        for k, (s, d) in DATASETS.items():
            print(f"{k:7s} {s}\n        {d}")
        sys.exit(0)
    failed = 0
    for key in (sorted(DATASETS) if a.dataset == "all" else [a.dataset]):
        try:
            path = download(key)
            print(f"{key}: downloaded to {path}")
        except DatasetUnavailable as e:
            failed += 1
            print(f"{key}: DatasetUnavailable: {e}", file=sys.stderr)
    if failed:
        print("Fallback: python scripts/generate_synthetic.py", file=sys.stderr)
    sys.exit(2 if failed else 0)
