#!/usr/bin/env python3

import argparse
import atexit
import glob
import os
from pathlib import Path

from loguru import logger

from app.runner import RunOptions, normalize_type, run
from config.constants import TYPE_ALIASES

try:
    import readline
except ImportError:  # Windows など readline が無い環境
    readline = None  # type: ignore[assignment]

HISTORY_FILE: Path = Path.home() / ".cv_tool_history"
HISTORY_LENGTH: int = 1000

# コマンド定義（ヘルプ表示・Tab 補完・コマンド処理で共通）
COMMANDS:     tuple[str, ...] = ("set", "show", "run", "help", "exit")
SET_OPTIONS:  tuple[str, ...] = ("type", "path", "config", "output")
PATH_OPTIONS: frozenset[str]  = frozenset({"path", "config", "output"})
TYPE_VALUES:  tuple[str, ...] = tuple(TYPE_ALIASES)


# ----------------------------
# Commands
# ----------------------------
def handle_help() -> None:
    print("コマンド:")
    print(f"  set type <{'|'.join(TYPE_VALUES)}>")
    for option in SET_OPTIONS:
        if option in PATH_OPTIONS:
            print(f"  set {option} <path>")
    print("  show / run / exit")
    print("  (↑↓キーで履歴、Tabキーで補完)")


def handle_set(parts: list[str], state: RunOptions) -> None:
    if len(parts) < 3:
        print("使用法: set <option> <value>")
        return

    option = parts[1].lower()
    value  = " ".join(parts[2:])

    if option == "type":
        try:
            state.type = normalize_type(value)
            print(f"type → {state.type}")
        except argparse.ArgumentTypeError as e:
            print(e)

    elif option in ("path", "config"):
        p = Path(value)
        if not p.exists():
            print(f"存在しません: {p}")
            return
        setattr(state, option, p)
        print(f"{option} → {p}")

    elif option == "output":
        state.output = Path(value)
        print(f"output → {state.output}")

    else:
        print(f"不明なオプション: {option}")


def handle_show(state: RunOptions) -> None:
    for option in SET_OPTIONS:
        print(f"  {option:<7}: {getattr(state, option)}")


def handle_run(state: RunOptions) -> None:
    try:
        run(state)
    except Exception as e:
        logger.error(f"実行に失敗しました: {e}")
        # 画面には要点だけ出し、詳細なトレースバックはログファイル(DEBUG)にのみ残す
        logger.opt(exception=e).debug("Run failure details")


def interactive_main() -> None:
    setup_readline()
    logger.info("インタラクティブモード開始 ('help' でコマンド一覧)")
    state = RunOptions()

    while True:
        try:
            command = input(f"cv-tool({state.type})> ").strip()
            if not command:
                continue

            parts = command.split()
            cmd   = parts[0].lower()

            if   cmd == "exit": logger.info("終了します"); break
            elif cmd == "help": handle_help()
            elif cmd == "set":  handle_set(parts, state)
            elif cmd == "show": handle_show(state)
            elif cmd == "run":  handle_run(state)
            else:               print(f"不明なコマンド: {cmd}")

        except (KeyboardInterrupt, EOFError):
            # EOFError: Ctrl+D や入力の終わり。捕まえないと下の except で無限ループになる
            logger.info("中断されました")
            break
        except Exception as e:
            logger.error(f"エラー: {e}")


# ----------------------------
# Completion
# ----------------------------
def _complete_path(text: str) -> list[str]:
    """入力途中のパスを補完する（ディレクトリには末尾に / を付ける）"""
    expanded = os.path.expanduser(text)
    matches = []
    # ファイル名に [ ] * ? が含まれても正しく補完できるよう、入力部分はエスケープする
    for candidate in sorted(glob.glob(glob.escape(expanded) + "*")):
        if os.path.isdir(candidate):
            candidate += os.sep
        # '~' で入力された場合は表示も '~' のままにする
        if text.startswith("~"):
            candidate = "~" + candidate[len(os.path.expanduser("~")):]
        matches.append(candidate)
    return matches


def get_completions(line: str, text: str) -> list[str]:
    """
    カーソル位置までの入力行から補完候補を返す

    Args:
        line: カーソルより前の入力全体（例: "set pa"）
        text: 補完対象の単語（例: "pa"）
    """
    parts = line.split()
    # 末尾が空白なら次の単語を入力中とみなす
    if not line or line.endswith(" "):
        parts.append("")

    if len(parts) == 1:
        return [c + " " for c in COMMANDS if c.startswith(text)]

    if parts[0] != "set":
        return []

    if len(parts) == 2:
        return [o + " " for o in SET_OPTIONS if o.startswith(text)]

    option = parts[1]
    if len(parts) == 3 and option == "type":
        return [v for v in TYPE_VALUES if v.startswith(text)]
    if len(parts) == 3 and option in PATH_OPTIONS:
        return _complete_path(text)
    return []


def _completer(text: str, state: int) -> str | None:
    if readline is None:
        return None
    line = readline.get_line_buffer()[: readline.get_endidx()]
    matches = get_completions(line, text)
    return matches[state] if state < len(matches) else None


# ----------------------------
# readline Setup
# ----------------------------
def setup_readline(history_file: Path = HISTORY_FILE) -> None:
    """コマンド履歴（↑↓キー・次回起動時も保持）と Tab 補完を有効化する"""
    if readline is None:
        logger.debug("readline is not available; history/completion disabled")
        return

    # パスを1単語として補完できるよう、区切り文字は空白のみにする
    readline.set_completer_delims(" \t\n")
    readline.set_completer(_completer)
    # macOS 標準 Python の libedit と GNU readline で設定方法が異なる
    if "libedit" in (readline.__doc__ or ""):
        readline.parse_and_bind("bind ^I rl_complete")
    else:
        readline.parse_and_bind("tab: complete")

    try:
        readline.read_history_file(history_file)
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning(f"Failed to read history file: {e}")
    readline.set_history_length(HISTORY_LENGTH)

    def _save_history() -> None:
        try:
            # 入力したパスが他のユーザーから読めないよう、最初から本人のみ読み書き可で作る
            history_file.touch(mode=0o600, exist_ok=True)
            history_file.chmod(0o600)
            readline.write_history_file(history_file)
        except OSError as e:
            logger.warning(f"Failed to write history file: {e}")

    atexit.register(_save_history)
