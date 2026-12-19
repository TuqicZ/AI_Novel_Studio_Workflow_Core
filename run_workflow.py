#!/usr/bin/env python3
import argparse,json,logging,sys
from pathlib import Path
from backend.workflow.importer import WorkflowImporter
ROOT=Path(__file__).resolve().parent


def build_parser():
    parser = argparse.ArgumentParser(description='AI Novel Studio Workflow Core')
    parser.add_argument('--input', required=True)
    parser.add_argument('--book-name')
    parser.add_argument('--author', default='')
    parser.add_argument('--episodes', type=int, default=1)
    return parser


def main():
 a=build_parser().parse_args(); (ROOT/'logs').mkdir(exist_ok=True); logging.basicConfig(level=logging.INFO)
 def prog(pct,msg): print(f'[{pct:>3}%] {msg}',file=sys.stderr,flush=True)
 print(json.dumps(WorkflowImporter(ROOT).run(a.input,a.book_name,a.author,max(1,a.episodes),progress=prog),ensure_ascii=False,indent=2))
if __name__=='__main__': main()
