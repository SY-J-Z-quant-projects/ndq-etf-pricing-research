"""Run baseline microstructure, input, quote-error and fee diagnostics."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analysis.pipeline import run_diagnostics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true', help='Use a full synthetic session')
    mode.add_argument('--data-dir', type=Path, help='Authorised ndq.csv, nq.csv and fx.csv directory')
    parser.add_argument('--output-dir', type=Path, required=True, help='New or empty aggregate-output directory')
    args = parser.parse_args()
    result = run_diagnostics(data_dir=args.data_dir, output_dir=args.output_dir, demo=args.demo)
    print(json.dumps(result['receipt'], indent=2))


if __name__ == '__main__':
    main()
