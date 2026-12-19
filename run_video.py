#!/usr/bin/env python3
import argparse, json, logging, sys
from pathlib import Path
from backend.video.pipeline import VideoPipeline
ROOT = Path(__file__).resolve().parent


def build_parser():
    parser = argparse.ArgumentParser(description='AI Novel Studio 视频生产流水线')
    parser.add_argument('--episode', required=True, help='分集剧本 JSON 路径，如 episodes/book_3_EP001.json')
    parser.add_argument('--config', help='配置文件路径，默认 config/settings.json')
    parser.add_argument('--regenerate', action='store_true',
                        help='忽略 manifest 缓存并重新生成全部阶段')
    return parser


def main():
    a = build_parser().parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    settings = None
    if a.config:
        settings = json.loads(Path(a.config).read_text(encoding='utf-8'))

    def prog(pct, msg):
        print(f'[{pct:>3}%] {msg}', file=sys.stderr, flush=True)

    result = VideoPipeline(ROOT, settings).run(a.episode, progress=prog, regenerate=a.regenerate)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
