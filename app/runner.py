#!/usr/bin/env python3

import argparse
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from app.config_loader import load_config
from app.processor import ProcessResult, process_files
from config.constants import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_INPUT_PATH,
    DEFAULT_OUTPUT_PATH,
    TYPE_ALIASES,
)


class ProcessingError(Exception):
    """処理対象が無い、または一部のファイルの処理に失敗した"""


@dataclass
class RunOptions:
    """1回の実行に必要な指定（CLI 引数・インタラクティブモードの set で共通）"""
    type:   str  = "image"
    path:   Path = Path(DEFAULT_INPUT_PATH)
    config: Path = Path(DEFAULT_CONFIG_PATH)
    output: Path = Path(DEFAULT_OUTPUT_PATH)


def normalize_type(value: str) -> str:
    """データタイプを正規化（alias対応）。argparse の type= にもそのまま渡せる"""
    key = value.lower()
    if key not in TYPE_ALIASES:
        raise argparse.ArgumentTypeError(
            f"Invalid type: {value}. Use 'image(i)' or 'video(v)'"
        )
    return TYPE_ALIASES[key]


def run(options: RunOptions) -> ProcessResult:
    """
    前処理の実行
    Raises:
        FileNotFoundError:  入力パス・設定ファイルが無い
        NotADirectoryError: 出力先がフォルダではない（同じ名前のファイルがある）
        ConfigError:        設定ファイルが不正
        ProcessingError:    入力フォルダが出力フォルダと同じ（または中にある）、
                            対象ファイルが無い、または失敗したファイルがある
    """
    if not options.path.exists():
        raise FileNotFoundError(f"Input path not found: {options.path}")
    if options.output.exists() and not options.output.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {options.output}")
    # 出力フォルダの中は処理対象から外すため、入力フォルダが出力フォルダと同じ（または中）だと
    # 「ファイルが見つからない」という分かりにくい結果になる。先に理由を伝える
    if options.path.is_dir() and options.path.resolve().is_relative_to(options.output.resolve()):
        raise ProcessingError(f"Input folder must not be the output folder or inside it: {options.path}")

    # 設定が不正なときに空の出力フォルダだけ作られないよう、読み込みを先に行う
    config = load_config(options.config)
    options.output.mkdir(parents=True, exist_ok=True)

    logger.info(f"Running {options.type} preprocessing")
    logger.info(f"Input: {options.path}  Output: {options.output}")

    result = process_files(options.path, options.type, config, options.output)

    # 1件でも失敗した・対象が無かった場合は、成功と表示せずにエラーにする
    if result.total == 0:
        raise ProcessingError(f"No {options.type} files found: {options.path}")
    if result.failed:
        raise ProcessingError(
            f"{result.failed} of {result.total} file(s) failed (succeeded: {result.succeeded})"
        )
    logger.info(f"Preprocessing completed successfully ({result.succeeded} file(s))")
    return result
