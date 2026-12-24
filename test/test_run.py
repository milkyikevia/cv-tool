#!/usr/bin/env python3
"""実行と結果の判定（CLI・対話式モード共通の run()）"""

import argparse
from pathlib import Path

import pytest

from app.config_loader import ConfigError
from app.runner import ProcessingError, RunOptions, normalize_type, run


class TestDataType:
    """データタイプの指定"""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("image", "image"), ("i", "image"), ("VIDEO", "video"), ("v", "video")],
    )
    def test_aliases(self, value: str, expected: str):
        """image / i / video / v のどれでも指定でき、大文字でもよい"""
        assert normalize_type(value) == expected

    def test_invalid(self):
        """それ以外はエラーになり、使える値がメッセージに出る"""
        with pytest.raises(argparse.ArgumentTypeError, match="Use 'image\\(i\\)' or 'video\\(v\\)'"):
            normalize_type("audio")

    def test_defaults(self):
        """何も指定しなければ image / ./assets / ./config.yaml / ./result"""
        assert RunOptions() == RunOptions("image", Path("./assets"), Path("./config.yaml"), Path("./result"))


class TestRun:
    """実行"""

    def test_success(self, tmp_path: Path, input_image: Path, config_file: Path):
        """正しく処理できたら、結果が保存され、成功件数が返る"""
        out = tmp_path / "out"
        result = run(RunOptions(type="image", path=input_image, config=config_file, output=out))
        assert (result.succeeded, result.failed) == (1, 0)
        assert (out / "photo_processed.jpg").exists()

    def test_creates_nested_output_dir(self, tmp_path: Path, input_image: Path, config_file: Path):
        """出力フォルダが無ければ、途中のフォルダも含めて作る"""
        out = tmp_path / "a" / "b" / "c"
        run(RunOptions(path=input_image, config=config_file, output=out))
        assert (out / "photo_processed.jpg").exists()

    def test_output_is_a_file(self, tmp_path: Path, input_image: Path, config_file: Path):
        """出力先に同じ名前のファイルがあれば NotADirectoryError（中身を上書きしない）"""
        out = tmp_path / "out"
        out.write_text("keep me")
        with pytest.raises(NotADirectoryError, match="Output path is not a directory"):
            run(RunOptions(path=input_image, config=config_file, output=out))
        assert out.read_text() == "keep me"

    @pytest.mark.parametrize("output", [".", "sub/.."], ids=["same-folder", "same-folder-other-spelling"])
    def test_input_folder_same_as_output(self, input_image: Path, config_file: Path, output: str):
        """入力フォルダと出力フォルダが同じなら、「ファイルが無い」ではなく理由の分かるエラーにする"""
        (input_image.parent / "sub").mkdir()
        with pytest.raises(ProcessingError, match="must not be the output folder or inside it"):
            run(RunOptions(path=input_image.parent, config=config_file, output=input_image.parent / output))

    def test_input_folder_inside_output(self, tmp_path: Path, input_image: Path, config_file: Path):
        """入力フォルダが出力フォルダの中にある場合も、同じく理由の分かるエラーにする"""
        with pytest.raises(ProcessingError, match="must not be the output folder or inside it"):
            run(RunOptions(path=input_image.parent, config=config_file, output=tmp_path))

    def test_single_file_inside_output_is_allowed(self, input_image: Path, config_file: Path):
        """ファイルを1つ指定した場合は、出力フォルダの中にあっても処理できる"""
        result = run(RunOptions(path=input_image, config=config_file, output=input_image.parent))
        assert result.succeeded == 1
        assert (input_image.parent / "photo_processed.jpg").exists()

    def test_missing_input(self, tmp_path: Path, config_file: Path):
        """入力パスが無ければ FileNotFoundError"""
        with pytest.raises(FileNotFoundError, match="Input path not found"):
            run(RunOptions(path=tmp_path / "nope", config=config_file, output=tmp_path / "out"))

    def test_missing_config_creates_nothing(self, tmp_path: Path, input_image: Path):
        """設定ファイルが無ければ FileNotFoundError で、出力フォルダも作らない"""
        out = tmp_path / "out"
        with pytest.raises(FileNotFoundError, match="Configuration file not found"):
            run(RunOptions(path=input_image, config=tmp_path / "nope.yaml", output=out))
        assert not out.exists()

    def test_invalid_config_creates_nothing(self, tmp_path: Path, input_image: Path):
        """設定ファイルが不正なら ConfigError で、出力フォルダも作らない"""
        bad = tmp_path / "bad.yaml"
        bad.write_text("image_settings: {rotate: {angle: 9}}\n", encoding="utf-8")
        out = tmp_path / "out"
        with pytest.raises(ConfigError):
            run(RunOptions(path=input_image, config=bad, output=out))
        assert not out.exists()


class TestResultJudgement:
    """成功・失敗の判定（全部成功したときだけ成功）"""

    def test_all_failed(self, tmp_path: Path, broken_image: Path, config_file: Path):
        """全部失敗したら ProcessingError（「成功」と表示しない）"""
        with pytest.raises(ProcessingError, match="1 of 1 file"):
            run(RunOptions(path=broken_image, config=config_file, output=tmp_path / "out"))

    def test_partial_failure(self, tmp_path: Path, input_image: Path, broken_image: Path, config_file: Path):
        """一部だけ失敗しても ProcessingError。成功したファイルの結果は残る"""
        out = tmp_path / "out"
        with pytest.raises(ProcessingError, match=r"1 of 2 file\(s\) failed \(succeeded: 1\)"):
            run(RunOptions(path=input_image.parent, config=config_file, output=out))
        assert (out / "photo_processed.jpg").exists()

    def test_no_matching_files(self, tmp_path: Path, input_image: Path, config_file: Path):
        """対象のファイルが無ければ ProcessingError（画像しかないフォルダを video で指定した場合など）"""
        with pytest.raises(ProcessingError, match="No video files found"):
            run(RunOptions(type="video", path=input_image.parent, config=config_file, output=tmp_path / "out"))
