#!/usr/bin/env python3
"""Deterministic utilities for the automate-commerce-video-editing skill."""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Iterable, Sequence


SCHEMA_VERSION = "1.0"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
KNOWN_JIANYING_APPS = (
    Path("/Applications/JianyingPro.app"),
    Path("/Applications/剪映专业版.app"),
    Path("/Applications/CapCut.app"),
)


class WorkflowError(RuntimeError):
    pass


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkflowError(f"无法读取 JSON：{path}: {exc}") from exc
    if not isinstance(value, dict):
        raise WorkflowError(f"JSON 顶层必须是对象：{path}")
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False, prefix=f".{path.name}."
    ) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(path)


def run_process(
    command: Sequence[str], *, capture: bool = False, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        [str(item) for item in command],
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace")[-3000:]
        raise WorkflowError(f"命令执行失败（{result.returncode}）：{' '.join(command[:4])}\n{stderr}")
    return result


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise WorkflowError(f"缺少必需工具：{name}")
    return path


def as_relative(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path.resolve())


def resolve_job_path(recipe_path: Path, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (recipe_path.parent / path).resolve()


def parse_fraction(value: str | int | float | None) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value)
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        try:
            return float(numerator) / float(denominator) if float(denominator) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def probe_media(path: Path) -> dict[str, Any]:
    require_tool("ffprobe")
    result = run_process(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture=True,
    )
    data = json.loads(result.stdout.decode("utf-8"))
    streams = data.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    format_data = data.get("format", {})
    duration = parse_fraction(format_data.get("duration"))
    if duration <= 0 and video:
        duration = parse_fraction(video.get("duration"))
    return {
        "duration": round(duration, 6),
        "width": int(video.get("width", 0)) if video else 0,
        "height": int(video.get("height", 0)) if video else 0,
        "fps": parse_fraction(video.get("avg_frame_rate")) if video else 0.0,
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
    }


def format_seconds(value: float) -> str:
    return f"{max(0.0, value):.6f}"


def ensure_source_file(path: Path, allowed: set[str], label: str) -> Path:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise WorkflowError(f"{label}不存在：{path}")
    if path.suffix.lower() not in allowed:
        raise WorkflowError(f"{label}格式不支持：{path.suffix}")
    return path


def cmd_env_check(args: argparse.Namespace) -> int:
    modules = {
        name: importlib.util.find_spec(name) is not None
        for name in ("cv2", "numpy", "PIL", "pyJianYingDraft")
    }
    python_version = platform.python_version()
    python_tuple = sys.version_info[:2]
    apps = [str(path) for path in KNOWN_JIANYING_APPS if path.is_dir()]
    report = {
        "checked_at": now_iso(),
        "platform": platform.platform(),
        "python": {
            "version": python_version,
            "meets_core_minimum": python_tuple >= (3, 8),
            "recommended_for_jianying": python_tuple in {(3, 8), (3, 11)},
        },
        "tools": {
            "ffmpeg": shutil.which("ffmpeg"),
            "ffprobe": shutil.which("ffprobe"),
        },
        "optional_modules": modules,
        "jianying_apps": apps,
    }
    report["core_ready"] = bool(
        report["python"]["meets_core_minimum"]
        and report["tools"]["ffmpeg"]
        and report["tools"]["ffprobe"]
    )
    report["draft_ready"] = bool(modules["pyJianYingDraft"] and apps)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Python {python_version}: {'可用' if report['python']['meets_core_minimum'] else '版本过低'}")
        print(f"FFmpeg: {report['tools']['ffmpeg'] or '未安装'}")
        print(f"FFprobe: {report['tools']['ffprobe'] or '未安装'}")
        print(f"核心流程: {'就绪' if report['core_ready'] else '未就绪'}")
        print(f"pyJianYingDraft: {'已安装' if modules['pyJianYingDraft'] else '未安装'}")
        print(f"剪映/CapCut: {', '.join(apps) if apps else '未检测到'}")
        if not report["python"]["recommended_for_jianying"]:
            print("提示：剪映草稿依赖优先使用 Python 3.8 或 3.11 的独立虚拟环境。")
    return 0 if report["core_ready"] else 2


AGENTS_TEMPLATE = """# Commerce video project

## Goal

- Build structurally equivalent ecommerce or advertising videos from user-owned materials.
- Preserve shot timing, order, camera grammar, and persuasive function.
- Replace creator identity, products, brands, packaging, captions, music, and watermarks.

## Output

- Language: Chinese (`zh-CN`)
- Canvas: 1080x1920 (9:16)
- Frame rate: 30 fps
- Match confidence floor: 0.60
- Deliverables: `recipe.json`, `matches.json`, `fragment_plan.json`, `captions.srt`, `remix.mp4`, and an optional Jianying draft.

## Acceptance gates

- Do not fill a low-confidence shot with unrelated material.
- Avoid the same source in adjacent shots and three consecutive shots from one category.
- Copy selected assets into the job; never move or mutate the source library.
- Keep source paths stable and absolute inside Jianying drafts.
- Require human review of cuts, narration, product accuracy, captions, and audio sync before publication.
- Do not copy watermarks, protected music, unique slogans, or a source creator's identity.
"""


def cmd_init_project(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser().resolve()
    project.mkdir(parents=True, exist_ok=True)
    for name in ("assets", "work", "final"):
        (project / name).mkdir(exist_ok=True)
    agents_path = project / "AGENTS.md"
    if not agents_path.exists() or args.force_agents:
        agents_path.write_text(AGENTS_TEMPLATE, encoding="utf-8")
    project_path = project / "project.json"
    if not project_path.exists():
        write_json(
            project_path,
            {
                "schema_version": SCHEMA_VERSION,
                "project_id": str(uuid.uuid4()),
                "name": args.name or project.name,
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "target": {
                    "aspect_ratio": "9:16",
                    "width": args.width,
                    "height": args.height,
                    "fps": args.fps,
                    "language": "zh-CN",
                },
                "jobs": [],
            },
        )
    print(project)
    return 0


def detect_scene_boundaries(reference: Path, threshold: float, duration: float) -> list[float]:
    filter_expression = f"select=gt(scene\\,{threshold}),showinfo"
    result = run_process(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(reference),
            "-filter:v",
            filter_expression,
            "-an",
            "-f",
            "null",
            "-",
        ],
        capture=True,
        check=False,
    )
    stderr = result.stderr.decode("utf-8", errors="replace")
    times = [float(item) for item in re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", stderr)]
    return sorted({round(item, 6) for item in times if 0.0 < item < duration})


def detect_frame_difference_boundaries(
    reference: Path, threshold: float, duration: float, sample_fps: int = 8
) -> list[float]:
    """Find hard cuts that FFmpeg's scene metric can miss on flat-color footage."""
    result = run_process(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(reference),
            "-vf",
            f"fps={sample_fps},scale=64:64:force_original_aspect_ratio=decrease,pad=64:64:(ow-iw)/2:(oh-ih)/2:black,format=rgb24",
            "-an",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture=True,
    )
    frame_size = 64 * 64 * 3
    frame_count = len(result.stdout) // frame_size
    if frame_count < 2:
        return []
    frames = [
        result.stdout[index * frame_size : (index + 1) * frame_size]
        for index in range(frame_count)
    ]
    differences: list[float] = []
    for previous, current in zip(frames, frames[1:]):
        differences.append(sum(abs(a - b) for a, b in zip(previous, current)) / (frame_size * 255.0))
    cuts: list[float] = []
    for index, difference in enumerate(differences):
        left = differences[index - 1] if index else -1.0
        right = differences[index + 1] if index + 1 < len(differences) else -1.0
        if difference >= threshold and difference >= left and difference >= right:
            timestamp = (index + 1) / sample_fps
            if 0.0 < timestamp < duration:
                cuts.append(round(timestamp, 6))
    return cuts


def collapse_boundaries(cuts: Iterable[float], duration: float, min_shot: float) -> list[float]:
    boundaries = [0.0]
    for cut in sorted(cuts):
        if cut - boundaries[-1] >= min_shot and duration - cut >= min(0.1, min_shot):
            boundaries.append(cut)
    if duration - boundaries[-1] < min_shot and len(boundaries) > 1:
        boundaries.pop()
    boundaries.append(duration)
    return boundaries


def extract_shot(reference: Path, output: Path, start: float, duration: float) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            format_seconds(start),
            "-i",
            str(reference),
            "-t",
            format_seconds(duration),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output),
        ]
    )


def extract_keyframe(reference: Path, output: Path, timestamp: float) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            format_seconds(timestamp),
            "-i",
            str(reference),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(output),
        ]
    )


def cmd_analyze(args: argparse.Namespace) -> int:
    require_tool("ffmpeg")
    require_tool("ffprobe")
    reference = ensure_source_file(Path(args.reference), VIDEO_EXTENSIONS, "参考视频")
    work = Path(args.work_dir).expanduser().resolve()
    recipe_path = work / "recipe.json"
    if recipe_path.exists() and not args.force:
        raise WorkflowError(f"已存在 recipe.json；如需重做请显式使用 --force：{recipe_path}")
    work.mkdir(parents=True, exist_ok=True)
    source_dir = work / "source"
    source_dir.mkdir(exist_ok=True)
    stable_reference = source_dir / f"reference{reference.suffix.lower()}"
    if stable_reference.resolve() != reference:
        shutil.copy2(reference, stable_reference)
    metadata = probe_media(stable_reference)
    if not metadata["has_video"] or metadata["duration"] <= 0:
        raise WorkflowError("参考文件没有可解析的视频轨道或有效时长。")
    scene_cuts = detect_scene_boundaries(stable_reference, args.threshold, metadata["duration"])
    frame_diff_cuts = detect_frame_difference_boundaries(
        stable_reference, args.frame_diff_threshold, metadata["duration"]
    )
    cuts = sorted({*scene_cuts, *frame_diff_cuts})
    boundaries = collapse_boundaries(cuts, metadata["duration"], args.min_shot)
    shots_dir = work / "shots"
    keyframes_dir = work / "keyframes"
    shots_dir.mkdir(exist_ok=True)
    keyframes_dir.mkdir(exist_ok=True)
    shots: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(zip(boundaries, boundaries[1:]), start=1):
        shot_id = f"shot-{index:03d}"
        duration = round(end - start, 6)
        clip_path = shots_dir / f"{shot_id}.mp4"
        keyframe_path = keyframes_dir / f"{shot_id}.jpg"
        extract_shot(stable_reference, clip_path, start, duration)
        extract_keyframe(stable_reference, keyframe_path, start + duration / 2)
        shots.append(
            {
                "id": shot_id,
                "index": index,
                "start": round(start, 6),
                "end": round(end, 6),
                "reference_duration": duration,
                "target_duration": duration,
                "keyframe": as_relative(keyframe_path, work),
                "reference_clip": as_relative(clip_path, work),
                "text": "",
                "voice": None,
            }
        )
    audio_path: Path | None = None
    if metadata["has_audio"]:
        audio_path = work / "audio" / "reference.mp3"
        audio_path.parent.mkdir(exist_ok=True)
        run_process(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(stable_reference),
                "-vn",
                "-c:a",
                "libmp3lame",
                "-q:a",
                "2",
                str(audio_path),
            ]
        )
    recipe = {
        "schema_version": SCHEMA_VERSION,
        "job_id": str(uuid.uuid4()),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "reference": {
            "path": as_relative(stable_reference, work),
            "duration": metadata["duration"],
            "width": metadata["width"],
            "height": metadata["height"],
            "fps": round(metadata["fps"], 6),
        },
        "target": {"width": args.width, "height": args.height, "fps": args.fps},
        "detection": {
            "method": "ffmpeg-scene",
            "threshold": args.threshold,
            "frame_diff_threshold": args.frame_diff_threshold,
            "min_shot": args.min_shot,
            "raw_cut_count": len(cuts),
            "ffmpeg_scene_cut_count": len(scene_cuts),
            "frame_difference_cut_count": len(frame_diff_cuts),
        },
        "audio": {
            "reference_audio": as_relative(audio_path, work) if audio_path else None,
            "final_voice": None,
            "provider": None,
        },
        "script_path": "script.txt",
        "shots": shots,
    }
    write_json(recipe_path, recipe)
    script_path = work / "script.txt"
    if not script_path.exists() or args.force:
        script_path.write_text(
            "# 审核后在每个 TAB 后填写替换文案；空白行不会发送给 TTS。\n"
            + "".join(f"{shot['id']}\t\n" for shot in shots),
            encoding="utf-8",
        )
    print(json.dumps({"recipe": str(recipe_path), "shots": len(shots)}, ensure_ascii=False))
    return 0


def media_files(root: Path, limit: int) -> list[Path]:
    if not root.is_dir():
        raise WorkflowError(f"素材库不存在：{root}")
    files = [
        path.resolve()
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(root).parts)
        and path.suffix.lower() in VIDEO_EXTENSIONS | IMAGE_EXTENSIONS
    ]
    if len(files) > limit:
        raise WorkflowError(f"素材数量 {len(files)} 超过上限 {limit}；请先按品类缩小素材目录。")
    if not files:
        raise WorkflowError(f"素材库中没有支持的视频或图片：{root}")
    return files


def raw_frame(path: Path, seek: float = 0.0) -> bytes:
    command = ["ffmpeg", "-v", "error"]
    if path.suffix.lower() in VIDEO_EXTENSIONS and seek > 0:
        command += ["-ss", format_seconds(seek)]
    command += [
        "-i",
        str(path),
        "-vf",
        "scale=64:64:force_original_aspect_ratio=decrease,pad=64:64:(ow-iw)/2:(oh-ih)/2:black,format=rgb24",
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    result = run_process(command, capture=True)
    if len(result.stdout) != 64 * 64 * 3:
        raise WorkflowError(f"无法提取视觉特征：{path}")
    return result.stdout


def visual_feature(path: Path, seek: float = 0.0) -> dict[str, Any]:
    pixels = raw_frame(path, seek)
    hist = [[0] * 8 for _ in range(3)]
    lumas: list[float] = []
    saturations: list[float] = []
    grid_sums = [0.0] * 16
    grid_counts = [0] * 16
    for pixel_index in range(64 * 64):
        offset = pixel_index * 3
        red, green, blue = pixels[offset], pixels[offset + 1], pixels[offset + 2]
        hist[0][min(red // 32, 7)] += 1
        hist[1][min(green // 32, 7)] += 1
        hist[2][min(blue // 32, 7)] += 1
        luma = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
        lumas.append(luma)
        saturations.append((max(red, green, blue) - min(red, green, blue)) / 255.0)
        y, x = divmod(pixel_index, 64)
        grid_index = (y // 16) * 4 + (x // 16)
        grid_sums[grid_index] += luma
        grid_counts[grid_index] += 1
    histogram = [count / 4096.0 for channel in hist for count in channel]
    grid = [total / count for total, count in zip(grid_sums, grid_counts)]
    edge_total = 0.0
    edge_count = 0
    for y in range(64):
        for x in range(64):
            current = lumas[y * 64 + x]
            if x < 63:
                edge_total += abs(current - lumas[y * 64 + x + 1])
                edge_count += 1
            if y < 63:
                edge_total += abs(current - lumas[(y + 1) * 64 + x])
                edge_count += 1
    return {
        "histogram": histogram,
        "grid_luma": grid,
        "mean_luma": statistics.fmean(lumas),
        "std_luma": statistics.pstdev(lumas),
        "mean_saturation": statistics.fmean(saturations),
        "edge": edge_total / max(edge_count, 1),
    }


def visual_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    histogram = sum(
        min(a, b) for a, b in zip(left["histogram"], right["histogram"])
    ) / 3.0
    grid = 1.0 - statistics.fmean(
        abs(a - b) for a, b in zip(left["grid_luma"], right["grid_luma"])
    )
    tone = 1.0 - abs(left["mean_luma"] - right["mean_luma"])
    contrast = 1.0 - abs(left["std_luma"] - right["std_luma"])
    saturation = 1.0 - abs(left["mean_saturation"] - right["mean_saturation"])
    edge = 1.0 - min(1.0, abs(left["edge"] - right["edge"]) * 2.0)
    score = (
        histogram * 0.35
        + max(0.0, grid) * 0.25
        + max(0.0, tone) * 0.15
        + max(0.0, contrast) * 0.10
        + max(0.0, saturation) * 0.10
        + max(0.0, edge) * 0.05
    )
    return round(max(0.0, min(1.0, score)), 6)


def candidate_category(path: Path, root: Path) -> str:
    relative = path.relative_to(root)
    if len(relative.parts) > 1:
        return relative.parts[0]
    return "video" if path.suffix.lower() in VIDEO_EXTENSIONS else "image"


def candidate_samples(path: Path) -> list[float]:
    if path.suffix.lower() in IMAGE_EXTENSIONS:
        return [0.0]
    metadata = probe_media(path)
    duration = metadata["duration"]
    if duration <= 0:
        return [0.0]
    if duration < 1.5:
        return [round(duration / 2, 6)]
    return [round(duration * fraction, 6) for fraction in (0.15, 0.50, 0.85)]


def safe_copy_name(source: Path) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", source.name).strip("-")
    return clean or f"material{source.suffix.lower()}"


def cmd_match(args: argparse.Namespace) -> int:
    require_tool("ffmpeg")
    require_tool("ffprobe")
    recipe_path = Path(args.recipe).expanduser().resolve()
    recipe = load_json(recipe_path)
    job = recipe_path.parent
    assets = Path(args.assets).expanduser().resolve()
    sources = media_files(assets, args.max_assets)
    candidates: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for source in sources:
        try:
            for seek in candidate_samples(source):
                candidates.append(
                    {
                        "source": str(source),
                        "seek": seek,
                        "category": candidate_category(source, assets),
                        "feature": visual_feature(source, seek),
                    }
                )
        except WorkflowError as exc:
            skipped.append({"source": str(source), "reason": str(exc)})
    if not candidates:
        raise WorkflowError("没有可解析的素材候选。")
    matches_output: list[dict[str, Any]] = []
    fragments: list[dict[str, Any]] = []
    chosen_sources: list[str] = []
    chosen_categories: list[str] = []
    reuse_counts: dict[str, int] = {}
    for shot in recipe.get("shots", []):
        keyframe = resolve_job_path(recipe_path, shot.get("keyframe"))
        if not keyframe or not keyframe.is_file():
            raise WorkflowError(f"镜头 {shot.get('id')} 缺少关键帧：{keyframe}")
        target_feature = visual_feature(keyframe)
        best_by_source: dict[str, dict[str, Any]] = {}
        for candidate in candidates:
            source = candidate["source"]
            category = candidate["category"]
            raw_score = visual_similarity(target_feature, candidate["feature"])
            penalty = min(0.20, reuse_counts.get(source, 0) * 0.035)
            if chosen_sources and source == chosen_sources[-1]:
                penalty += 0.18
            if len(chosen_categories) >= 2 and chosen_categories[-2:] == [category, category]:
                penalty += 0.15
            scored = {
                "source": source,
                "seek": candidate["seek"],
                "category": category,
                "score": raw_score,
                "selection_score": round(max(0.0, raw_score - penalty), 6),
                "chosen": False,
            }
            previous = best_by_source.get(source)
            if previous is None or scored["selection_score"] > previous["selection_score"]:
                best_by_source[source] = scored
        ranked = list(best_by_source.values())
        ranked.sort(key=lambda item: (item["selection_score"], item["score"]), reverse=True)
        selected = next(
            (
                item
                for item in ranked
                if (not chosen_sources or item["source"] != chosen_sources[-1])
                and not (
                    len(chosen_categories) >= 2
                    and chosen_categories[-2:] == [item["category"], item["category"]]
                )
            ),
            ranked[0],
        )
        selected["chosen"] = selected["score"] >= args.threshold
        top = ranked[:5]
        if selected not in top:
            top[-1] = selected
        matches_output.append({"shot_id": shot["id"], "candidates": top})
        fragment_number = int(shot["index"])
        fragment_dir = job / "material" / f"fragment{fragment_number:02d}"
        if selected["score"] < args.threshold:
            fragments.append(
                {
                    "shot_id": shot["id"],
                    "status": "missing",
                    "confidence": selected["score"],
                    "source": None,
                    "copied_path": None,
                    "seek": None,
                    "category": None,
                    "target_duration": shot["target_duration"],
                }
            )
            continue
        fragment_dir.mkdir(parents=True, exist_ok=True)
        source_path = Path(selected["source"])
        destination = fragment_dir / safe_copy_name(source_path)
        if destination.exists() and not args.force:
            if destination.stat().st_size != source_path.stat().st_size:
                raise WorkflowError(f"目标素材已存在且内容可能不同：{destination}")
        else:
            shutil.copy2(source_path, destination)
        chosen_sources.append(selected["source"])
        chosen_categories.append(selected["category"])
        reuse_counts[selected["source"]] = reuse_counts.get(selected["source"], 0) + 1
        fragments.append(
            {
                "shot_id": shot["id"],
                "status": "matched",
                "confidence": selected["score"],
                "source": selected["source"],
                "copied_path": as_relative(destination, job),
                "seek": selected["seek"],
                "category": selected["category"],
                "target_duration": shot["target_duration"],
            }
        )
    matches_path = job / "matches.json"
    plan_path = job / "fragment_plan.json"
    write_json(
        matches_path,
        {
            "schema_version": SCHEMA_VERSION,
            "created_at": now_iso(),
            "recipe": str(recipe_path),
            "asset_root": str(assets),
            "threshold": args.threshold,
            "skipped_assets": skipped,
            "shots": matches_output,
        },
    )
    write_json(
        plan_path,
        {
            "schema_version": SCHEMA_VERSION,
            "created_at": now_iso(),
            "recipe": str(recipe_path),
            "threshold": args.threshold,
            "fragments": fragments,
        },
    )
    missing = [item["shot_id"] for item in fragments if item["status"] == "missing"]
    print(
        json.dumps(
            {
                "plan": str(plan_path),
                "matched": len(fragments) - len(missing),
                "total": len(fragments),
                "missing": missing,
            },
            ensure_ascii=False,
        )
    )
    return 3 if missing else 0


def parse_script(path: Path, valid_ids: set[str]) -> dict[str, str]:
    if not path.is_file():
        raise WorkflowError(f"文案文件不存在：{path}")
    output: dict[str, str] = {}
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in raw_line:
            shot_id, text = raw_line.split("\t", 1)
        elif "|" in raw_line:
            shot_id, text = raw_line.split("|", 1)
        else:
            raise WorkflowError(f"文案第 {line_number} 行缺少 TAB 分隔符。")
        shot_id = shot_id.strip()
        if shot_id not in valid_ids:
            raise WorkflowError(f"文案第 {line_number} 行包含未知镜头：{shot_id}")
        output[shot_id] = text.strip()
    return output


def create_silence(path: Path, duration: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=24000:cl=mono",
            "-t",
            format_seconds(duration),
            "-c:a",
            "pcm_s16le",
            str(path),
        ]
    )


def normalize_audio(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(destination),
        ]
    )


def http_json(request: urllib.request.Request, timeout: int = 60) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise WorkflowError(f"TTS HTTP {exc.code}: {detail[:1000]}") from exc
    except urllib.error.URLError as exc:
        raise WorkflowError(f"TTS 网络错误：{exc.reason}") from exc
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        raise WorkflowError(f"TTS 返回了非 JSON 响应：{body[:500]}") from exc
    if not isinstance(value, dict):
        raise WorkflowError("TTS 返回格式无效。")
    return value


def doubao_tts(
    text: str,
    output: Path,
    *,
    app_id: str,
    token: str,
    resource_id: str,
    voice_type: str,
    speed: float,
    pitch: float,
    volume: float,
    poll_interval: float,
    timeout: float,
) -> dict[str, Any]:
    submit_url = "https://openspeech.bytedance.com/api/v1/tts_async/submit"
    query_url = "https://openspeech.bytedance.com/api/v1/tts_async/query"
    headers = {
        "Authorization": f"Bearer;{token}",
        "Resource-Id": resource_id,
        "Content-Type": "application/json",
    }
    payload = {
        "appid": app_id,
        "reqid": uuid.uuid4().hex,
        "text": text,
        "format": "mp3",
        "voice_type": voice_type,
        "sample_rate": 24000,
        "volume": volume,
        "speed": speed,
        "pitch": pitch,
        "enable_subtitle": 1,
    }
    request = urllib.request.Request(
        submit_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    submitted = http_json(request)
    if submitted.get("code") not in (None, 0):
        raise WorkflowError(f"TTS 提交失败：{submitted.get('message') or submitted.get('code')}")
    task_id = submitted.get("task_id")
    if not task_id:
        raise WorkflowError(f"TTS 未返回 task_id：{submitted}")
    deadline = time.monotonic() + timeout
    result: dict[str, Any] = submitted
    while time.monotonic() < deadline:
        query = urllib.parse.urlencode({"appid": app_id, "task_id": task_id})
        query_request = urllib.request.Request(f"{query_url}?{query}", headers=headers, method="GET")
        result = http_json(query_request)
        status = int(result.get("task_status", -1))
        if status == 1:
            break
        if status == 2 or result.get("code") not in (None, 0):
            raise WorkflowError(f"TTS 合成失败：{result.get('message') or result.get('code')}")
        time.sleep(poll_interval)
    else:
        raise WorkflowError(f"TTS 等待超时：{task_id}")
    audio_url = result.get("audio_url")
    if not audio_url:
        raise WorkflowError("TTS 成功状态缺少 audio_url。")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(audio_url, timeout=120) as response, output.open("wb") as handle:
            shutil.copyfileobj(response, handle)
    except (urllib.error.URLError, OSError) as exc:
        raise WorkflowError(f"下载 TTS 音频失败：{exc}") from exc
    return {"task_id": task_id, "sentences": result.get("sentences", [])}


def find_voice_file(audio_dir: Path, shot_id: str) -> Path | None:
    for extension in sorted(AUDIO_EXTENSIONS):
        candidate = audio_dir / f"{shot_id}{extension}"
        if candidate.is_file():
            return candidate
    return None


def concatenate_audio(segments: list[Path], output: Path) -> None:
    list_path = output.parent / "concat-voice.txt"
    list_path.write_text(
        "".join(f"file '{str(path.resolve()).replace(chr(39), chr(39) + '\\\'' + chr(39))}'\n" for path in segments),
        encoding="utf-8",
    )
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(output),
        ]
    )


def cmd_voice(args: argparse.Namespace) -> int:
    require_tool("ffmpeg")
    require_tool("ffprobe")
    recipe_path = Path(args.recipe).expanduser().resolve()
    recipe = load_json(recipe_path)
    job = recipe_path.parent
    shot_ids = {shot["id"] for shot in recipe.get("shots", [])}
    script_path = Path(args.script).expanduser().resolve() if args.script else resolve_job_path(
        recipe_path, recipe.get("script_path")
    )
    if not script_path:
        raise WorkflowError("recipe.json 缺少 script_path。")
    script = parse_script(script_path, shot_ids)
    if args.provider == "doubao" and args.dry_run:
        requests_plan = [
            {
                "shot_id": shot["id"],
                "text": script.get(shot["id"], ""),
                "voice_type": args.voice_type or os.environ.get("DOUBAO_VOICE_TYPE", ""),
                "format": "mp3",
                "enable_subtitle": 1,
            }
            for shot in recipe["shots"]
            if script.get(shot["id"], "")
        ]
        output = job / "voice" / "doubao-requests.json"
        write_json(output, {"dry_run": True, "requests": requests_plan})
        print(output)
        return 0
    credentials: dict[str, str] = {}
    if args.provider == "doubao":
        credentials = {
            "app_id": os.environ.get("DOUBAO_APP_ID", ""),
            "token": os.environ.get("DOUBAO_ACCESS_TOKEN", ""),
            "resource_id": os.environ.get("DOUBAO_RESOURCE_ID", ""),
            "voice_type": args.voice_type or os.environ.get("DOUBAO_VOICE_TYPE", ""),
        }
        missing = [name for name, value in credentials.items() if not value]
        if missing:
            raise WorkflowError(f"豆包 TTS 缺少环境变量/参数：{', '.join(missing)}")
    audio_dir = Path(args.audio_dir).expanduser().resolve() if args.audio_dir else None
    if args.provider == "files" and (not audio_dir or not audio_dir.is_dir()):
        raise WorkflowError("files provider 需要有效的 --audio-dir。")
    voice_dir = job / "voice"
    raw_dir = voice_dir / "raw"
    segment_dir = voice_dir / "segments"
    raw_dir.mkdir(parents=True, exist_ok=True)
    segment_dir.mkdir(parents=True, exist_ok=True)
    normalized_segments: list[Path] = []
    provider_details: list[dict[str, Any]] = []
    for shot in recipe["shots"]:
        shot_id = shot["id"]
        text = script.get(shot_id, "")
        shot["text"] = text
        raw_output: Path | None = None
        detail: dict[str, Any] = {"shot_id": shot_id, "provider": args.provider}
        if not text or args.provider == "silent":
            raw_output = raw_dir / f"{shot_id}.wav"
            create_silence(raw_output, float(shot["reference_duration"]))
            detail["status"] = "silence"
        elif args.provider == "files":
            assert audio_dir is not None
            raw_output = find_voice_file(audio_dir, shot_id)
            if not raw_output:
                if not args.allow_missing:
                    raise WorkflowError(f"缺少配音文件：{shot_id}")
                raw_output = raw_dir / f"{shot_id}.wav"
                create_silence(raw_output, float(shot["reference_duration"]))
                detail["status"] = "missing-replaced-with-silence"
            else:
                detail["status"] = "provided"
                detail["source"] = str(raw_output)
        else:
            raw_output = raw_dir / f"{shot_id}.mp3"
            response = doubao_tts(
                text,
                raw_output,
                app_id=credentials["app_id"],
                token=credentials["token"],
                resource_id=credentials["resource_id"],
                voice_type=credentials["voice_type"],
                speed=args.speed,
                pitch=args.pitch,
                volume=args.volume,
                poll_interval=args.poll_interval,
                timeout=args.timeout,
            )
            detail.update(response)
            detail["status"] = "generated"
        normalized = segment_dir / f"{shot_id}.wav"
        normalize_audio(raw_output, normalized)
        duration = probe_media(normalized)["duration"]
        if duration <= 0:
            raise WorkflowError(f"配音时长无效：{shot_id}")
        shot["target_duration"] = round(duration, 6)
        shot["voice"] = {
            "path": as_relative(normalized, job),
            "duration": round(duration, 6),
            "provider": args.provider,
        }
        detail["duration"] = round(duration, 6)
        normalized_segments.append(normalized)
        provider_details.append(detail)
    final_voice = voice_dir / "final_voice.mp3"
    concatenate_audio(normalized_segments, final_voice)
    recipe["audio"] = {
        **recipe.get("audio", {}),
        "final_voice": as_relative(final_voice, job),
        "provider": args.provider,
    }
    recipe["updated_at"] = now_iso()
    write_json(recipe_path, recipe)
    write_json(voice_dir / "voice-report.json", {"created_at": now_iso(), "shots": provider_details})
    print(json.dumps({"final_voice": str(final_voice), "shots": len(normalized_segments)}, ensure_ascii=False))
    return 0


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def create_srt(recipe: dict[str, Any], output: Path) -> int:
    lines: list[str] = []
    cursor = 0.0
    index = 1
    for shot in recipe.get("shots", []):
        duration = float(shot.get("target_duration", shot.get("reference_duration", 0.0)))
        text = str(shot.get("text", "")).strip()
        if text:
            lines += [
                str(index),
                f"{srt_timestamp(cursor)} --> {srt_timestamp(cursor + duration)}",
                text,
                "",
            ]
            index += 1
        cursor += duration
    output.write_text("\n".join(lines), encoding="utf-8")
    return index - 1


def escape_concat_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "'\\''")


def create_missing_segment(output: Path, duration: float, width: int, height: int, fps: int) -> None:
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x202020:s={width}x{height}:r={fps}",
            "-t",
            format_seconds(duration),
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ]
    )


def render_segment(source: Path, output: Path, duration: float, seek: float, width: int, height: int, fps: int) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-y", "-v", "error"]
    if source.suffix.lower() in IMAGE_EXTENSIONS:
        command += ["-loop", "1", "-i", str(source)]
    else:
        command += ["-stream_loop", "-1"]
        if seek > 0:
            command += ["-ss", format_seconds(seek)]
        command += ["-i", str(source)]
    command += [
        "-t",
        format_seconds(duration),
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},setsar=1",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output),
    ]
    run_process(command)


def cmd_render(args: argparse.Namespace) -> int:
    require_tool("ffmpeg")
    require_tool("ffprobe")
    recipe_path = Path(args.recipe).expanduser().resolve()
    recipe = load_json(recipe_path)
    job = recipe_path.parent
    plan_path = Path(args.plan).expanduser().resolve() if args.plan else job / "fragment_plan.json"
    plan = load_json(plan_path)
    fragments_by_shot = {item["shot_id"]: item for item in plan.get("fragments", [])}
    missing = [
        shot["id"]
        for shot in recipe.get("shots", [])
        if fragments_by_shot.get(shot["id"], {}).get("status") != "matched"
    ]
    if missing and not args.allow_missing:
        raise WorkflowError(f"存在缺素材镜头，默认停止渲染：{', '.join(missing)}")
    target = recipe.get("target", {})
    width = args.width or int(target.get("width", 1080))
    height = args.height or int(target.get("height", 1920))
    fps = args.fps or int(target.get("fps", 30))
    segments_dir = job / "render_segments"
    segments_dir.mkdir(exist_ok=True)
    segment_paths: list[Path] = []
    for shot in recipe["shots"]:
        fragment = fragments_by_shot.get(shot["id"], {})
        duration = float(shot.get("target_duration", shot["reference_duration"]))
        output = segments_dir / f"{shot['id']}.mp4"
        if fragment.get("status") != "matched":
            create_missing_segment(output, duration, width, height, fps)
        else:
            source = resolve_job_path(recipe_path, fragment.get("copied_path"))
            if not source or not source.is_file():
                raise WorkflowError(f"匹配素材不存在：{shot['id']} -> {source}")
            render_segment(
                source,
                output,
                duration,
                float(fragment.get("seek") or 0.0),
                width,
                height,
                fps,
            )
        segment_paths.append(output)
    concat_path = segments_dir / "concat-video.txt"
    concat_path.write_text(
        "".join(f"file '{escape_concat_path(path)}'\n" for path in segment_paths), encoding="utf-8"
    )
    silent_video = segments_dir / "video-only.mp4"
    run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_path),
            "-c",
            "copy",
            str(silent_video),
        ]
    )
    output = Path(args.output).expanduser().resolve() if args.output else job / "remix.mp4"
    final_voice = resolve_job_path(recipe_path, recipe.get("audio", {}).get("final_voice"))
    total_duration = sum(float(shot["target_duration"]) for shot in recipe["shots"])
    if final_voice and final_voice.is_file():
        run_process(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(silent_video),
                "-i",
                str(final_voice),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-t",
                format_seconds(total_duration),
                "-movflags",
                "+faststart",
                str(output),
            ]
        )
    else:
        shutil.copy2(silent_video, output)
    captions = job / "captions.srt"
    caption_count = create_srt(recipe, captions)
    print(
        json.dumps(
            {
                "preview": str(output),
                "captions": str(captions),
                "caption_count": caption_count,
                "missing_placeholders": missing,
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_draft(args: argparse.Namespace) -> int:
    recipe_path = Path(args.recipe).expanduser().resolve()
    recipe = load_json(recipe_path)
    job = recipe_path.parent
    try:
        import pyJianYingDraft as draft  # type: ignore
    except ImportError as exc:
        raise WorkflowError("缺少 pyJianYingDraft；请在 Python 3.8/3.11 虚拟环境安装后重试。") from exc
    draft_root = Path(args.draft_root).expanduser().resolve() if args.draft_root else job / "jianying_draft"
    draft_root.mkdir(parents=True, exist_ok=True)
    target = recipe.get("target", {})
    width = int(target.get("width", 1080))
    height = int(target.get("height", 1920))
    fps = int(target.get("fps", 30))
    name = args.name or f"commerce-{recipe.get('job_id', uuid.uuid4().hex)[:8]}"
    folder = draft.DraftFolder(str(draft_root))
    script = folder.create_draft(name, width, height, fps, allow_replace=args.allow_replace)
    track_specs = [draft.TrackSpec(draft.TrackType.video, "main_video")]
    final_voice = resolve_job_path(recipe_path, recipe.get("audio", {}).get("final_voice"))
    if final_voice and final_voice.is_file():
        track_specs.insert(0, draft.TrackSpec(draft.TrackType.audio, "voice"))
    script.append_tracks(track_specs)
    cursor_us = 0
    video_segments: list[str] = []
    for shot in recipe["shots"]:
        segment_path = job / "render_segments" / f"{shot['id']}.mp4"
        if not segment_path.is_file():
            raise WorkflowError(f"缺少稳定渲染片段，请先运行 render：{segment_path}")
        material = draft.VideoMaterial(str(segment_path))
        requested_us = int(round(float(shot["target_duration"]) * 1_000_000))
        duration_us = min(requested_us, int(material.duration))
        if duration_us <= 0:
            raise WorkflowError(f"剪映片段时长无效：{segment_path}")
        segment = draft.VideoSegment(
            material,
            draft.Timerange(cursor_us, duration_us),
            source_timerange=draft.Timerange(0, duration_us),
        )
        script.add_segment(segment, "main_video")
        cursor_us += duration_us
        video_segments.append(str(segment_path.resolve()))
    if final_voice and final_voice.is_file():
        material = draft.AudioMaterial(str(final_voice))
        duration_us = min(cursor_us, int(material.duration))
        audio_segment = draft.AudioSegment(
            material,
            draft.Timerange(0, duration_us),
            source_timerange=draft.Timerange(0, duration_us),
        )
        script.add_segment(audio_segment, "voice")
    captions = job / "captions.srt"
    if captions.is_file() and captions.read_text(encoding="utf-8").strip():
        script.import_srt(str(captions), track_name="captions")
    script.save()
    draft_path = draft_root / name
    report = {
        "created_at": now_iso(),
        "draft": str(draft_path),
        "name": name,
        "resolution": [width, height],
        "fps": fps,
        "duration": round(cursor_us / 1_000_000, 6),
        "video_segments": video_segments,
        "voice": str(final_voice) if final_voice and final_voice.is_file() else None,
        "captions": str(captions) if captions.is_file() else None,
    }
    write_json(job / "draft-report.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    recipe_path = Path(args.recipe).expanduser().resolve()
    recipe = load_json(recipe_path)
    job = recipe_path.parent
    errors: list[str] = []
    warnings: list[str] = []
    shots = recipe.get("shots", [])
    if not shots:
        errors.append("recipe.json 没有镜头。")
    previous_end = 0.0
    for index, shot in enumerate(shots, start=1):
        if int(shot.get("index", -1)) != index:
            errors.append(f"镜头索引不连续：{shot.get('id')}")
        start = float(shot.get("start", -1))
        end = float(shot.get("end", -1))
        if abs(start - previous_end) > 0.01:
            errors.append(f"参考镜头不连续：{shot.get('id')} 从 {start} 开始，前一镜头结束于 {previous_end}")
        if end <= start:
            errors.append(f"镜头时长无效：{shot.get('id')}")
        previous_end = end
        for field in ("keyframe", "reference_clip"):
            path = resolve_job_path(recipe_path, shot.get(field))
            if not path or not path.is_file():
                errors.append(f"{shot.get('id')} 缺少 {field}: {path}")
        if float(shot.get("target_duration", 0)) <= 0:
            errors.append(f"{shot.get('id')} target_duration 无效。")
    reference_duration = float(recipe.get("reference", {}).get("duration", 0.0))
    if shots and abs(previous_end - reference_duration) > 0.05:
        errors.append(f"参考镜头总时长 {previous_end:.3f}s 与源视频 {reference_duration:.3f}s 不一致。")
    plan_path = job / "fragment_plan.json"
    matched = 0
    missing: list[str] = []
    if plan_path.is_file():
        plan = load_json(plan_path)
        for fragment in plan.get("fragments", []):
            if fragment.get("status") == "matched":
                matched += 1
                path = resolve_job_path(recipe_path, fragment.get("copied_path"))
                if not path or not path.is_file():
                    errors.append(f"匹配素材不存在：{fragment.get('shot_id')} -> {path}")
            else:
                missing.append(str(fragment.get("shot_id")))
        if missing:
            warnings.append(f"缺素材镜头：{', '.join(missing)}")
    else:
        warnings.append("尚未生成 fragment_plan.json。")
    preview = job / "remix.mp4"
    preview_meta: dict[str, Any] | None = None
    if preview.is_file():
        preview_meta = probe_media(preview)
        target = recipe.get("target", {})
        if preview_meta["width"] != int(target.get("width", preview_meta["width"])):
            errors.append(f"预览宽度错误：{preview_meta['width']}")
        if preview_meta["height"] != int(target.get("height", preview_meta["height"])):
            errors.append(f"预览高度错误：{preview_meta['height']}")
        expected = sum(float(shot["target_duration"]) for shot in shots)
        if abs(preview_meta["duration"] - expected) > 0.25:
            errors.append(
                f"预览时长漂移：实际 {preview_meta['duration']:.3f}s，期望 {expected:.3f}s"
            )
    else:
        warnings.append("尚未生成 remix.mp4。")
    final_voice = resolve_job_path(recipe_path, recipe.get("audio", {}).get("final_voice"))
    if recipe.get("audio", {}).get("final_voice") and (not final_voice or not final_voice.is_file()):
        errors.append(f"final_voice 路径失效：{final_voice}")
    report = {
        "schema_version": SCHEMA_VERSION,
        "validated_at": now_iso(),
        "status": "failed" if errors else "passed",
        "errors": errors,
        "warnings": warnings,
        "shots": len(shots),
        "matched": matched,
        "missing": missing,
        "preview": preview_meta,
    }
    report_path = job / "validation-report.json"
    write_json(report_path, report)
    print(json.dumps({"report": str(report_path), **report}, ensure_ascii=False, indent=2))
    return 2 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="电商/广告视频自动化拆解、匹配、配音、预览和剪映草稿工具"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    env_parser = subparsers.add_parser("env-check", help="检查核心与可选环境")
    env_parser.add_argument("--json", action="store_true")
    env_parser.set_defaults(func=cmd_env_check)

    init_parser = subparsers.add_parser("init-project", help="创建文章约定的项目结构")
    init_parser.add_argument("--project", required=True)
    init_parser.add_argument("--name")
    init_parser.add_argument("--width", type=int, default=1080)
    init_parser.add_argument("--height", type=int, default=1920)
    init_parser.add_argument("--fps", type=int, default=30)
    init_parser.add_argument("--force-agents", action="store_true")
    init_parser.set_defaults(func=cmd_init_project)

    analyze_parser = subparsers.add_parser("analyze", help="拆解参考视频并生成 recipe.json")
    analyze_parser.add_argument("--reference", required=True)
    analyze_parser.add_argument("--work-dir", required=True)
    analyze_parser.add_argument("--threshold", type=float, default=0.30)
    analyze_parser.add_argument("--frame-diff-threshold", type=float, default=0.18)
    analyze_parser.add_argument("--min-shot", type=float, default=0.35)
    analyze_parser.add_argument("--width", type=int, default=1080)
    analyze_parser.add_argument("--height", type=int, default=1920)
    analyze_parser.add_argument("--fps", type=int, default=30)
    analyze_parser.add_argument("--force", action="store_true")
    analyze_parser.set_defaults(func=cmd_analyze)

    match_parser = subparsers.add_parser("match", help="按视觉特征匹配并复制替换素材")
    match_parser.add_argument("--recipe", required=True)
    match_parser.add_argument("--assets", required=True)
    match_parser.add_argument("--threshold", type=float, default=0.60)
    match_parser.add_argument("--max-assets", type=int, default=500)
    match_parser.add_argument("--force", action="store_true")
    match_parser.set_defaults(func=cmd_match)

    voice_parser = subparsers.add_parser("voice", help="生成或导入逐镜头配音")
    voice_parser.add_argument("--recipe", required=True)
    voice_parser.add_argument("--script")
    voice_parser.add_argument("--provider", choices=("silent", "files", "doubao"), required=True)
    voice_parser.add_argument("--audio-dir")
    voice_parser.add_argument("--voice-type")
    voice_parser.add_argument("--speed", type=float, default=1.0)
    voice_parser.add_argument("--pitch", type=float, default=1.0)
    voice_parser.add_argument("--volume", type=float, default=1.0)
    voice_parser.add_argument("--poll-interval", type=float, default=5.0)
    voice_parser.add_argument("--timeout", type=float, default=3600.0)
    voice_parser.add_argument("--allow-missing", action="store_true")
    voice_parser.add_argument("--dry-run", action="store_true")
    voice_parser.set_defaults(func=cmd_voice)

    render_parser = subparsers.add_parser("render", help="渲染预览视频和 SRT 字幕")
    render_parser.add_argument("--recipe", required=True)
    render_parser.add_argument("--plan")
    render_parser.add_argument("--output")
    render_parser.add_argument("--width", type=int)
    render_parser.add_argument("--height", type=int)
    render_parser.add_argument("--fps", type=int)
    render_parser.add_argument("--allow-missing", action="store_true")
    render_parser.set_defaults(func=cmd_render)

    draft_parser = subparsers.add_parser("draft", help="生成可编辑剪映草稿")
    draft_parser.add_argument("--recipe", required=True)
    draft_parser.add_argument("--draft-root")
    draft_parser.add_argument("--name")
    draft_parser.add_argument("--allow-replace", action="store_true")
    draft_parser.set_defaults(func=cmd_draft)

    validate_parser = subparsers.add_parser("validate", help="校验项目数据和成片")
    validate_parser.add_argument("--recipe", required=True)
    validate_parser.set_defaults(func=cmd_validate)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except WorkflowError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: 用户中断。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
