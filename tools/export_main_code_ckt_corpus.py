"""Export the existing frozen dictionary collision corpus for main-code CKT."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.shenyun_collision_benchmark import read_word_corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snow', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cut', type=int, default=10000)
    args = parser.parse_args()
    allowed = json.load(sys.stdin)
    paths = [args.snow / f'snow_pinyin.{name}.dict.yaml'
             for name in ('base', 'ext', 'tencent')]
    corpus = read_word_corpus(paths, max_cut=args.cut, allowed_pinyin=set(allowed),
                              preserve_tones=True)
    # Zero-weight rows have no rank or timing mass in this contract.
    for length, rows in corpus.items():
        corpus[length] = [{**row, 'readings': [list(r) for r in row['readings']]}
                          for row in rows if row['weight'] > 0]
    result = {'version': 'main-code-ckt-corpus-v1', 'cut': args.cut,
              'allowedPinyin': sorted(allowed),
              'sourceHashes': {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
              'corpus': corpus}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
