#!/usr/bin/env python3
"""設定ファイル（config.yaml の読み込み・チェック・警告）"""

from pathlib import Path

import pytest
import yaml
from loguru import logger

from app.config_loader import _SECTION_RULES, ConfigError, find_unknown_keys, load_config
from app.effects import EFFECTS
from config.constants import IMAGE_DEFAULTS, VIDEO_DEFAULTS

PROJECT_CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"

# Issue #1 に最初に載っていた旧形式の設定例
ISSUE_STYLE_CONFIG = """
resize:
  enabled: true
  width: 640
  height: 640
brightness:
  enabled: false
  value: 1.2
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _capture_warnings():
    warnings: list[str] = []
    sink = logger.add(lambda m: warnings.append(m.record["message"]), level="WARNING")
    return warnings, sink


class TestLoading:
    """読み込み"""

    def test_project_config_is_valid(self):
        """リポジトリの config.yaml はエラーにも警告にもならずに読み込める"""
        warnings, sink = _capture_warnings()
        try:
            config = load_config(PROJECT_CONFIG)
        finally:
            logger.remove(sink)
        assert set(config) == {"image_settings", "video_settings"}
        assert warnings == []

    def test_missing_file(self, tmp_path: Path):
        """ファイルが無ければ FileNotFoundError（CLI では終了コード 2）"""
        with pytest.raises(FileNotFoundError):
            load_config(tmp_path / "nope.yaml")

    def test_yaml_syntax_error(self, tmp_path: Path):
        """YAML の書き間違いは ConfigError になり、どこが悪いかがメッセージに入る"""
        with pytest.raises(ConfigError, match="YAML parse error"):
            load_config(_write(tmp_path, "image_settings: [unclosed\n"))

    def test_empty_file(self, tmp_path: Path):
        """空のファイルは「空です」と分かるエラーになる"""
        with pytest.raises(ConfigError, match="Config file is empty"):
            load_config(_write(tmp_path, ""))

    def test_top_level_must_be_mapping(self, tmp_path: Path):
        """中身が「項目: 値」の形でない（リストなど）ならエラー"""
        with pytest.raises(ConfigError, match="dictionary"):
            load_config(_write(tmp_path, "- a\n- b\n"))

    def test_legacy_section_names(self, tmp_path: Path):
        """旧形式のセクション名（image: / video:）でも読み込める"""
        config = load_config(_write(tmp_path, "image: {quality: 80}\nvideo: {fps: 12}\n"))
        assert config["image_settings"]["quality"] == 80
        assert config["video_settings"]["fps"] == 12


class TestDefaults:
    """デフォルト値"""

    def test_missing_items_use_defaults(self, tmp_path: Path):
        """書かれていない項目にはデフォルト値が入る"""
        config = load_config(_write(tmp_path, "image_settings: {}\n"))
        assert config["image_settings"] == IMAGE_DEFAULTS
        assert config["video_settings"] == VIDEO_DEFAULTS

    def test_user_values_override_defaults(self, tmp_path: Path):
        """書いた項目だけが上書きされ、他はデフォルトのまま"""
        config = load_config(_write(tmp_path, "video_settings: {fps: 12, save_image: true}\n"))
        assert config["video_settings"]["fps"] == 12
        assert config["video_settings"]["save_image"] is True
        assert config["video_settings"]["codec"] == VIDEO_DEFAULTS["codec"]

    def test_defaults_are_not_shared(self, tmp_path: Path):
        """読み込んだ設定を書き換えても、デフォルト値そのものは変わらない"""
        config = load_config(_write(tmp_path, "image_settings: {}\n"))
        config["image_settings"]["quality"] = 1
        assert IMAGE_DEFAULTS["quality"] != 1


class TestValueValidation:
    """値のチェック"""

    @pytest.mark.parametrize(
        ("yaml_text", "message"),
        [
            ("image_settings: {crop: {coordinates: [10, 10, 5, 20]}}", "left < right"),
            ("image_settings: {resize: {output_size: [100000, 100]}}", "at most"),
            ("video_settings: {rotate: {angle: 4}}", "Rotate angle"),
            ("video_settings: {flip: {options: diagonal}}", "Flip options"),
        ],
        ids=["crop", "resize", "rotate", "flip"],
    )
    def test_invalid_effect_values(self, tmp_path: Path, yaml_text: str, message: str):
        """加工の値が不正なら、読み込みの時点でエラーにする（細かい値の組み合わせは test_effects で確認）"""
        with pytest.raises(ConfigError, match=message):
            load_config(_write(tmp_path, yaml_text + "\n"))

    @pytest.mark.parametrize(
        ("yaml_text", "message"),
        [
            ("image_settings: {quality: 500}", "'quality' must be an integer from 1 to 100"),
            ("image_settings: {quality: high}", "'quality' must be an integer from 1 to 100"),
            ("video_settings: {fps: fast}", "'fps' must be a positive number"),
            ("video_settings: {fps: 0}", "'fps' must be a positive number"),
            ("video_settings: {codec: h2645}", "'codec' must be a 4-character code"),
            ("video_settings: {save_video: 'no'}", "'save_video' must be true or false"),
            ("video_settings: {preview: 1}", "'preview' must be true or false"),
        ],
        ids=["quality-500", "quality-text", "fps-text", "fps-zero", "codec-5chars", "save-video-text", "preview-number"],
    )
    def test_invalid_section_values(self, tmp_path: Path, yaml_text: str, message: str):
        """quality / fps / codec / preview などの値が不正なら、処理を始める前にエラーにする（入力した値もメッセージに入る）"""
        with pytest.raises(ConfigError, match=message):
            load_config(_write(tmp_path, yaml_text + "\n"))

    @pytest.mark.parametrize("value", ['"no"', "1", "yes please"], ids=["text-no", "number", "text"])
    def test_enabled_must_be_true_or_false(self, tmp_path: Path, value: str):
        """enabled が true / false 以外（"no" などの文字列や数字）ならエラー（"no" がオン扱いになるのを防ぐ）"""
        with pytest.raises(ConfigError, match=r"'rotate\.enabled' must be true or false"):
            load_config(_write(tmp_path, f"image_settings:\n  rotate:\n    enabled: {value}\n    angle: 1\n"))

    def test_every_section_item_has_a_rule(self):
        """デフォルト値のある項目には、すべて値のチェックが用意されている（追加し忘れ防止）"""
        assert set(IMAGE_DEFAULTS) | set(VIDEO_DEFAULTS) <= set(_SECTION_RULES)

    @pytest.mark.parametrize(
        "yaml_text",
        ["image_settings: {crop: [1, 2, 3, 4]}", "image_settings: [1, 2]"],
        ids=["effect-is-list", "section-is-list"],
    )
    def test_wrong_shape(self, tmp_path: Path, yaml_text: str):
        """セクションや加工が「項目: 値」の形でないとエラー"""
        with pytest.raises(ConfigError, match="must be a dictionary"):
            load_config(_write(tmp_path, yaml_text + "\n"))

    def test_error_names_the_section(self, tmp_path: Path):
        """エラーメッセージの先頭に、どのセクション（image / video）かが入る"""
        with pytest.raises(ConfigError, match=r"^video: Rotate angle"):
            load_config(_write(tmp_path, "video_settings: {rotate: {angle: 9}}\n"))

    def test_video_needs_some_output(self, tmp_path: Path):
        """動画の出力（save_video / save_image / preview）が全部オフならエラー（全フレーム処理しても何も残らないため）"""
        with pytest.raises(ConfigError, match="at least one of save_video"):
            load_config(_write(tmp_path, "video_settings: {save_video: false}\n"))

    def test_video_preview_only_is_allowed(self, tmp_path: Path):
        """プレビューだけ（保存なし）はエラーにしない"""
        load_config(_write(tmp_path, "video_settings: {save_video: false, preview: true}\n"))

    def test_empty_effect_is_allowed(self, tmp_path: Path):
        """'crop:' のように中身が空の加工はエラーにしない（何もしない扱い）"""
        config = load_config(_write(tmp_path, "image_settings:\n  crop:\n"))
        assert config["image_settings"]["crop"] is None

    def test_disabled_effect_is_not_checked(self, tmp_path: Path):
        """enabled: false の加工は、値が不正でもエラーにしない（使わないため）"""
        config = load_config(_write(tmp_path, "image_settings: {rotate: {enabled: false, angle: 9}}\n"))
        assert config["image_settings"]["rotate"]["angle"] == 9


class TestUnknownKeys:
    """知らない項目の警告"""

    def test_reports_each_unknown_key_with_its_path(self):
        """知らない項目は 'image_settings.resize.width' のように場所付きで見つかる（打ち間違い・別のセクションも含む）"""
        data = {
            "image_settings": {
                "resize": {"enabled": True, "width": 640, "output_size": [1, 1]},
                "blur": {"radius": 2},
                "quality": 90,
            },
            "video_settings": {"preview": True, "save_vidoe": True, "crop": None},
            "audio_settings": {},
        }
        assert find_unknown_keys(data) == [
            "image_settings.resize.width",
            "image_settings.blur",
            "video_settings.save_vidoe",
            "audio_settings",
        ]

    def test_legacy_section_names_are_known(self):
        """旧形式のセクション名（image: / video:）は知らない項目として扱わない"""
        assert find_unknown_keys({"image": {"quality": 90}, "video": {"fps": 30}}) == []

    def test_project_config_has_no_unknown_keys(self):
        """リポジトリの config.yaml には知らない項目が無い"""
        with open(PROJECT_CONFIG, encoding="utf-8") as f:
            assert find_unknown_keys(yaml.safe_load(f)) == []

    def test_every_effect_is_known(self):
        """effects.py にある加工は、すべて設定ファイルで使える（加工を追加しても警告にならない）"""
        data = {"image_settings": {e.name: {"enabled": True, e.param: None} for e in EFFECTS}}
        assert find_unknown_keys(data) == []

    def test_issue_style_config_warns_with_hint(self, tmp_path: Path):
        """Issue #1 の旧形式の設定を読むと、正しい書き場所を示す警告が出る"""
        warnings, sink = _capture_warnings()
        try:
            load_config(_write(tmp_path, ISSUE_STYLE_CONFIG))
        finally:
            logger.remove(sink)

        assert warnings == [
            "Unknown config key ignored: 'resize' (use 'image_settings.resize' or 'video_settings.resize')",
            "Unknown config key ignored: 'brightness' (use 'image_settings.brightness' or 'video_settings.brightness')",
        ]
