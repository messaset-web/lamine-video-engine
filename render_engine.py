"""FFmpeg renderer for creator-authored editorial additions."""
import json
import subprocess
from pathlib import Path


MAX_IMAGE_PIXELS = 8_294_400  # Match the free instance 4K UHD pixel budget.

TEXT_TYPES = {"title_card", "chapter", "explanation"}
ASSET_TYPES = {"image", "voiceover"}


def _ass_time(seconds):
    centiseconds = int(round(float(seconds) * 100))
    hours, rem = divmod(centiseconds, 360000)
    minutes, rem = divmod(rem, 6000)
    whole_seconds, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{whole_seconds:02d}.{cs:02d}"


def _safe_ass_text(value):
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


def _validate_asset(path, expected_type, title):
    """Reject mislabeled or corrupt uploads before starting the full render."""
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=20, check=True
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise ValueError(f"Invalid media asset for segment: {title}") from exc
    stream_rows = [
        [part.strip() for part in line.split(",")]
        for line in probe.stdout.splitlines() if line.strip()
    ]
    stream_types = [row[0] for row in stream_rows if row]
    if stream_types != [expected_type]:
        raise ValueError(
            f"Uploaded asset must contain exactly one {expected_type} stream and no extra streams: {title}"
        )

    # Bound still-image dimensions before decoding to avoid excessive memory use.
    if expected_type == "video":
        for row in stream_rows:
            if row and row[0] == "video" and len(row) >= 3:
                try:
                    width, height = int(row[1]), int(row[2])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Invalid image dimensions: {title}") from exc
                if width <= 0 or height <= 0:
                    raise ValueError(f"Invalid media asset for segment: {title}")
                if width > 12000 or height > 12000 or width * height > MAX_IMAGE_PIXELS:
                    raise ValueError(f"Image dimensions exceed the safe processing limit: {title}")

    # ffprobe can identify a stream even when its media payload is damaged.
    # Decode a small sample before the full render to catch truncated or
    # otherwise unreadable creator uploads early.
    if expected_type in {"video", "audio"}:
        try:
            decode_args = (
                ["-frames:v", "1"] if expected_type == "video"
                else ["-map", "0:a:0", "-frames:a", "1"]
            )
            subprocess.run(
                ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error",
                 "-i", str(path), *decode_args, "-f", "null", "-"],
                capture_output=True, text=True, timeout=20, check=True
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise ValueError(f"Invalid media asset for segment: {title}") from exc


def render_editorial_timeline(source, output, segments, *, timeout=900):
    """Render timed text, still-image overlays, and separately uploaded voiceover clips."""
    if not segments:
        raise ValueError("Add at least one editorial segment")
    if any(item["type"] not in TEXT_TYPES | ASSET_TYPES for item in segments):
        raise ValueError("Unsupported editorial segment type")

    source = Path(source)
    output = Path(output)
    workdir = output.parent
    text_segments = [item for item in segments if item["type"] in TEXT_TYPES]
    image_segments = [item for item in segments if item["type"] == "image"]
    audio_segments = [item for item in segments if item["type"] == "voiceover"]

    for item in image_segments + audio_segments:
        asset = item.get("asset_path")
        if not asset or not Path(asset).is_file():
            raise ValueError(f"Missing uploaded asset for segment: {item['title']}")
    for item in image_segments:
        if Path(item["asset_path"]).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("Image additions must be PNG, JPG, JPEG, or WEBP files")
        _validate_asset(item["asset_path"], "video", item["title"])
    for item in audio_segments:
        if Path(item["asset_path"]).suffix.lower() not in {".mp3", ".wav", ".m4a", ".aac", ".ogg"}:
            raise ValueError("Voiceover additions must be MP3, WAV, M4A, AAC, or OGG files")
        _validate_asset(item["asset_path"], "audio", item["title"])

    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
               "-filter_threads", "1", "-filter_complex_threads", "1",
               "-i", str(source)]
    image_inputs, audio_inputs = [], []
    for item in image_segments:
        command += ["-loop", "1", "-framerate", "24", "-i", str(item["asset_path"])]
        image_inputs.append(item)
    for item in audio_segments:
        command += ["-i", str(item["asset_path"])]
        audio_inputs.append(item)

    filters = ["[0:v]setpts=PTS-STARTPTS[v0]"]
    current_video = "v0"
    for index, item in enumerate(image_inputs, start=1):
        next_video = f"v{index}"
        start, end = item["start_seconds"], item["end_seconds"]
        filters.append(
            f"[{index}:v]scale=iw*min(1\\,min(640/iw\\,360/ih)):"
            f"ih*min(1\\,min(640/iw\\,360/ih)),format=rgba[img{index}]"
        )
        filters.append(
            f"[{current_video}][img{index}]overlay=W-w-32:H-h-32:shortest=1:"
            f"enable='between(t,{start:.3f},{end:.3f})'[{next_video}]"
        )
        current_video = next_video

    if text_segments:
        ass_path = workdir / (output.stem + "_titles.ass")
        write_ass_overlays(ass_path, text_segments)
        filters.append(f"[{current_video}]ass={ass_path}[vout]")
    else:
        filters.append(f"[{current_video}]null[vout]")

    audio_labels = []
    audio_input_index = 1 + len(image_inputs)
    for offset, item in enumerate(audio_inputs):
        input_index = audio_input_index + offset
        delay = max(0, int(round(item["start_seconds"] * 1000)))
        duration = item["end_seconds"] - item["start_seconds"]
        label = f"voice{offset}"
        filters.append(
            f"[{input_index}:a]atrim=duration={duration:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000,"
            f"adelay={delay}|{delay},volume=1.0[{label}]"
        )
        audio_labels.append(f"[{label}]")

    has_source_audio = False
    source_audio_layout = None
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_type,channels,channel_layout", "-of", "json", str(source)],
            capture_output=True, text=True, timeout=20, check=True
        )
        source_audio_streams = json.loads(probe.stdout).get("streams", [])
        has_source_audio = bool(source_audio_streams)
        if has_source_audio:
            source_stream = source_audio_streams[0]
            # Keep mono sources mono: forcing them to stereo attenuates each channel
            # during FFmpeg's default mono-to-stereo upmix before amix.
            source_audio_layout = (
                "mono" if int(source_stream.get("channels", 0) or 0) == 1
                else "stereo"
            )
    except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError) as exc:
        # Never silently drop the source soundtrack when probing fails.
        raise ValueError("Could not verify the source audio stream; rendering was stopped to protect the original audio.") from exc

    if audio_labels and has_source_audio:
        for offset, label in enumerate(audio_labels):
            # Match voiceover channel layout to the source so amix does not
            # implicitly upmix mono source audio and reduce its per-channel level.
            filters.append(
                f"{label}aformat=sample_rates=48000:channel_layouts={source_audio_layout}[voice_mix{offset}]"
            )
        filters.append(
            f"[0:a]aresample=48000,aformat=channel_layouts={source_audio_layout},"
            "asetpts=PTS-STARTPTS[baseaudio]"
        )
        mix_labels = "".join(f"[voice_mix{offset}]" for offset in range(len(audio_labels)))
        filters.append("[baseaudio]" + mix_labels +
                       f"amix=inputs={len(audio_labels)+1}:duration=first:dropout_transition=0:normalize=0[aout]")
    elif len(audio_labels) == 1:
        filters.append(f"{audio_labels[0]}anull[aout]")
    elif audio_labels:
        for offset, label in enumerate(audio_labels):
            filters.append(
                f"{label}aformat=sample_rates=48000:channel_layouts=stereo[voice_mix{offset}]"
            )
        mix_labels = "".join(f"[voice_mix{offset}]" for offset in range(len(audio_labels)))
        filters.append(mix_labels +
                       f"amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0:normalize=0,alimiter=limit=0.95:level=disabled[aout]")
    elif has_source_audio:
        filters.append("[0:a]aresample=48000[aout]")

    command += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
    if audio_labels or has_source_audio:
        command += ["-map", "[aout]"]
    command += ["-map_metadata", "0", "-map_chapters", "0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-threads", "1",
                "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(output)]
    try:
        subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Rendering exceeded the allowed processing time") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()[-1200:]
        raise ValueError(f"FFmpeg could not render this video: {detail}") from exc
    finally:
        if text_segments:
            ass_path.unlink(missing_ok=True)
    if not output.is_file() or output.stat().st_size == 0:
        raise ValueError("FFmpeg did not produce a valid output file")
    return output


def render_title_overlays(source, output, segments, *, timeout=900):
    """Compatibility wrapper retained for earlier text-overlay integrations."""
    return render_editorial_timeline(source, output, segments, timeout=timeout)
