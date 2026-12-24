#!/usr/bin/env python3

from typing import Any

# 設定（config.yaml の内容）の型
Config = dict[str, Any]

# タイプエイリアス（normalize_type で使用）
TYPE_ALIASES: dict[str, str] = {
    "image": "image",
    "i":     "image",
    "video": "video",
    "v":     "video",
}

# サポートされる拡張子（先頭にドットを含む）
IMAGE_EXTENSIONS: list[str] = [".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"]
VIDEO_EXTENSIONS: list[str] = [".mp4", ".mov", ".avi", ".mkv", ".wmv"]

# セクションごとの設定項目（effect 以外）とデフォルト値
# ※ ここに無い項目は config.yaml に書いても「未知の項目」として警告される
IMAGE_DEFAULTS: Config = {
    "quality": 95,  # JPEG の保存品質
}
VIDEO_DEFAULTS: Config = {
    "fps":        30.0,    # 動画から取得できない場合に使う
    "codec":      "mp4v",
    "preview":    False,
    "save_video": True,
    "save_image": False,
}

# CLI / インタラクティブモード共通のデフォルトパス
DEFAULT_INPUT_PATH:  str = "./assets"
DEFAULT_CONFIG_PATH: str = "./config.yaml"
DEFAULT_OUTPUT_PATH: str = "./result"

# resize の上限（設定ミスによる巨大なメモリ確保を防ぐ）
MAX_OUTPUT_SIDE: int = 16384
