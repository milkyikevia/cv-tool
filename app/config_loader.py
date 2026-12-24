#!/usr/bin/env python3

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.effects import EFFECTS
from config.constants import IMAGE_DEFAULTS, VIDEO_DEFAULTS, Config
from utils.validation import is_int, is_number

# セクション名 → デフォルト値（キー一覧はそのまま「使える項目」になる）
SECTION_DEFAULTS: dict[str, Config] = {
    "image": IMAGE_DEFAULTS,
    "video": VIDEO_DEFAULTS,
}

_EFFECTS_BY_NAME = {effect.name: effect for effect in EFFECTS}

# セクション固有の項目 → (正しい値か, エラー時の説明)
# 実行中（ファイルごと）に分かりにくいエラーで落ちないよう、読み込み時に確認する
_SECTION_RULES: dict[str, tuple[Callable[[Any], bool], str]] = {
    "quality":    (lambda v: is_int(v) and 1 <= v <= 100,         "an integer from 1 to 100"),
    "fps":        (lambda v: is_number(v) and v > 0,              "a positive number"),
    "codec":      (lambda v: isinstance(v, str) and len(v) == 4,  "a 4-character code such as 'mp4v'"),
    "preview":    (lambda v: isinstance(v, bool),                 "true or false"),
    "save_video": (lambda v: isinstance(v, bool),                 "true or false"),
    "save_image": (lambda v: isinstance(v, bool),                 "true or false"),
}


class ConfigError(ValueError):
    """設定ファイルの内容が不正（どこが不正かをメッセージに含める）"""


# ----------------------------
# Config Loader
# ----------------------------
def load_config(config_file_path: str | Path) -> Config:
    """
    YAML形式の設定ファイルを読み込み、検証してデフォルト値を補う
    Args:
        config_file_path: 設定ファイルのパス
    Returns:
        {'image_settings': {...}, 'video_settings': {...}}
    Raises:
        FileNotFoundError: ファイルが無い
        ConfigError:       YAML の書き間違い・値が不正
    """
    config_path = Path(config_file_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_file_path}")

    try:
        with open(config_path, encoding="utf-8") as f:
            config_data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML parse error in {config_file_path}: {e}") from e

    if config_data is None:
        raise ConfigError(f"Config file is empty: {config_file_path}")
    if not isinstance(config_data, dict):
        raise ConfigError("Config file must contain a YAML dictionary")

    # 書き間違えた項目は黙って無視されてしまうため、警告で知らせる
    for key_path in find_unknown_keys(config_data):
        hint = _UNKNOWN_KEY_HINTS.get(key_path, "")
        logger.warning(f"Unknown config key ignored: '{key_path}'{hint}")

    config = {f"{name}_settings": _load_section(config_data, name) for name in SECTION_DEFAULTS}

    logger.info(f"Configuration loaded: {config_file_path}")
    logger.debug(f"Config content: {config}")
    return config


# ----------------------------
# Section Loading + Validation
# ----------------------------
def _load_section(config_data: Config, name: str) -> Config:
    """'<name>_settings'（旧形式の '<name>' も可）を検証し、デフォルト値を補って返す"""
    section = config_data.get(f"{name}_settings") or config_data.get(name) or {}
    if not isinstance(section, dict):
        raise ConfigError(f"{name}_settings must be a dictionary")
    section = {**SECTION_DEFAULTS[name], **copy.deepcopy(section)}

    for key in SECTION_DEFAULTS[name]:
        is_valid, expected = _SECTION_RULES[key]
        if not is_valid(section[key]):
            raise ConfigError(f"{name}: '{key}' must be {expected} (got: {section[key]!r})")

    for effect in EFFECTS:
        # 'crop:' のように中身が空の場合は None になるため {} として扱う
        effect_cfg = section.get(effect.name) or {}
        if not isinstance(effect_cfg, dict):
            raise ConfigError(f"{name}: '{effect.name}' must be a dictionary")
        enabled = effect_cfg.get("enabled", True)
        # "no" のような文字列は true 扱いになってしまうため、true / false 以外は受け付けない
        if not isinstance(enabled, bool):
            raise ConfigError(f"{name}: '{effect.name}.enabled' must be true or false (got: {enabled!r})")
        value = effect_cfg.get(effect.param)
        if not enabled or value is None:
            continue
        try:
            effect.validate(value)
        except ValueError as e:
            raise ConfigError(f"{name}: {e}") from e

    # 出力が何も無いと、全フレームを処理しても結果が残らない
    if name == "video" and not any(section[k] for k in ("save_video", "save_image", "preview")):
        raise ConfigError("video: at least one of save_video / save_image / preview must be true")

    return section


# ----------------------------
# Unknown Key Detection
# ----------------------------
# effect をトップレベルに書いた場合（旧形式の設定例）のヒント
_UNKNOWN_KEY_HINTS: dict[str, str] = {
    name: f" (use 'image_settings.{name}' or 'video_settings.{name}')" for name in _EFFECTS_BY_NAME
}


def find_unknown_keys(config_data: Config) -> list[str]:
    """
    設定ファイル内の未知の項目を 'image_settings.resize.width' のようなパスで返す
    （値の型チェックは _load_section 側で行うため、ここでは dict 以外は辿らない）
    """
    unknown: list[str] = []
    for top_key, section in config_data.items():
        name = str(top_key).removesuffix("_settings")
        if name not in SECTION_DEFAULTS:
            unknown.append(str(top_key))
            continue
        if not isinstance(section, dict):
            continue

        for key, effect_cfg in section.items():
            if key in SECTION_DEFAULTS[name]:
                continue
            effect = _EFFECTS_BY_NAME.get(key)
            if effect is None:
                unknown.append(f"{top_key}.{key}")
                continue
            if not isinstance(effect_cfg, dict):
                continue
            allowed = {"enabled", effect.param}
            unknown.extend(f"{top_key}.{key}.{k}" for k in effect_cfg if k not in allowed)
    return unknown
