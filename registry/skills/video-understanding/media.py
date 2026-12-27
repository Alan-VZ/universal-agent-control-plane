"""Optional local-media preparation for the video-understanding Agent Skill.

No UACP server runner registration, remote URLs, uploads, or model downloads.
FFmpeg/FFprobe must be available on PATH. ASR also requires a separately
installed faster-whisper and a complete, locally provisioned multilingual model.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MEDIA_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".wav", ".mp3", ".m4a", ".flac", ".ogg"}
MAX_CLIP_SECONDS = 600
MAX_FRAMES = 24
PROTOCOLS = "file,pipe"
FORMATS = "mov,matroska,avi,wav,mp3,flac,ogg"


def local_media(value: str) -> Path:
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in MEDIA_EXTENSIONS:
        raise ValueError("Select a supported local video or audio file, not a URL or playlist.")
    return path


def invoke(executable: str, args: list[str], timeout: int = 60) -> str:
    verified = shutil.which(executable)
    if not verified:
        raise ValueError(f"{executable} is not installed or on PATH.")
    result = subprocess.run(
        [verified, *args], capture_output=True, text=True, timeout=timeout,
        check=False, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise ValueError(f"{executable} failed (exit {result.returncode}): {result.stderr[-500:]}")
    return result.stdout


def probe(path: Path) -> dict[str, Any]:
    result = json.loads(invoke("ffprobe", [
        "-v", "error", "-protocol_whitelist", PROTOCOLS,
        "-format_whitelist", FORMATS, "-show_entries",
        "format=duration:stream=codec_type", "-of", "json", str(path),
    ]))
    duration = float(result.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Media duration could not be established.")
    kinds = {s.get("codec_type") for s in result.get("streams", [])}
    return {"duration_s": duration, "has_video": "video" in kinds, "has_audio": "audio" in kinds}


def clip_bounds(duration: float, start: float, end: float | None) -> tuple[float, float]:
    if not math.isfinite(start) or start < 0 or start >= duration:
        raise ValueError("Start must be within the source duration.")
    finish = min(duration, start + MAX_CLIP_SECONDS) if end is None else end
    if not math.isfinite(finish) or finish <= start or finish > duration:
        raise ValueError("End must follow start and be within the source duration.")
    if finish - start > MAX_CLIP_SECONDS:
        raise ValueError("Use clips of at most 600 seconds; process longer media in chunks.")
    return start, finish


def frame_times(start: float, end: float, interval: float, limit: int) -> list[float]:
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("Frame interval must be positive and finite.")
    if not 1 <= limit <= MAX_FRAMES:
        raise ValueError("Frame limit must be between 1 and 24.")
    if (end - start) / interval > limit:
        raise ValueError("Choose a larger interval or shorter clip to respect the frame limit.")
    return [start + i * interval for i in range(limit) if start + i * interval < end]


def sample_frames(path: Path, output: Path, start: float, end: float | None,
                  interval: float, limit: int) -> dict[str, Any]:
    info = probe(path)
    if not info["has_video"]:
        raise ValueError("Source has no video stream.")
    begin, finish = clip_bounds(info["duration_s"], start, end)
    times = frame_times(begin, finish, interval, limit)
    output = output.expanduser().resolve()
    # Exclusive creation prevents overwriting existing outputs.
    output.mkdir(parents=False, exist_ok=False)
    frames = []
    for i, second in enumerate(times):
        target = output / f"frame-{i:03d}.jpg"
        invoke("ffmpeg", [
            "-nostdin", "-v", "error", "-n", "-protocol_whitelist", PROTOCOLS,
            "-format_whitelist", FORMATS, "-ss", f"{second:.6f}", "-i", str(path),
            "-map", "0:v:0", "-frames:v", "1", "-vf", r"scale=min(960\,iw):-2",
            "-an", "-sn", "-dn", str(target),
        ])
        if not target.is_file() or not target.stat().st_size:
            raise ValueError("Frame could not be decoded; output directory may be partial.")
        # A seek time is not the exact decoded frame timestamp.
        frames.append({"file": target.name, "requested_seek_s": second})
    result = {
        "method": "sampled_frames", "clip_start_s": begin, "clip_end_s": finish,
        "frames": frames, "timestamp_kind": "requested_seek_not_exact_frame_pts",
        "coverage": "sampled; unsampled events may be missed",
    }
    (output / "frames.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def transcribe(path: Path, model_dir: Path, start: float, end: float | None,
               language: str | None, device: str) -> dict[str, Any]:
    info = probe(path)
    if not info["has_audio"]:
        raise ValueError("Source has no audio stream; use visual speech recognition if appropriate.")
    begin, finish = clip_bounds(info["duration_s"], start, end)
    model_dir = model_dir.expanduser().resolve(strict=True)
    need = ("model.bin", "config.json", "tokenizer.json", "preprocessor_config.json")
    if not model_dir.is_dir() or any(not (model_dir / f).is_file() for f in need):
        raise ValueError("Provide a complete, locally provisioned CTranslate2 Whisper model directory.")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ValueError("Install faster-whisper in an approved separate environment.") from exc
    with tempfile.TemporaryDirectory(prefix="uacp-audio-") as tmp:
        audio = Path(tmp) / "audio.wav"
        invoke("ffmpeg", [
            "-nostdin", "-v", "error", "-n", "-protocol_whitelist", PROTOCOLS,
            "-format_whitelist", FORMATS, "-ss", f"{begin:.6f}", "-i", str(path),
            "-t", f"{finish - begin:.6f}", "-map", "0:a:0", "-vn", "-sn", "-dn",
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio),
        ])
        model = WhisperModel(str(model_dir), device=device,
                             compute_type="int8" if device == "cpu" else "int8_float16",
                             local_files_only=True)
        segments, metadata = model.transcribe(
            str(audio), task="transcribe", language=language, vad_filter=True,
        )
        result = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                result.append({
                    "start_s": round(begin + segment.start, 3),
                    "end_s": round(begin + segment.end, 3),
                    "text": text,
                    "avg_logprob": segment.avg_logprob,
                })
    return {
        "method": "audio_asr", "clip_start_s": begin, "clip_end_s": finish,
        "source_language": metadata.language,
        "language_probability": metadata.language_probability,
        "model": model_dir.name, "segments": result,
        "status": "ok" if result else "no_speech_detected",
        "note": "Machine transcription; review uncertain words. Translation is a separate step.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("probe", "frames", "transcribe"):
        sub = subs.add_parser(name)
        sub.add_argument("media", help="Authorized local media file")
        if name != "probe":
            sub.add_argument("--start", type=float, default=0)
            sub.add_argument("--end", type=float)
        if name == "frames":
            sub.add_argument("--output", type=Path, required=True, help="New output directory")
            sub.add_argument("--interval", type=float, default=2)
            sub.add_argument("--limit", type=int, default=MAX_FRAMES)
        if name == "transcribe":
            sub.add_argument("--model-dir", type=Path, required=True)
            sub.add_argument("--source-language", help="Optional supported source language code")
            sub.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    try:
        path = local_media(args.media)
        if args.command == "probe":
            result = probe(path)
        elif args.command == "frames":
            result = sample_frames(path, args.output, args.start, args.end, args.interval, args.limit)
        else:
            result = transcribe(path, args.model_dir, args.start, args.end, args.source_language, args.device)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
