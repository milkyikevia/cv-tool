#!/usr/bin/env python3

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageEnhance

from config.constants import MAX_OUTPUT_SIDE, Config
from utils.validation import is_int, is_number


@dataclass(frozen=True)
class Effect:
    """
    1つの前処理の定義
    設定項目名・値の検証・適用処理をまとめて持つため、effect を追加するときはここだけ触ればよい
    """
    name:     str                                        # config.yaml のキー (例: "crop")
    param:    str                                        # enabled 以外の設定項目 (例: "coordinates")
    apply:    Callable[[Image.Image, Any], Image.Image]  # param の値を受け取って画像を加工する
    validate: Callable[[Any], None]                      # 不正な値なら ValueError を送出する


# ----------------------------
# Crop
# ----------------------------
def _validate_crop(coords: Any) -> None:
    if not isinstance(coords, list) or len(coords) != 4:
        raise ValueError("Crop coordinates must be [left, top, right, bottom]")
    if not all(is_int(c) and c >= 0 for c in coords):
        raise ValueError("Crop coordinates must be non-negative integers")
    left, top, right, bottom = coords
    if left >= right or top >= bottom:
        raise ValueError("Crop coordinates must satisfy left < right and top < bottom")


def apply_crop(img: Image.Image, coords: list[int]) -> Image.Image:
    # 画像サイズを超える座標が来た場合に備えてクリップする
    width, height = img.size
    left, top, right, bottom = coords
    left, top = max(0, left), max(0, top)
    right, bottom = min(width, right), min(height, bottom)
    if left >= right or top >= bottom:
        raise ValueError(f"Crop coordinates {coords} are outside the image (size: {width}x{height})")
    return img.crop((left, top, right, bottom))


# ----------------------------
# Resize
# ----------------------------
def _validate_resize(size: Any) -> None:
    if not isinstance(size, list) or len(size) != 2:
        raise ValueError("Resize output_size must be [width, height]")
    if not all(is_int(v) and v > 0 for v in size):
        raise ValueError("Resize output_size must be positive integers")
    if any(v > MAX_OUTPUT_SIDE for v in size):
        raise ValueError(f"Resize output_size must be at most {MAX_OUTPUT_SIDE}")


def apply_resize(img: Image.Image, size: list[int]) -> Image.Image:
    if tuple(size) == img.size:
        return img
    return img.resize(tuple(size), Image.Resampling.LANCZOS)


# ----------------------------
# Brightness / Saturation
# ----------------------------
def _factor_validator(label: str) -> Callable[[Any], None]:
    def validate(factor: Any) -> None:
        if not is_number(factor) or factor <= 0:
            raise ValueError(f"{label} factor must be positive")
    return validate


def _enhancer(enhancer: Callable[[Image.Image], Any]) -> Callable[[Image.Image, float], Image.Image]:
    def apply(img: Image.Image, factor: float) -> Image.Image:
        # factor=1.0 は無変化のため計算を省略する
        return img if factor == 1 else enhancer(img).enhance(factor)
    return apply


apply_brightness = _enhancer(ImageEnhance.Brightness)
apply_saturation = _enhancer(ImageEnhance.Color)


# ----------------------------
# Rotate / Flip
# 90度単位の回転・反転はピクセルの並べ替えだけで済むため、補間なしの transpose で統一する
# ----------------------------
_ROTATIONS: dict[int, Image.Transpose] = {
    1: Image.Transpose.ROTATE_270,  # PIL の ROTATE_* は反時計回り
    2: Image.Transpose.ROTATE_180,
    3: Image.Transpose.ROTATE_90,
}

_FLIPS: dict[str, Image.Transpose] = {
    "horizontally": Image.Transpose.FLIP_LEFT_RIGHT,
    "vertically":   Image.Transpose.FLIP_TOP_BOTTOM,
}


def _validate_rotate(angle: Any) -> None:
    if not is_int(angle) or not (0 <= angle <= 3):
        raise ValueError("Rotate angle must be 0, 1, 2 or 3 (clockwise, in 90-degree steps)")


def _validate_flip(option: Any) -> None:
    if option not in _FLIPS:
        raise ValueError("Flip options must be 'vertically' or 'horizontally'")


def apply_rotate(img: Image.Image, angle: int) -> Image.Image:
    method = _ROTATIONS.get(angle)
    return img if method is None else img.transpose(method)


def apply_flip(img: Image.Image, option: str) -> Image.Image:
    method = _FLIPS.get(option)
    return img if method is None else img.transpose(method)


# ----------------------------
# Pipeline
# ----------------------------
# 実行順: Crop → Resize → Brightness → Saturation → Rotate → Flip（この並び順で適用する）
EFFECTS: tuple[Effect, ...] = (
    Effect("crop",       "coordinates", apply_crop,       _validate_crop),
    Effect("resize",     "output_size", apply_resize,     _validate_resize),
    Effect("brightness", "factor",      apply_brightness, _factor_validator("Brightness")),
    Effect("saturation", "factor",      apply_saturation, _factor_validator("Saturation")),
    Effect("rotate",     "angle",       apply_rotate,     _validate_rotate),
    Effect("flip",       "options",     apply_flip,       _validate_flip),
)


def apply_effects(img: Image.Image, settings: Config) -> Image.Image:
    """
    settings（image_settings または video_settings）に従い、
    有効かつ値が設定されているエフェクトのみを決められた順序で適用する
    """
    for effect in EFFECTS:
        effect_cfg = settings.get(effect.name) or {}
        value = effect_cfg.get(effect.param)
        if effect_cfg.get("enabled", True) and value is not None:
            img = effect.apply(img, value)
    return img
