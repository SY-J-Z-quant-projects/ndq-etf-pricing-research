"""Run a synthetic demonstration or the core analysis on licensed local inputs."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.pipeline import run_analysis


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true',help='Use deterministic synthetic observations')
    mode.add_argument('--data-dir',type=Path,help='Folder with authorized ndq.csv, nq.csv and fx.csv')
    parser.add_argument('--output-dir',type=Path,required=True,help='Empty directory for aggregate results')
    args=parser.parse_args()
    result=run_analysis(data_dir=args.data_dir,output_dir=args.output_dir,demo=args.demo)
    print(json.dumps({'synthetic':result['synthetic'],'panel_summary':result['panel_summary'],
                      'output_dir':str(args.output_dir.resolve())},indent=2))


if __name__=='__main__':
    main()
