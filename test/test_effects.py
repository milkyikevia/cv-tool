#!/usr/bin/env python3
"""加工（Crop / Resize / Brightness / Saturation / Rotate / Flip）"""

import numpy as np
import pytest
from PIL import Image

from app.effects import (
    EFFECTS,
    apply_brightness,
    apply_crop,
    apply_effects,
    apply_flip,
    apply_resize,
    apply_rotate,
    apply_saturation,
)

RED, BLUE = (255, 0, 0), (0, 0, 255)


def _pixel(img: Image.Image, x: int, y: int) -> tuple[int, ...]:
    return tuple(int(v) for v in np.asarray(img)[y, x])


def _validate(name: str, value) -> None:
    next(e for e in EFFECTS if e.name == name).validate(value)


class TestCrop:
    """Crop（切り抜き）"""

    def test_cuts_region(self, split_image):
        """[左, 上, 右, 下] を指定すると、その範囲だけが切り抜かれる"""
        assert apply_crop(split_image, [50, 10, 150, 60]).size == (100, 50)

    def test_clips_to_image_size(self, split_image):
        """画像からはみ出す座標を指定すると、画像内に収まる範囲だけが切り抜かれる"""
        assert apply_crop(split_image, [150, 0, 999, 999]).size == (50, 100)

    def test_fully_outside_raises(self, split_image):
        """範囲がすべて画像の外なら、空の画像を作らずにエラーにする"""
        with pytest.raises(ValueError, match="outside the image"):
            apply_crop(split_image, [500, 0, 600, 50])


class TestResize:
    """Resize（解像度変更）"""

    def test_changes_size(self, split_image):
        """[幅, 高さ] を指定すると、そのサイズになる"""
        assert apply_resize(split_image, [64, 32]).size == (64, 32)

    def test_same_size_is_skipped(self, split_image):
        """今と同じサイズなら、計算せずにそのまま返す（無駄な処理をしない）"""
        assert apply_resize(split_image, [200, 100]) is split_image


class TestBrightnessSaturation:
    """Brightness（明るさ）/ Saturation（彩度）"""

    def test_brightness_scales_pixels(self):
        """factor 倍の明るさになる（1.5 で明るく、0.5 で暗く）"""
        img = Image.new("RGB", (4, 4), (100, 100, 100))
        assert _pixel(apply_brightness(img, 1.5), 0, 0) == (150, 150, 150)
        assert _pixel(apply_brightness(img, 0.5), 0, 0) == (50, 50, 50)

    def test_saturation_zero_is_grayscale(self):
        """彩度 0 にすると白黒になる"""
        img = Image.new("RGB", (4, 4), (200, 50, 50))
        r, g, b = _pixel(apply_saturation(img, 0.0), 0, 0)
        assert r == g == b

    def test_factor_one_is_skipped(self, split_image):
        """factor が 1（変化なし）なら、計算せずにそのまま返す"""
        assert apply_brightness(split_image, 1.0) is split_image
        assert apply_saturation(split_image, 1) is split_image


class TestRotate:
    """Rotate（90度単位の回転・時計回り）"""

    def test_90_clockwise(self, split_image):
        """angle=1 で時計回りに 90° 回り、左側（赤）が上に来る"""
        out = apply_rotate(split_image, 1)
        assert out.size == (100, 200)
        assert _pixel(out, 50, 10) == RED
        assert _pixel(out, 50, 190) == BLUE

    def test_180(self, split_image):
        """angle=2 で 180° 回り、上下左右が逆になる（右側の青が左に来る）"""
        out = apply_rotate(split_image, 2)
        assert out.size == (200, 100)
        assert _pixel(out, 10, 50) == BLUE

    def test_270_clockwise(self, split_image):
        """angle=3 で時計回りに 270° 回り、右側（青）が上に来る"""
        out = apply_rotate(split_image, 3)
        assert out.size == (100, 200)
        assert _pixel(out, 50, 10) == BLUE

    def test_zero_is_skipped(self, split_image):
        """angle=0 なら何もしない"""
        assert apply_rotate(split_image, 0) is split_image


class TestFlip:
    """Flip（反転）"""

    def test_horizontally(self, split_image):
        """horizontally で左右が反転する"""
        out = apply_flip(split_image, "horizontally")
        assert _pixel(out, 10, 50) == BLUE
        assert _pixel(out, 190, 50) == RED

    def test_vertically(self):
        """vertically で上下が反転する"""
        a = np.zeros((10, 10, 3), np.uint8)
        a[:5] = 255
        out = apply_flip(Image.fromarray(a), "vertically")
        assert _pixel(out, 0, 0) == (0, 0, 0)
        assert _pixel(out, 0, 9) == (255, 255, 255)


class TestValueValidation:
    """設定値のチェック（config.yaml の読み込み時に使われる）"""

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("crop", [0, 0, 10, 10]),
            ("resize", [1, 16384]),
            ("brightness", 0.5),
            ("saturation", 2),
            ("rotate", 0),
            ("flip", "vertically"),
        ],
        ids=["crop", "resize-max", "brightness", "saturation", "rotate-0", "flip"],
    )
    def test_accepts_valid_values(self, name: str, value):
        """正しい値はエラーにならない（上限ちょうどの値も含む）"""
        _validate(name, value)

    @pytest.mark.parametrize(
        ("name", "value", "message"),
        [
            ("crop", [10, 10, 5, 20], "left < right"),
            ("crop", [0, 0, 10], "left, top, right, bottom"),
            ("crop", [0, 0, True, 10], "non-negative integers"),
            ("resize", [640], r"\[width, height\]"),
            ("resize", [0, 10], "positive integers"),
            ("resize", [100000, 10], "at most"),
            ("brightness", -1, "Brightness factor"),
            ("brightness", True, "Brightness factor"),
            ("saturation", 0, "Saturation factor"),
            ("rotate", 4, "Rotate angle"),
            ("rotate", True, "Rotate angle"),
            ("flip", "diagonal", "Flip options"),
        ],
        ids=[
            "crop-reversed", "crop-3-values", "crop-bool", "resize-1-value", "resize-zero", "resize-too-large",
            "brightness-negative", "brightness-bool", "saturation-zero", "rotate-4", "rotate-bool", "flip-unknown",
        ],
    )
    def test_rejects_invalid_values(self, name: str, value, message: str):
        """不正な値（範囲外・型違い・true/false の数値扱い・巨大サイズ）は、何が悪いかが分かるエラーになる"""
        with pytest.raises(ValueError, match=message):
            _validate(name, value)


class TestPipeline:
    """加工の組み合わせと実行順"""

    def test_order_matches_issue(self):
        """実行順は Issue #1 の Crop → Resize → Brightness → Saturation → Rotate → Flip"""
        assert [e.name for e in EFFECTS] == ["crop", "resize", "brightness", "saturation", "rotate", "flip"]

    def test_crop_runs_before_resize(self, split_image):
        """Crop の後に Resize されるため、最終サイズは resize の指定どおりで、中身は切り抜いた部分になる"""
        settings = {
            "crop":   {"coordinates": [0, 0, 100, 100]},
            "resize": {"output_size": [30, 20]},
        }
        out = apply_effects(split_image, settings)
        assert out.size == (30, 20)
        assert _pixel(out, 29, 19) == RED  # 左半分(赤)だけを切り抜いている

    def test_empty_settings_change_nothing(self, split_image):
        """何も設定しなければ、画像はそのまま"""
        assert apply_effects(split_image, {}) is split_image

    def test_skips_disabled_empty_and_unset_effects(self, split_image):
        """enabled: false・中身が空・値が未設定の加工はどれも実行されない"""
        settings = {
            "crop":   {"enabled": False, "coordinates": [0, 0, 10, 10]},
            "resize": None,               # YAML で 'resize:' だけ書かれた場合
            "rotate": {"enabled": True},  # 値が無い場合
        }
        assert apply_effects(split_image, settings) is split_image
