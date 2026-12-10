"""Run aggregate forward-price/quote comparisons on synthetic or local CSV data."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.forecasting.pipeline import run_forecast


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true', help='Use full-session deterministic synthetic observations')
    mode.add_argument('--data-dir', type=Path, help='Folder with authorised ndq.csv, nq.csv and fx.csv')
    parser.add_argument('--output-dir', type=Path, required=True, help='New or empty aggregate-output directory')
    args = parser.parse_args()
    result = run_forecast(data_dir=args.data_dir, output_dir=args.output_dir, demo=args.demo)
    print(json.dumps(result['receipt'], indent=2))


if __name__ == '__main__':
    main()
