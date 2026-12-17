"""Generate SYNTHETIC claims (fake PHI) -> data/claims_synthetic.csv. Usage: python scripts/generate_synthetic.py [N] [SEED]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, synthetic  # noqa: E402

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 42
    out = config.data_dir() / "claims_synthetic.csv"
    print(f"wrote {synthetic.write_csv(out, n, seed)} SYNTHETIC claims (seed={seed}) -> {out}")
