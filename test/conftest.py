#!/usr/bin/env python3
"""
テスト共通のデータと設定

テストシナリオの一覧は、各テストの docstring から作られる:
    PYTHONPATH=. python -m pytest test/ --scenarios   （または make scenarios）
"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

# ----------------------------
# Test Data
# ----------------------------
# 処理系のテストで使う最小の設定（サイズが分かりやすいよう resize のみ）
SETTINGS = {
    "image_settings": {"resize": {"output_size": [40, 20]}, "quality": 90},
    "video_settings": {
        "resize": {"output_size": [160, 120]},
        "preview": False,
        "save_video": True,
        "save_image": True,
    },
}


def write_video(path: Path, codec: str = "mp4v", frames: int = 12, fps: int = 10) -> Path:
    """320x240 のテスト動画を書き出す（左半分が赤・右半分が青）"""
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, (320, 240))
    assert writer.isOpened(), f"test setup: cannot write {path.suffix} with {codec}"
    frame = np.zeros((240, 320, 3), np.uint8)
    frame[:, :160] = (0, 0, 255)  # OpenCV は BGR なので赤
    frame[:, 160:] = (255, 0, 0)  # 青
    for _ in range(frames):
        writer.write(frame)
    writer.release()
    return path


def read_frames(path: Path) -> list[np.ndarray]:
    """動画の全フレームを BGR の配列で読み出す"""
    cap = cv2.VideoCapture(str(path))
    frames = []
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                return frames
            frames.append(frame)
    finally:
        cap.release()


@pytest.fixture
def split_image() -> Image.Image:
    """左半分が赤・右半分が青の 200x100 画像"""
    a = np.zeros((100, 200, 3), np.uint8)
    a[:, :100] = (255, 0, 0)
    a[:, 100:] = (0, 0, 255)
    return Image.fromarray(a)


@pytest.fixture
def sample_video(tmp_path: Path) -> Path:
    """tmp_path/in/clip.mp4（320x240, 10fps, 12フレーム）"""
    return write_video(tmp_path / "in" / "clip.mp4")


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    """空の出力フォルダ tmp_path/out"""
    path = tmp_path / "out"
    path.mkdir()
    return path


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    """テスト画像(200x100)に合わせた最小の設定ファイル"""
    path = tmp_path / "config.yaml"
    path.write_text("image_settings:\n  resize:\n    output_size: [40, 20]\n", encoding="utf-8")
    return path


@pytest.fixture
def input_image(tmp_path: Path, split_image: Image.Image) -> Path:
    """tmp_path/in/photo.jpg"""
    path = tmp_path / "in" / "photo.jpg"
    path.parent.mkdir(exist_ok=True)
    split_image.save(path)
    return path


@pytest.fixture
def broken_image(tmp_path: Path) -> Path:
    """tmp_path/in/broken.jpg（画像として読めないファイル）"""
    path = tmp_path / "in" / "broken.jpg"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"not an image")
    return path


# ----------------------------
# Scenario Listing (--scenarios)
# ----------------------------
def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--scenarios", action="store_true",
        help="テストを実行せず、テストシナリオ（各テストの docstring）の一覧を表示する",
    )


def _summary(obj: object, fallback: str) -> str:
    doc = (getattr(obj, "__doc__", None) or "").strip()
    return doc.splitlines()[0] if doc else fallback


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--scenarios"):
        return

    write = config.pluginmanager.get_plugin("terminalreporter").write_line
    # パラメータ違いのテストは1行にまとめる
    grouped: dict[tuple, list[str]] = {}
    for item in items:
        key = (item.module, item.cls, item.function)
        params = grouped.setdefault(key, [])
        if hasattr(item, "callspec"):
            params.append(item.callspec.id)

    current_module = current_class = None
    total = 0
    for (module, cls, function), params in grouped.items():
        if module is not current_module:
            write("")
            write(f"■ {_summary(module, module.__name__)}  ({Path(module.__file__).name})")
            current_module, current_class = module, None
        if cls is not None and cls is not current_class:
            write(f"  ▶ {_summary(cls, cls.__name__)}")
            current_class = cls
        suffix = f"  [{', '.join(params)}]" if params else ""
        write(f"    - {_summary(function, function.__name__)}{suffix}")
        total += 1

    write("")
    write(f"{total} scenarios ({len(items)} test cases)")
    items.clear()  # 一覧の表示だけで、テストは実行しない


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # --scenarios ではテストを実行しないため、「テストが無い」終了コード(5)を成功扱いにする
    if session.config.getoption("--scenarios") and exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK
