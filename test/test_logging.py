#!/usr/bin/env python3
"""ログ（画面とログファイルへの出力）"""

from pathlib import Path

import pytest
from loguru import logger

from utils.log import setup_logging


@pytest.fixture(autouse=True)
def _reset_logger():
    yield
    logger.remove()


class TestLogging:
    """ログの出力先とレベル"""

    def test_file_gets_debug_messages(self, tmp_path: Path):
        """ログフォルダが作られ、ファイルには DEBUG（詳細）まで残る"""
        log_dir = tmp_path / "logs"
        setup_logging(log_dir=log_dir, console_level="INFO", file_level="DEBUG")

        logger.debug("debug only in file")
        logger.complete()

        files = list(log_dir.glob("debug_*.log"))
        assert len(files) == 1
        assert "debug only in file" in files[0].read_text(encoding="utf-8")

    def test_console_respects_level(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        """画面には指定したレベル（INFO）以上だけが出て、DEBUG は出ない"""
        setup_logging(log_dir=tmp_path, console_level="INFO", file_level="DEBUG")

        logger.debug("hidden")
        logger.info("visible")

        err = capsys.readouterr().err
        assert "visible" in err
        assert "hidden" not in err

    def test_setup_twice_does_not_duplicate(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        """設定を2回呼んでも、同じメッセージが2回表示されない"""
        setup_logging(log_dir=tmp_path)
        setup_logging(log_dir=tmp_path)

        logger.info("once")

        assert capsys.readouterr().err.count("once") == 1
