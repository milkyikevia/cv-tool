#!/usr/bin/env python3

import argparse
from pathlib import Path

from loguru import logger

from app import __version__
from app.config_loader import ConfigError
from app.interactive import interactive_main
from app.runner import ProcessingError, RunOptions, normalize_type, run
from config.constants import DEFAULT_CONFIG_PATH, DEFAULT_INPUT_PATH, DEFAULT_OUTPUT_PATH
from utils.log import setup_logging


# ----------------------------
# Argument Parsing
# ----------------------------
def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="画像・動画前処理ツール",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-t", "--type",   type=normalize_type, default="image",                   help="データタイプ: 'image(i)' または 'video(v)' (デフォルト: image)")
    parser.add_argument("-p", "--path",   type=Path,           default=Path(DEFAULT_INPUT_PATH),  help=f"入力パス (デフォルト: {DEFAULT_INPUT_PATH})")
    parser.add_argument("-c", "--config", type=Path,           default=Path(DEFAULT_CONFIG_PATH), help=f"設定ファイルパス (デフォルト: {DEFAULT_CONFIG_PATH})")
    parser.add_argument("-o", "--output", type=Path,           default=Path(DEFAULT_OUTPUT_PATH), help=f"出力ディレクトリ (デフォルト: {DEFAULT_OUTPUT_PATH})")
    parser.add_argument("--interactive",  action="store_true",                                    help="インタラクティブモードを有効化")
    return parser


# ----------------------------
# Entrypoint
# ----------------------------
def cli_main() -> None:
    setup_logging(log_dir="logs", console_level="INFO", file_level="DEBUG",
                  rotation="10 MB", retention="7 days")

    logger.info(f"cv-tool v{__version__}")

    args = create_parser().parse_args()

    if args.interactive:
        interactive_main()
        return

    try:
        run(RunOptions(type=args.type, path=args.path, config=args.config, output=args.output))
    except (FileNotFoundError, NotADirectoryError) as e:
        logger.error(e)
        raise SystemExit(2)
    except (ConfigError, ProcessingError) as e:
        # 想定内のエラーはメッセージのみ表示する（ファイルごとの失敗の詳細は処理中にログ出力済み）
        logger.error(e)
        raise SystemExit(1)
    except Exception:
        logger.exception("Unexpected error")
        raise SystemExit(1)


if __name__ == "__main__":
    cli_main()
