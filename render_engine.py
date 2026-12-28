"""Render creator-authored Arabic title overlays onto an existing video."""
import subprocess
from pathlib import Path


RENDERABLE_TYPES = {"title_card", "chapter", "explanation"}


def _ass_time(seconds):
    centiseconds = int(round(float(seconds) * 100))
    hours, rem = divmod(centiseconds, 360000)
    minutes, rem = divmod(rem, 6000)
    whole_seconds, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{whole_seconds:02d}.{cs:02d}"


def _safe_ass_text(value):
    # Prevent user text from injecting ASS override tags or extra dialogue lines.
    return (str(value).replace("\\", "／").replace("{", "（").replace("}", "）")
            .replace("\r", " ").replace("\n", " ").strip())


def write_ass_overlays(path, segments):
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        "Style: Main,Noto Sans Arabic,48,&H00FFFFFF,&H000000FF,&H00101820,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,80,80,70,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for segment in segments:
        title = _safe_ass_text(segment["title"])
        lines.append(
            f"Dialogue: 0,{_ass_time(segment['start_seconds'])},"
            f"{_ass_time(segment['end_seconds'])},Main,,0,0,0,,{title}"
        )
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_title_overlays(source, output, segments, *, timeout=900):
    if not segments:
        raise ValueError("Add at least one title, chapter, or explanation overlay")
    unsupported = sorted({item["type"] for item in segments} - RENDERABLE_TYPES)
    if unsupported:
        raise ValueError(
            "This first render stage supports title cards, chapters, and text explanations only; "
            "voiceover and image assets need separate uploads."
        )
    ass_path = Path(output).with_suffix(".ass")
    write_ass_overlays(ass_path, segments)
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-vf", f"ass={ass_path}",
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output),
    ]
    try:
        subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Rendering exceeded the allowed processing time") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()[-1200:]
        raise ValueError(f"FFmpeg could not render this video: {detail}") from exc
    finally:
        ass_path.unlink(missing_ok=True)
    if not Path(output).is_file() or Path(output).stat().st_size == 0:
        raise ValueError("FFmpeg did not produce a valid output file")
    return Path(output)
