#!/usr/bin/env python3
"""対話式モード（python main.py --interactive）"""

import stat
from pathlib import Path

import pytest
from loguru import logger

from app import interactive
from app.interactive import get_completions, handle_set, handle_show, setup_readline
from app.runner import RunOptions


def _feed_input(monkeypatch: pytest.MonkeyPatch, lines: list[str | type[BaseException]]) -> None:
    """input() の戻り値を順に差し替える（例外クラスを渡すとその例外を送出する）"""
    queue = iter(lines)

    def fake_input(_prompt: str = "") -> str:
        item = next(queue)
        if isinstance(item, type):
            raise item()
        return item

    monkeypatch.setattr("builtins.input", fake_input)
    # ホームディレクトリに履歴ファイルを作らないよう無効化する
    monkeypatch.setattr(interactive, "setup_readline", lambda: None)


class TestSetCommand:
    """set コマンド"""

    def test_type(self, capsys: pytest.CaptureFixture[str]):
        """set type v で video になり、不正な値なら変わらずにエラーを表示する"""
        state = RunOptions()
        handle_set(["set", "type", "v"], state)
        assert state.type == "video"
        handle_set(["set", "type", "audio"], state)
        assert state.type == "video"
        assert "Invalid type" in capsys.readouterr().out

    def test_path_and_config_must_exist(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        """path / config は存在するものだけ設定でき、無ければ「存在しません」と表示する"""
        state = RunOptions()
        handle_set(["set", "path", str(tmp_path)], state)
        assert state.path == tmp_path
        handle_set(["set", "config", str(tmp_path / "nope.yaml")], state)
        assert state.config == Path("./config.yaml")
        assert "存在しません" in capsys.readouterr().out

    def test_path_with_spaces(self, tmp_path: Path):
        """空白を含むパスもそのまま指定できる"""
        folder = tmp_path / "my photos"
        folder.mkdir()
        state = RunOptions()
        handle_set(["set", "path", *str(folder).split(" ")], state)
        assert state.path == folder

    def test_output_need_not_exist(self, tmp_path: Path):
        """output はまだ無いフォルダでも指定できる（実行時に作られる）"""
        state = RunOptions()
        handle_set(["set", "output", str(tmp_path / "new")], state)
        assert state.output == tmp_path / "new"

    @pytest.mark.parametrize(
        ("parts", "message"),
        [(["set"], "使用法"), (["set", "type"], "使用法"), (["set", "color", "red"], "不明なオプション")],
        ids=["no-option", "no-value", "unknown-option"],
    )
    def test_usage_errors(self, parts: list[str], message: str, capsys: pytest.CaptureFixture[str]):
        """オプションや値が足りない・知らないオプションなら、使い方やエラーを表示する"""
        handle_set(parts, RunOptions())
        assert message in capsys.readouterr().out


class TestShowAndHelp:
    """show / help コマンド"""

    def test_show(self, capsys: pytest.CaptureFixture[str]):
        """show で今の設定（type / path / config / output）を表示する"""
        handle_show(RunOptions(type="video"))
        out = capsys.readouterr().out
        assert "type   : video" in out
        assert "output : result" in out

    def test_help(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
        """help でコマンド一覧を表示する（type に使える値も出る）"""
        _feed_input(monkeypatch, ["help", "exit"])
        interactive.interactive_main()
        out = capsys.readouterr().out
        assert "コマンド:" in out
        assert "set type <image|i|video|v>" in out


class TestSession:
    """セッション全体の流れ"""

    def test_set_then_run(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, input_image: Path, config_file: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        """set で指定してから run すると処理される。空行・大文字・知らないコマンドが混ざっても続く"""
        out = tmp_path / "out"
        _feed_input(monkeypatch, [
            "", "SHOW",
            f"set path {input_image}", f"set config {config_file}", f"set output {out}",
            "run", "dance", "exit",
        ])

        interactive.interactive_main()

        assert "不明なコマンド: dance" in capsys.readouterr().out
        assert (out / "photo_processed.jpg").exists()

    def test_run_failure_keeps_session(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        """run が失敗してもセッションは終わらない。画面には要点だけ、詳細はログファイル（DEBUG）に残る"""
        records: list = []
        sink = logger.add(lambda m: records.append(m.record), level="DEBUG")
        _feed_input(monkeypatch, [f"set output {tmp_path}", "run", "show", "exit"])
        try:
            interactive.interactive_main()  # ./assets が無いので run は失敗する
        finally:
            logger.remove(sink)

        errors = [r for r in records if r["level"].name == "ERROR"]
        assert len(errors) == 1 and "実行に失敗しました" in errors[0]["message"]
        assert errors[0]["exception"] is None
        assert any(r["exception"] is not None for r in records if r["level"].name == "DEBUG")

    @pytest.mark.parametrize("exc", [KeyboardInterrupt, EOFError], ids=["ctrl-c", "ctrl-d"])
    def test_stops_on_ctrl_c_and_ctrl_d(self, monkeypatch: pytest.MonkeyPatch, exc: type[BaseException]):
        """Ctrl+C・Ctrl+D（入力の終わり）で終了する（以前は Ctrl+D で無限ループになっていた）"""
        _feed_input(monkeypatch, ["show", exc])
        interactive.interactive_main()

    def test_unexpected_error_keeps_session(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
        """コマンドの処理中に想定外のエラーが起きても、セッションは続く"""
        def broken_show(_state):
            raise RuntimeError("broken")
        monkeypatch.setattr(interactive, "handle_show", broken_show)
        _feed_input(monkeypatch, ["show", "help", "exit"])

        interactive.interactive_main()

        assert "コマンド:" in capsys.readouterr().out  # show の後の help も実行された


class TestCompletion:
    """Tab 補完"""

    @pytest.mark.parametrize(
        ("line", "text", "expected"),
        [
            ("", "", ["set ", "show ", "run ", "help ", "exit "]),
            ("s", "s", ["set ", "show "]),
            ("set ", "", ["type ", "path ", "config ", "output "]),
            ("set o", "o", ["output "]),
            ("set type ", "", ["image", "i", "video", "v"]),
            ("set type v", "v", ["video", "v"]),
            ("run ", "", []),
            ("set type image ", "", []),
        ],
        ids=["empty", "s", "set", "set-o", "set-type", "set-type-v", "after-run", "after-value"],
    )
    def test_commands_and_options(self, line: str, text: str, expected: list[str]):
        """入力中の位置に応じて、コマンド・オプション・type の値を補完する（不要な位置では何も出さない）"""
        assert get_completions(line, text) == expected

    def test_paths(self, tmp_path: Path):
        """set path などではファイル・フォルダ名を補完し、フォルダには / を付ける"""
        (tmp_path / "images").mkdir()
        (tmp_path / "image.jpg").touch()
        (tmp_path / "other.png").touch()
        prefix = str(tmp_path / "ima")

        result = get_completions(f"set path {prefix}", prefix)

        assert result == [str(tmp_path / "image.jpg"), str(tmp_path / "images") + "/"]

    def test_paths_with_glob_characters(self, tmp_path: Path):
        """ファイル名に [ ] などの記号が入っていても正しく補完する"""
        (tmp_path / "[draft] a.jpg").touch()
        (tmp_path / "d.jpg").touch()
        prefix = str(tmp_path / "[d")

        assert get_completions(f"set path {prefix}", prefix) == [str(tmp_path / "[draft] a.jpg")]

    def test_home_directory(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """~/ で始まるパスも補完し、表示は ~/ のまま"""
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / "photos").mkdir()

        assert get_completions("set path ~/pho", "~/pho") == ["~/photos/"]


@pytest.fixture
def saved_history(monkeypatch: pytest.MonkeyPatch):
    """atexit に登録される履歴の保存処理を横取りし、テスト内で呼べるようにする"""
    if interactive.readline is None:
        pytest.skip("readline is not available")
    interactive.readline.clear_history()
    registered: list = []
    monkeypatch.setattr(interactive.atexit, "register", registered.append)
    yield registered
    interactive.readline.clear_history()
    interactive.readline.set_completer(None)


class TestHistory:
    """コマンド履歴（↑↓キー）"""

    def test_saved_with_private_permissions(self, tmp_path: Path, saved_history: list):
        """終了時に履歴が保存され、本人だけが読み書きできる（600）"""
        history = tmp_path / "history"
        setup_readline(history)
        interactive.readline.add_history("set type video")

        saved_history[0]()

        assert history.read_text().splitlines()[-1] == "set type video"
        assert stat.S_IMODE(history.stat().st_mode) == 0o600

    def test_existing_file_permissions_are_tightened(self, tmp_path: Path, saved_history: list):
        """すでに他の人も読める履歴ファイルがあっても、保存時に 600 に直す"""
        history = tmp_path / "history"
        history.write_text("show\n")
        history.chmod(0o644)
        setup_readline(history)

        saved_history[0]()

        assert stat.S_IMODE(history.stat().st_mode) == 0o600

    def test_loaded_on_start(self, tmp_path: Path, saved_history: list):
        """起動時に前回の履歴を読み込む"""
        history = tmp_path / "history"
        history.write_text("show\nrun\n")

        setup_readline(history)

        length = interactive.readline.get_current_history_length()
        assert [interactive.readline.get_history_item(i) for i in range(1, length + 1)][-2:] == ["show", "run"]

    def test_unreadable_or_unwritable_history_only_warns(self, tmp_path: Path, saved_history: list):
        """履歴ファイルが読めない・書けなくても、警告だけで対話式モードは使える"""
        history = tmp_path / "history"
        history.mkdir()  # フォルダなのでファイルとして読み書きできない
        warnings: list[str] = []
        sink = logger.add(lambda m: warnings.append(m.record["message"]), level="WARNING")
        try:
            setup_readline(history)
            saved_history[0]()
        finally:
            logger.remove(sink)

        assert any("Failed to read history file" in w for w in warnings)
        assert any("Failed to write history file" in w for w in warnings)

    def test_completer_reads_current_line(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, saved_history: list):
        """Tab を押したときの入力行から補完候補を出す（readline との接続）"""
        setup_readline(tmp_path / "history")
        monkeypatch.setattr(interactive.readline, "get_line_buffer", lambda: "set ty")
        monkeypatch.setattr(interactive.readline, "get_endidx", lambda: 6)

        completer = interactive.readline.get_completer()
        assert completer("ty", 0) == "type "
        assert completer("ty", 1) is None

    @pytest.mark.parametrize(
        ("doc", "binding"),
        [("GNU readline", "tab: complete"), ("libedit wrapper", "bind ^I rl_complete")],
        ids=["gnu-readline", "macos-libedit"],
    )
    def test_tab_binding_per_readline_type(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, saved_history: list, doc: str, binding: str,
    ):
        """GNU readline と macOS の libedit で、それぞれに合った方法で Tab キーを割り当てる"""
        bindings: list[str] = []
        monkeypatch.setattr(interactive.readline, "__doc__", doc)
        monkeypatch.setattr(interactive.readline, "parse_and_bind", bindings.append)

        setup_readline(tmp_path / "history")

        assert bindings == [binding]

    def test_without_readline(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        """readline が無い環境（Windows など）でも、履歴・補完なしで動く"""
        monkeypatch.setattr(interactive, "readline", None)
        setup_readline(tmp_path / "history")
        assert interactive._completer("s", 0) is None
        assert not (tmp_path / "history").exists()
