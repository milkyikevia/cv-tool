#!/usr/bin/env python3
"""画像・動画の処理（ファイル集め・保存・出力名・形式）"""

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.processor import _collect_files, _unique_output_path, process_files, process_video
from test.conftest import SETTINGS, read_frames, write_video

EXIF_ORIENTATION = 0x0112


def _palette_with_transparent_color() -> Image.Image:
    """パレット番号 0 を透明色にした画像（GIF 由来の PNG などによくある形）"""
    img = Image.new("P", (8, 8), 0)
    img.putpalette([0, 0, 0, 0, 255, 0])
    img.info["transparency"] = 0
    return img
IMAGE_EXTS = [".jpg", ".jpeg", ".png"]


class TestOutputNaming:
    """出力ファイル名"""

    def test_numbers_duplicates(self, tmp_path: Path):
        """同じ名前があれば _001, _002 … と番号を付け、前の結果を上書きしない"""
        first = _unique_output_path(tmp_path, "photo", ".jpg")
        assert first.name == "photo_processed.jpg"
        first.touch()
        second = _unique_output_path(tmp_path, "photo", ".jpg")
        assert second.name == "photo_processed_001.jpg"
        second.touch()
        assert _unique_output_path(tmp_path, "photo", ".jpg").name == "photo_processed_002.jpg"

    def test_same_name_in_subfolders(self, tmp_path: Path, split_image: Image.Image, out_dir: Path):
        """別のサブフォルダに同じ名前のファイルがあっても、出力は上書きされずに両方残る"""
        src = tmp_path / "in"
        (src / "day1").mkdir(parents=True)
        (src / "day2").mkdir()
        split_image.save(src / "day1" / "a.jpg")
        split_image.save(src / "day2" / "a.jpg")

        result = process_files(src, "image", SETTINGS, out_dir)

        assert result.succeeded == 2
        assert sorted(p.name for p in out_dir.iterdir()) == ["a_processed.jpg", "a_processed_001.jpg"]


class TestFileCollection:
    """処理するファイルの集め方"""

    def test_filters_by_extension_and_recurses(self, tmp_path: Path):
        """サブフォルダの中も含めて、対象の拡張子のファイルだけを集める（大文字の拡張子も対象）"""
        (tmp_path / "sub").mkdir()
        for name in ["a.JPG", "b.png", "sub/c.jpeg", "note.txt"]:
            (tmp_path / name).touch()
        found = [p.relative_to(tmp_path).as_posix() for p in _collect_files(tmp_path, IMAGE_EXTS)]
        assert found == ["a.JPG", "b.png", "sub/c.jpeg"]

    def test_skips_folders_named_like_images(self, tmp_path: Path):
        """「photos.jpg」のような名前のフォルダは、画像として扱わない"""
        (tmp_path / "photos.jpg").mkdir()
        (tmp_path / "photos.jpg" / "a.png").touch()
        assert [p.name for p in _collect_files(tmp_path, IMAGE_EXTS)] == ["a.png"]

    def test_single_file_with_other_extension(self, tmp_path: Path):
        """対象外の拡張子のファイルを直接指定したら、何も処理しない"""
        f = tmp_path / "a.txt"
        f.touch()
        assert _collect_files(f, IMAGE_EXTS) == []

    def test_excludes_output_dir(self, tmp_path: Path):
        """出力フォルダの中のファイルは集めない"""
        (tmp_path / "out").mkdir()
        (tmp_path / "a.jpg").touch()
        (tmp_path / "out" / "a_processed.jpg").touch()
        assert _collect_files(tmp_path, IMAGE_EXTS, exclude_dir=tmp_path / "out") == [tmp_path / "a.jpg"]

    def test_rerun_with_output_inside_input(self, tmp_path: Path, split_image: Image.Image):
        """出力フォルダが入力フォルダの中にあっても、2回目の実行で前回の結果を処理し直さない"""
        split_image.save(tmp_path / "a.jpg")
        out = tmp_path / "out"
        out.mkdir()

        process_files(tmp_path, "image", SETTINGS, out)
        process_files(tmp_path, "image", SETTINGS, out)

        assert sorted(p.name for p in out.iterdir()) == ["a_processed.jpg", "a_processed_001.jpg"]

    def test_japanese_and_space_in_path(self, tmp_path: Path, split_image: Image.Image, sample_video: Path):
        """日本語や空白を含むフォルダ名・ファイル名でも、画像・動画とも処理できる"""
        src = tmp_path / "入力 フォルダ"
        src.mkdir()
        split_image.save(src / "写真 1.jpg")
        video = src / "動画 1.mp4"
        sample_video.rename(video)
        out = tmp_path / "出力 先"
        out.mkdir()

        assert process_files(src, "image", SETTINGS, out).succeeded == 1
        assert process_files(video, "video", SETTINGS, out).succeeded == 1
        assert (out / "写真 1_processed.jpg").exists()
        assert (out / "動画 1_processed" / "動画 1_processed.mp4").exists()

    def test_no_matching_files(self, tmp_path: Path):
        """対象のファイルが1つも無ければ、件数 0 を返す（エラー扱いは実行側で判断）"""
        (tmp_path / "note.txt").touch()
        assert process_files(tmp_path, "image", SETTINGS, tmp_path).total == 0
        assert process_files(tmp_path, "video", SETTINGS, tmp_path).total == 0

    def test_unknown_type(self, tmp_path: Path):
        """image / video 以外のタイプはエラー"""
        with pytest.raises(ValueError, match="Unknown data type"):
            process_files(tmp_path, "audio", {}, tmp_path)


class TestImageProcessing:
    """画像の処理"""

    def test_directory(self, tmp_path: Path, split_image: Image.Image, out_dir: Path):
        """フォルダを指定すると、中の画像がすべて加工されて *_processed.<元の拡張子> で保存される"""
        src = tmp_path / "in"
        src.mkdir()
        split_image.save(src / "a.jpg")
        split_image.save(src / "b.png")

        process_files(src, "image", SETTINGS, out_dir)

        assert sorted(p.name for p in out_dir.iterdir()) == ["a_processed.jpg", "b_processed.png"]
        with Image.open(out_dir / "a_processed.jpg") as img:
            assert img.size == (40, 20)

    def test_applies_exif_orientation(self, tmp_path: Path, split_image: Image.Image, out_dir: Path):
        """スマホ写真の向き情報（EXIF）を反映し、見た目どおりの向きで処理する"""
        src = tmp_path / "phone.jpg"
        exif = Image.Exif()
        exif[EXIF_ORIENTATION] = 6  # 時計回りに 90° 回転して表示する写真
        split_image.save(src, exif=exif)

        process_files(src, "image", {"image_settings": {}}, out_dir)

        with Image.open(out_dir / "phone_processed.jpg") as img:
            assert img.size == (100, 200)

    def test_jpeg_quality_is_used(self, tmp_path: Path):
        """設定の quality が JPEG の保存に使われる（低いほどファイルが小さい）"""
        rng = np.random.default_rng(0)
        src = tmp_path / "noise.jpg"
        Image.fromarray(rng.integers(0, 255, (200, 200, 3), dtype=np.uint8)).save(src, quality=100)

        sizes = {}
        for quality in (10, 95):
            out = tmp_path / f"q{quality}"
            out.mkdir()
            process_files(src, "image", {"image_settings": {"quality": quality}}, out)
            sizes[quality] = (out / "noise_processed.jpg").stat().st_size
        assert sizes[10] < sizes[95]

    @pytest.mark.parametrize(
        ("mode", "make", "ext", "expected"),
        [
            ("RGBA", lambda: Image.new("RGBA", (8, 8), (255, 0, 0, 255)), ".png", (255, 0, 0)),
            ("L", lambda: Image.new("L", (8, 8), 128), ".png", (128, 128, 128)),
            ("P", lambda: Image.new("RGB", (8, 8), (0, 255, 0)).convert("P"), ".png", (0, 255, 0)),
            ("CMYK", lambda: Image.new("CMYK", (8, 8), (0, 255, 0, 0)), ".tiff", (255, 0, 255)),
            ("I;16", lambda: Image.fromarray(np.full((8, 8), 40000, np.uint16)), ".png", (155, 155, 155)),
        ],
        ids=["rgba-opaque", "grayscale", "palette", "cmyk", "16bit-gray"],
    )
    def test_color_modes_become_rgb(self, tmp_path: Path, out_dir: Path, mode, make, ext, expected):
        """透過付き（不透明部分）・白黒・パレット・CMYK・16bit の画像も、色を保ったまま RGB で保存される（16bit は真っ白にならない）"""
        src = tmp_path / f"img{ext}"
        img = make()
        assert img.mode == mode
        img.save(src)

        assert process_files(src, "image", {"image_settings": {}}, out_dir).succeeded == 1

        with Image.open(out_dir / f"img_processed{ext}") as result:
            assert result.mode == "RGB"
            assert result.getpixel((0, 0)) == expected

    @pytest.mark.parametrize(
        ("make", "ext"),
        [
            (lambda: Image.new("RGBA", (8, 8), (0, 0, 0, 0)), ".png"),
            (lambda: Image.new("RGBA", (8, 8), (0, 0, 0, 0)), ".webp"),
            (lambda: Image.new("LA", (8, 8), (0, 0)), ".png"),
            (lambda: _palette_with_transparent_color(), ".png"),
        ],
        ids=["rgba-png", "rgba-webp", "gray-with-alpha", "palette-transparent-color"],
    )
    def test_transparent_areas_become_white(self, tmp_path: Path, out_dir: Path, make, ext):
        """透明な部分は白で塗られる（隠れていた色や黒が出てこない）。透過 PNG・WebP・パレットの透明色のどれでも同じ"""
        src = tmp_path / f"clear{ext}"
        make().save(src)

        process_files(src, "image", {"image_settings": {}}, out_dir)

        with Image.open(out_dir / f"clear_processed{ext}") as result:
            assert result.mode == "RGB"
            assert result.getpixel((0, 0)) == (255, 255, 255)

    def test_semi_transparent_is_blended_with_white(self, tmp_path: Path, out_dir: Path):
        """半透明の部分は白と混ざった色になる（半透明の赤 → 薄い赤）"""
        src = tmp_path / "half.png"
        Image.new("RGBA", (8, 8), (255, 0, 0, 128)).save(src)

        process_files(src, "image", {"image_settings": {}}, out_dir)

        with Image.open(out_dir / "half_processed.png") as result:
            r, g, b = result.getpixel((0, 0))
            assert r == 255 and 120 <= g <= 135 and g == b

    def test_transparency_is_filled_before_effects(self, tmp_path: Path, out_dir: Path):
        """白で塗ってから加工するので、明るさを下げると背景だった部分も同じように暗くなる"""
        src = tmp_path / "clear.png"
        Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(src)

        process_files(src, "image", {"image_settings": {"brightness": {"factor": 0.5}}}, out_dir)

        with Image.open(out_dir / "clear_processed.png") as result:
            assert result.getpixel((0, 0)) == (127, 127, 127)

    def test_broken_file_is_skipped(self, tmp_path: Path, split_image: Image.Image, out_dir: Path):
        """読めないファイルがあっても、残りの画像は処理され、成功・失敗の件数が返る"""
        src = tmp_path / "in"
        src.mkdir()
        (src / "broken.jpg").write_bytes(b"not an image")
        split_image.save(src / "ok.jpg")

        result = process_files(src, "image", SETTINGS, out_dir)

        assert [p.name for p in out_dir.iterdir()] == ["ok_processed.jpg"]
        assert (result.succeeded, result.failed) == (1, 1)


class TestVideoProcessing:
    """動画の処理"""

    def test_saves_video_and_frames(self, out_dir: Path, sample_video: Path):
        """加工済みの動画とフレーム画像が <名前>_processed/ に保存され、フレーム数と fps が元と同じ"""
        process_files(sample_video, "video", SETTINGS, out_dir)

        video_dir = out_dir / "clip_processed"
        cap = cv2.VideoCapture(str(video_dir / "clip_processed.mp4"))
        try:
            assert cap.isOpened()
            assert int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) == 160
            assert int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 120
            assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 12
            assert cap.get(cv2.CAP_PROP_FPS) == pytest.approx(10)
        finally:
            cap.release()
        assert len(list((video_dir / "frames").glob("frame_*.jpg"))) == 12

    def test_effects_are_applied_to_every_frame(self, out_dir: Path, sample_video: Path):
        """回転・反転などの加工が、動画の全フレームに同じように反映される"""
        settings = {"save_video": True, "save_image": False, "flip": {"options": "horizontally"}, "rotate": {"angle": 2}}

        process_video(sample_video, out_dir, settings)

        frames = read_frames(out_dir / "clip_processed" / "clip_processed.mp4")
        assert len(frames) == 12
        for frame in frames:
            # 180°回転 + 左右反転 = 上下反転のみ → 左は赤のまま（BGR なので R は index 2）
            b, g, r = (int(v) for v in frame[120, 40])
            assert r > 200 and b < 60

    def test_does_not_overwrite_previous_result(self, out_dir: Path, sample_video: Path):
        """同じ動画を2回処理すると、2回目は clip_processed_001/ に保存される"""
        process_files(sample_video, "video", SETTINGS, out_dir)
        process_files(sample_video, "video", SETTINGS, out_dir)

        assert sorted(p.name for p in out_dir.iterdir()) == ["clip_processed", "clip_processed_001"]
        assert (out_dir / "clip_processed_001" / "clip_processed.mp4").exists()

    def test_frames_only(self, out_dir: Path, sample_video: Path):
        """save_video: false なら、動画は作らずにフレーム画像だけを保存する"""
        settings = {"video_settings": {**SETTINGS["video_settings"], "save_video": False}}

        process_files(sample_video, "video", settings, out_dir)

        video_dir = out_dir / "clip_processed"
        assert not (video_dir / "clip_processed.mp4").exists()
        assert len(list((video_dir / "frames").iterdir())) == 12

    def test_unusable_codec(self, out_dir: Path, sample_video: Path):
        """書き出せないコーデックなら、空の動画のまま「成功」にせずエラーにし、空のフォルダも残さない"""
        settings = {**SETTINGS["video_settings"], "codec": "zzzz", "save_image": False}
        with pytest.raises(OSError, match="Cannot create video writer"):
            process_video(sample_video, out_dir, settings)
        assert list(out_dir.iterdir()) == []

    def test_frame_image_write_failure(self, out_dir: Path, sample_video: Path, monkeypatch: pytest.MonkeyPatch):
        """フレーム画像を保存できなければ（ディスクがいっぱいなど）、黙って続けずにエラーにし、空のフォルダも残さない"""
        monkeypatch.setattr(cv2, "imwrite", lambda *_: False)  # OpenCV は失敗しても False を返すだけ
        with pytest.raises(OSError, match="Cannot write frame image"):
            process_video(sample_video, out_dir, {"save_video": False, "save_image": True})
        assert list(out_dir.iterdir()) == []

    def test_partial_result_is_kept(self, out_dir: Path, sample_video: Path, monkeypatch: pytest.MonkeyPatch):
        """途中まで保存してから失敗した場合は、保存できた分を消さずに残す"""
        calls = {"n": 0}
        real_imwrite = cv2.imwrite

        def fail_on_third(path, img):
            calls["n"] += 1
            return calls["n"] < 3 and real_imwrite(path, img)
        monkeypatch.setattr(cv2, "imwrite", fail_on_third)

        with pytest.raises(OSError, match="Cannot write frame image"):
            process_video(sample_video, out_dir, {"save_video": False, "save_image": True})
        assert len(list((out_dir / "clip_processed" / "frames").iterdir())) == 2

    def test_no_readable_frames(self, out_dir: Path, sample_video: Path, monkeypatch: pytest.MonkeyPatch):
        """開けても1フレームも読めない（壊れた）動画は、「成功」にせずエラーにし、空のフォルダも残さない"""
        class EmptyCapture:
            def __init__(self, *_): pass
            def isOpened(self): return True
            def get(self, *_): return 0
            def read(self): return False, None
            def release(self): pass
        monkeypatch.setattr(cv2, "VideoCapture", EmptyCapture)

        with pytest.raises(OSError, match="No frames could be read"):
            process_video(sample_video, out_dir, SETTINGS["video_settings"])
        assert list(out_dir.iterdir()) == []

    def test_unreadable_file(self, tmp_path: Path):
        """動画として読めないファイルはエラー"""
        src = tmp_path / "broken.mp4"
        src.write_bytes(b"not a video")
        with pytest.raises(OSError, match="Cannot open video"):
            process_video(src, tmp_path, SETTINGS["video_settings"])

    def test_unreadable_file_is_skipped(self, out_dir: Path, sample_video: Path):
        """読めない動画があっても、残りの動画は処理され、成功・失敗の件数が返る"""
        (sample_video.parent / "broken.mp4").write_bytes(b"not a video")

        result = process_files(sample_video.parent, "video", SETTINGS, out_dir)

        assert [p.name for p in out_dir.iterdir()] == ["clip_processed"]
        assert (result.succeeded, result.failed) == (1, 1)


class TestVideoPreview:
    """動画のプレビュー表示（画面には出さず、OpenCV の表示関数を差し替えて確認）"""

    @pytest.fixture
    def fake_window(self, monkeypatch: pytest.MonkeyPatch):
        calls = {"shown": 0, "destroyed": 0, "key": -1}
        monkeypatch.setattr(cv2, "imshow", lambda *_: calls.__setitem__("shown", calls["shown"] + 1))
        monkeypatch.setattr(cv2, "waitKey", lambda *_: calls["key"])
        monkeypatch.setattr(cv2, "destroyAllWindows", lambda: calls.__setitem__("destroyed", calls["destroyed"] + 1))
        return calls

    def test_shows_every_frame(self, out_dir: Path, sample_video: Path, fake_window: dict):
        """preview: true なら全フレームを表示し、最後にウィンドウを閉じる"""
        process_video(sample_video, out_dir, {"preview": True, "save_video": False})
        assert fake_window["shown"] == 12
        assert fake_window["destroyed"] == 1

    def test_preview_only_leaves_no_folder(self, out_dir: Path, sample_video: Path, fake_window: dict):
        """プレビューだけ（保存なし）のときは、出力フォルダを作らない（空のフォルダが残らない）"""
        process_video(sample_video, out_dir, {"preview": True, "save_video": False, "save_image": False})
        assert list(out_dir.iterdir()) == []

    def test_q_key_stops_early(self, out_dir: Path, sample_video: Path, fake_window: dict):
        """プレビュー中に q キーを押すと、そこで処理を止める（それまでの結果は保存される）"""
        fake_window["key"] = ord("q")
        process_video(sample_video, out_dir, {"preview": True, "save_image": True})
        assert fake_window["shown"] == 1
        assert len(read_frames(out_dir / "clip_processed" / "clip_processed.mp4")) == 1
        assert fake_window["destroyed"] == 1


class TestSupportedFormats:
    """Issue #1 の対応フォーマット"""

    @pytest.mark.parametrize("ext", [".jpg", ".jpeg", ".webp", ".bmp", ".png", ".tiff"])
    def test_images(self, tmp_path: Path, split_image: Image.Image, out_dir: Path, ext: str):
        """jpg / jpeg / webp / bmp / png（+ tiff）の画像を処理でき、同じ形式で保存される"""
        src = tmp_path / f"photo{ext}"
        split_image.save(src)

        process_files(src, "image", SETTINGS, out_dir)

        with Image.open(out_dir / f"photo_processed{ext}") as img:
            assert img.size == (40, 20)

    @pytest.mark.parametrize(
        ("ext", "codec"),
        [(".mp4", "mp4v"), (".avi", "MJPG"), (".mov", "mp4v"), (".mkv", "XVID"), (".wmv", "WMV2")],
    )
    def test_videos(self, tmp_path: Path, out_dir: Path, ext: str, codec: str):
        """mp4 / avi / mov / mkv / wmv の動画を処理できる（出力は mp4 とフレーム画像）"""
        src = write_video(tmp_path / "in" / f"clip{ext}", codec=codec)

        process_files(src, "video", SETTINGS, out_dir)

        assert len(list((out_dir / "clip_processed" / "frames").glob("*.jpg"))) == 12
        assert (out_dir / "clip_processed" / "clip_processed.mp4").exists()
