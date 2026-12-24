#!/usr/bin/env python3

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from loguru import logger
from PIL import Image, ImageOps
from tqdm import tqdm

from app.effects import apply_effects
from config.constants import (
    IMAGE_DEFAULTS,
    IMAGE_EXTENSIONS,
    VIDEO_DEFAULTS,
    VIDEO_EXTENSIONS,
    Config,
)


@dataclass
class ProcessResult:
    """処理したファイル数（成功・失敗の判定は app/runner.py の run() が行う）"""
    succeeded: int = 0
    failed:    int = 0

    @property
    def total(self) -> int:
        return self.succeeded + self.failed


# ----------------------------
# File Helpers
# ----------------------------
def _unique_output_path(output_dir: Path, stem: str, suffix: str = "") -> Path:
    """
    重複しない出力パスを生成する（suffix を省略するとディレクトリ名として使える）
    photo.jpg -> photo_processed.jpg
    重複時    -> photo_processed_001.jpg, _002 ...
    """
    candidate = output_dir / f"{stem}_processed{suffix}"
    index = 1
    while candidate.exists():
        candidate = output_dir / f"{stem}_processed_{index:03d}{suffix}"
        index += 1
    return candidate


def _collect_files(path: Path, extensions: list[str], exclude_dir: Path | None = None) -> list[Path]:
    """
    対象の拡張子のファイルを集める
    exclude_dir 配下は除外する（出力先が入力フォルダ内にあると、前回の結果を再処理してしまうため）
    """
    if path.is_file():
        return [path] if path.suffix.lower() in extensions else []
    # 比較のため両方を絶対パスにする（ファイルごとに resolve するとファイル数分のシステムコールになる）
    root = path.resolve()
    excluded = exclude_dir.resolve() if exclude_dir is not None else None
    return sorted(
        p for p in root.rglob("*")
        if p.suffix.lower() in extensions
        and not (excluded is not None and p.is_relative_to(excluded))
        and p.is_file()
    )


def _process_all(
    path: Path,
    output_dir: Path,
    settings: Config,
    extensions: list[str],
    process_one: Callable[[Path, Path, Config], Path],
    label: str,
) -> ProcessResult:
    """対象ファイルを集めて1件ずつ処理する（1件の失敗で全体を止めず、件数を返す）"""
    result = ProcessResult()
    files = _collect_files(path, extensions, exclude_dir=output_dir)

    for file in tqdm(files, desc=f"{label}s", unit="file", disable=not files):
        try:
            process_one(file, output_dir, settings)
            result.succeeded += 1
        except Exception:
            logger.exception(f"Failed to process {label.lower()}: {file}")
            result.failed += 1
    return result


# ----------------------------
# Image Processing
# ----------------------------
# 16bit グレースケール（医療・科学系の PNG/TIFF など）のモード
_HIGH_BIT_GRAY_MODES = frozenset({"I", "I;16", "I;16L", "I;16B", "I;16N"})
# 透明度（アルファ）を持つモード
_ALPHA_MODES = frozenset({"RGBA", "RGBa", "LA", "La", "PA"})
# 透明な部分を塗る色（学習データとして扱いやすいよう、常に RGB の3チャンネルで出力する）
_BACKGROUND_COLOR = (255, 255, 255)


def _has_transparency(img: Image.Image) -> bool:
    # パレット画像などは、モードではなく info["transparency"] で透明色を持つ
    return img.mode in _ALPHA_MODES or "transparency" in img.info


def _to_rgb(img: Image.Image) -> Image.Image:
    if _has_transparency(img):
        # convert("RGB") だと透明な部分に隠れていた色（多くは黒）が出てくるため、白い背景に重ねる
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (*_BACKGROUND_COLOR, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    if img.mode in _HIGH_BIT_GRAY_MODES:
        # convert("RGB") は 255 を超える値を 255 に切り捨てる（ほぼ真っ白になる）ため、
        # 0〜65535 を 0〜255 に縮めてから変換する
        gray = (np.asarray(img, dtype=np.uint32) // 257).clip(0, 255).astype(np.uint8)
        return Image.fromarray(gray).convert("RGB")
    return img.convert("RGB")


def process_image(input_path: Path, output_dir: Path, settings: Config) -> Path:
    # load_config() を通さずに呼ばれた場合（テストなど）でも動くよう、足りない項目をデフォルトで補う
    settings = {**IMAGE_DEFAULTS, **settings}
    with Image.open(input_path) as img:
        # スマホ写真などの EXIF 回転情報を反映してから処理する（見た目どおりの向きで crop するため）
        img = _to_rgb(ImageOps.exif_transpose(img))
        processed = apply_effects(img, settings)

        out_path = _unique_output_path(output_dir, input_path.stem, input_path.suffix)
        save_kwargs: dict[str, Any] = {}
        if out_path.suffix.lower() in (".jpg", ".jpeg"):
            save_kwargs["quality"] = settings["quality"]

        processed.save(out_path, **save_kwargs)

    logger.info(f"Saved: {out_path}")
    return out_path


def process_images(path: Path, output_dir: Path, settings: Config) -> ProcessResult:
    return _process_all(path, output_dir, settings, IMAGE_EXTENSIONS, process_image, "Image")


# ----------------------------
# Video Processing
# ----------------------------
def process_video(input_path: Path, output_dir: Path, settings: Config) -> Path:
    # load_config() を通さずに呼ばれた場合（テストなど）でも動くよう、足りない項目をデフォルトで補う
    settings = {**VIDEO_DEFAULTS, **settings}
    cap = cv2.VideoCapture(str(input_path))
    if not cap.isOpened():
        raise OSError(f"Cannot open video: {input_path}")

    # 動画から取得できない場合のみ設定値を使う
    fps = cap.get(cv2.CAP_PROP_FPS) or settings["fps"]
    # コンテナによってはフレーム数が取得できない(0)ため、その場合は総数なしで表示する
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or None
    codec = settings["codec"]
    preview = settings["preview"]
    save_video = settings["save_video"]
    save_image = settings["save_image"]

    # video.mp4 -> video_processed/{video_processed.mp4, frames/}
    # 前回の結果を上書きしないよう、既にある場合は video_processed_001/ ... にする
    # プレビューだけ（保存なし）のときは、空のフォルダを残さないよう作らない
    video_out_dir = _unique_output_path(output_dir, input_path.stem)
    frames_dir = video_out_dir / "frames"
    saves_output = save_video or save_image
    if saves_output:
        video_out_dir.mkdir(parents=True)
    if save_image:
        frames_dir.mkdir()

    writer: cv2.VideoWriter | None = None
    frames_read = 0  # 読み込めたフレーム数
    frame_index = 0  # 処理が終わったフレーム数（保存したファイル名の連番にも使う）
    progress = tqdm(total=total_frames, desc=input_path.name, unit="frame", leave=False)

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frames_read += 1

            # OpenCV(BGR) -> PIL(RGB) に変換してエフェクトを適用し、BGRへ戻す
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            processed_pil = apply_effects(Image.fromarray(rgb_frame), settings)
            processed_bgr = cv2.cvtColor(np.asarray(processed_pil), cv2.COLOR_RGB2BGR)

            if save_video and writer is None:
                height, width = processed_bgr.shape[:2]
                video_path = video_out_dir / f"{input_path.stem}_processed.mp4"
                writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*codec), fps, (width, height))
                # 未対応のコーデックだと例外にならず、何も書き込まれないため明示的に確認する
                if not writer.isOpened():
                    raise OSError(f"Cannot create video writer (codec: {codec}): {video_path}")

            if writer is not None:
                writer.write(processed_bgr)

            if save_image:
                frame_path = frames_dir / f"frame_{frame_index:06d}.jpg"
                # imwrite は失敗しても例外にならず False を返すだけなので、明示的に確認する
                if not cv2.imwrite(str(frame_path), processed_bgr):
                    raise OSError(f"Cannot write frame image: {frame_path}")

            if preview:
                cv2.imshow("cv-tool preview", processed_bgr)
                # 'q'キーで途中終了できるようにする
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    logger.info("Preview interrupted by user")
                    break

            frame_index += 1
            progress.update(1)
    except BaseException:
        # 1フレームも保存できずに失敗した場合は、このとき作った空のフォルダを残さない
        if saves_output and frame_index == 0:
            shutil.rmtree(video_out_dir, ignore_errors=True)
        raise
    finally:
        progress.close()
        cap.release()
        if writer is not None:
            writer.release()
        if preview:
            cv2.destroyAllWindows()

    # 開けても1フレームも読めない（壊れた）動画を「成功」にしない
    if frames_read == 0:
        if saves_output:
            shutil.rmtree(video_out_dir, ignore_errors=True)
        raise OSError(f"No frames could be read: {input_path}")

    if saves_output:
        logger.info(f"Saved: {video_out_dir} ({frame_index} frames)")
    else:
        logger.info(f"Previewed: {input_path} ({frame_index} frames)")
    return video_out_dir


def process_videos(path: Path, output_dir: Path, settings: Config) -> ProcessResult:
    return _process_all(path, output_dir, settings, VIDEO_EXTENSIONS, process_video, "Video")


# ----------------------------
# Entry Point
# ----------------------------
def process_files(path: Path, data_type: str, config: Config, output_dir: Path) -> ProcessResult:
    """
    データタイプに応じて、画像または動画の処理に振り分ける

    Args:
        path:       入力パス（ファイルまたはフォルダ）
        data_type:  'image' または 'video'
        config:     load_config() で読み込んだ設定
        output_dir: 出力先フォルダ（作成済みであること）
    Returns:
        成功・失敗したファイル数
    """
    if data_type == "image":
        return process_images(path, output_dir, config.get("image_settings", {}))
    elif data_type == "video":
        return process_videos(path, output_dir, config.get("video_settings", {}))
    else:
        raise ValueError(f"Unknown data type: {data_type}")
