#!/usr/bin/env python3
"""コマンドライン（python main.py の引数と終了コード）"""

import sys
from pathlib import Path

import pytest
from loguru import logger

import main
from main import create_parser


@pytest.fixture
def run_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """sys.argv を差し替えて cli_main を実行し、(終了コード, ERROR 以上のログ) を返す"""
    # setup_logging が logs/ を作るため、作業ディレクトリを一時フォルダにする
    monkeypatch.chdir(tmp_path)
    errors: list[str] = []
    original_setup = main.setup_logging

    def setup_and_capture(*args, **kwargs):
        # cli_main が setup_logging でハンドラを入れ替えるため、その後に追加する
        original_setup(*args, **kwargs)
        logger.add(lambda m: errors.append(str(m)), level="ERROR")

    monkeypatch.setattr(main, "setup_logging", setup_and_capture)

    def _run(*argv: str) -> tuple[int, list[str]]:
        errors.clear()
        monkeypatch.setattr(sys, "argv", ["main.py", *argv])
        try:
            main.cli_main()
            code = 0
        except SystemExit as e:
            code = int(e.code or 0)
        finally:
            logger.remove()
        return code, list(errors)

    return _run


class TestArguments:
    """引数"""

    def test_defaults(self):
        """何も指定しなければ -t image -p ./assets -c ./config.yaml -o ./result"""
        args = create_parser().parse_args([])
        assert (args.type, args.path, args.config, args.output, args.interactive) == (
            "image", Path("./assets"), Path("./config.yaml"), Path("./result"), False,
        )

    def test_short_options(self):
        """-t / -p / -c / -o の短い形で指定できる"""
        args = create_parser().parse_args(["-t", "v", "-p", "in", "-c", "c.yaml", "-o", "out"])
        assert (args.type, args.path, args.config, args.output) == ("video", Path("in"), Path("c.yaml"), Path("out"))

    def test_invalid_type(self):
        """-t に image / video 以外を指定すると、使い方を表示して終了する"""
        with pytest.raises(SystemExit):
            create_parser().parse_args(["-t", "audio"])

    def test_help(self, run_cli, capsys: pytest.CaptureFixture[str]):
        """-h でヘルプを表示し、終了コード 0 で終わる"""
        code, _ = run_cli("-h")
        assert code == 0
        assert "--interactive" in capsys.readouterr().out

    def test_interactive_flag(self, run_cli, monkeypatch: pytest.MonkeyPatch):
        """--interactive を付けると、処理は実行せずに対話式モードを始める"""
        started = []
        monkeypatch.setattr(main, "interactive_main", lambda: started.append(True))
        monkeypatch.setattr(main, "run", lambda *_: pytest.fail("run() should not be called"))
        assert run_cli("--interactive") == (0, [])
        assert started == [True]


class TestExitCodes:
    """終了コード（README の表と同じ）"""

    def test_success_is_0(self, run_cli, tmp_path: Path, input_image: Path, config_file: Path):
        """全部成功したら 0。結果とログファイルが保存される"""
        code, errors = run_cli("-t", "i", "-p", str(input_image), "-c", str(config_file), "-o", str(tmp_path / "out"))
        assert (code, errors) == (0, [])
        assert (tmp_path / "out" / "photo_processed.jpg").exists()
        assert list((tmp_path / "logs").glob("debug_*.log"))

    def test_missing_input_is_2(self, run_cli, tmp_path: Path, config_file: Path):
        """入力パスが無ければ 2"""
        code, _ = run_cli("-p", str(tmp_path / "nope"), "-c", str(config_file))
        assert code == 2

    def test_missing_config_is_2(self, run_cli, tmp_path: Path, input_image: Path):
        """設定ファイルが無ければ 2"""
        code, _ = run_cli("-p", str(input_image), "-c", str(tmp_path / "nope.yaml"))
        assert code == 2

    def test_output_is_a_file_is_2(self, run_cli, tmp_path: Path, input_image: Path, config_file: Path):
        """出力先がフォルダではなくファイルなら 2（トレースバックは出さない）"""
        (tmp_path / "out").touch()
        code, errors = run_cli("-p", str(input_image), "-c", str(config_file), "-o", str(tmp_path / "out"))
        assert code == 2
        assert len(errors) == 1 and "Traceback" not in errors[0]

    def test_same_input_and_output_folder_is_1(self, run_cli, input_image: Path, config_file: Path):
        """入力と出力に同じフォルダを指定したら 1。理由がメッセージに出る"""
        folder = str(input_image.parent)
        code, errors = run_cli("-p", folder, "-c", str(config_file), "-o", folder)
        assert code == 1
        assert any("must not be the output folder" in e for e in errors)

    def test_failed_files_are_1(self, run_cli, tmp_path: Path, broken_image: Path, config_file: Path):
        """処理に失敗したファイルがあれば 1。何件失敗したかが表示される"""
        code, errors = run_cli("-p", str(broken_image), "-c", str(config_file), "-o", str(tmp_path / "out"))
        assert code == 1
        assert any("1 of 1 file(s) failed (succeeded: 0)" in e for e in errors)

    @pytest.mark.parametrize(
        "yaml_text",
        ["image_settings: {rotate: {angle: 9}}\n", "image_settings: [unclosed\n"],
        ids=["invalid-value", "yaml-syntax-error"],
    )
    def test_bad_config_is_1_without_traceback(self, run_cli, tmp_path: Path, input_image: Path, yaml_text: str):
        """設定ファイルが不正なら 1。トレースバックは出さず、エラーの内容だけを1回表示する"""
        bad = tmp_path / "bad.yaml"
        bad.write_text(yaml_text, encoding="utf-8")

        code, errors = run_cli("-p", str(input_image), "-c", str(bad), "-o", str(tmp_path / "out"))

        assert code == 1
        assert len(errors) == 1
        assert "Traceback" not in errors[0]

    def test_unexpected_error_is_1_with_traceback(self, run_cli, monkeypatch: pytest.MonkeyPatch, input_image: Path):
        """想定外のエラーは 1。原因を調べられるようトレースバックを1回だけ表示する"""
        def boom(*_):
            raise RuntimeError("boom")
        monkeypatch.setattr(main, "run", boom)

        code, errors = run_cli("-p", str(input_image))

        assert code == 1
        assert len(errors) == 1
        assert "Unexpected error" in errors[0] and "RuntimeError: boom" in errors[0]
