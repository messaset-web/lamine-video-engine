import json
import hashlib
import logging
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import uuid
from functools import wraps
from pathlib import Path

from flask import Flask, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from originality import build_provenance_manifest
from editorial_plan import build_editorial_plan, build_timeline
from render_engine import render_editorial_timeline

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

MAX_IMAGE_ASSET_BYTES = 25 * 1024 * 1024
MAX_VOICEOVER_ASSET_BYTES = 64 * 1024 * 1024
# Keep the free 512 MiB instance within a conservative memory budget.
# 4K UHD is the upper pixel ceiling; actual codec support also depends on source complexity.
MAX_VIDEO_PIXELS = 8_294_400
MAX_VIDEO_DURATION_SECONDS = 300
logging.basicConfig(level=logging.INFO)

# The free Render instance has 512 MiB RAM. Never run two FFmpeg jobs at once.
_RENDER_LOCK = threading.Lock()


def single_render_slot(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not _RENDER_LOCK.acquire(blocking=False):
            message = "توجد عملية تحليل أو معالجة فيديو قيد التنفيذ حالياً. انتظر انتهاءها ثم أعد المحاولة."
            if request.path == "/analyze":
                return jsonify({"error": message}), 429
            flash(message)
            return redirect(url_for("index")), 429
        try:
            return view(*args, **kwargs)
        finally:
            _RENDER_LOCK.release()
    return wrapped


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    return response


@app.errorhandler(413)
def upload_too_large(_error):
    message = "حجم الرفع يتجاوز الحد المسموح به (200 ميغابايت). قلّص حجم الملف ثم أعد المحاولة."
    if request.path == "/analyze":
        return jsonify({"error": message}), 413
    flash(message)
    return redirect(url_for("index"))


ALLOWED = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
PROFILES = {
    "auto": {"label": "ذكي تلقائي"},
    "balanced": {"crf": "19", "preset": "veryfast", "label": "متوازن دقيق"},
    "quality": {"crf": "16", "preset": "veryfast", "label": "أعلى جودة"},
    "compact": {"crf": "23", "preset": "veryfast", "label": "حجم أصغر"},
}


def run_probe(path):
    command = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,width,height,"
        "bit_rate,avg_frame_rate,pix_fmt,color_transfer,color_primaries,channels,sample_rate",
        "-of", "json", str(path)
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=True)
    data = json.loads(result.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    subtitles = [s for s in streams if s.get("codec_type") == "subtitle"]
    other_streams = [s for s in streams if s.get("codec_type") in {"data", "attachment"}]
    videos = [s for s in streams if s.get("codec_type") == "video"]
    if not video:
        raise ValueError("No video stream found")
    transfer = (video.get("color_transfer") or "").lower()
    pixel_format = (video.get("pix_fmt") or "").lower()
    hdr = transfer in {"smpte2084", "arib-std-b67"} or pixel_format.endswith(("10le", "10be", "12le", "12be"))
    return {
        "duration": round(float(fmt.get("duration") or 0), 2),
        "size_mb": round(int(fmt.get("size") or path.stat().st_size) / 1048576, 2),
        "format": fmt.get("format_name", "غير معروف"),
        "video_codec": video.get("codec_name", "غير معروف"),
        "audio_codec": audios[0].get("codec_name", "لا يوجد") if audios else "لا يوجد",
        "audio_streams": len(audios),
        "video_streams": len(videos),
        "subtitle_streams": len(subtitles),
        "other_streams": len(other_streams),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": video.get("avg_frame_rate", "غير معروف"),
        "pixel_format": pixel_format,
        "hdr": hdr,
    }


def validate_video_dimensions(info):
    width = int(info.get("width", 0) or 0)
    height = int(info.get("height", 0) or 0)
    if width <= 0 or height <= 0:
        raise ValueError("تعذر التحقق من أبعاد الفيديو المصدر.")
    if width > 12000 or height > 12000 or width * height > MAX_VIDEO_PIXELS:
        raise ValueError("أبعاد الفيديو تتجاوز حدود المعالجة الآمنة للخطة المجانية (حتى 4K UHD).")
    duration = float(info.get("duration", 0) or 0)
    if duration > MAX_VIDEO_DURATION_SECONDS:
        raise ValueError("مدة الفيديو تتجاوز الحد الآمن للخطة المجانية (5 دقائق).")


def choose_auto_profile(info):
    # Keep source dimensions and frame cadence; select quality level by source size.
    pixels = info.get("width", 0) * info.get("height", 0)
    if pixels >= 3840 * 2160:
        return {"crf": "20", "preset": "veryfast", "label": "ذكي تلقائي · 4K"}
    if pixels >= 1920 * 1080:
        return {"crf": "21", "preset": "veryfast", "label": "ذكي تلقائي · HD"}
    return {"crf": "23", "preset": "veryfast", "label": "ذكي تلقائي"}


@app.get("/health")
def health():
    return {"status": "ok", "engine": "lamine-video-v2"}, 200


@app.get("/")
def index():
    return render_template("index.html", profiles=PROFILES)


@app.post("/analyze")
@single_render_slot
def analyze():
    """Return a temporary preflight analysis without retaining the uploaded source."""
    upload = request.files.get("video")
    if not upload or not upload.filename:
        return jsonify({"error": "اختر ملف فيديو أولاً."}), 400
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        return jsonify({"error": "صيغة الملف غير مدعومة."}), 415

    workdir = Path(tempfile.mkdtemp(prefix="lamine-analyze-"))
    source = workdir / f"source{suffix}"
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            return jsonify({"error": "الملف فارغ."}), 400
        info = run_probe(source)
        validate_video_dimensions(info)
        return jsonify({"status": "ok", "analysis": info})
    except subprocess.TimeoutExpired:
        return jsonify({"error": "تعذر تحليل الملف ضمن الوقت المحدد."}), 422
    except Exception:
        app.logger.exception("Video preflight analysis failed")
        return jsonify({"error": "تعذر قراءة بيانات الفيديو. تحقق من سلامة الملف."}), 422
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


@app.post("/inspect")
@single_render_slot
def inspect_source():
    upload = request.files.get("video")
    rights_status = request.form.get("rights_status", "")
    contribution = request.form.get("contribution", "")
    if not upload or not upload.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة.")
        return redirect(url_for("index"))

    workdir = Path(tempfile.mkdtemp(prefix="lamine-inspect-"))
    source = workdir / f"source{suffix}"
    report = workdir / "lamine_provenance_report.json"
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            raise ValueError("empty upload")
        info = run_probe(source)
        validate_video_dimensions(info)
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        info["file_name"] = secure_filename(upload.filename)
        info["sha256"] = digest.hexdigest()
        info["size_bytes"] = source.stat().st_size
        manifest = build_provenance_manifest(
            info, rights_status=rights_status, contribution=contribution,
            added_assets=[]
        )
        report.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        response = send_file(report, as_attachment=True,
                             download_name="lamine_provenance_report.json",
                             mimetype="application/json")
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        return response
    except ValueError as exc:
        flash(str(exc))
    except Exception:
        app.logger.exception("Source inspection failed")
        flash("تعذر فحص المصدر أو إنشاء التقرير.")
    shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))


@app.post("/process")
@single_render_slot
def process():
    upload = request.files.get("video")
    profile_key = request.form.get("profile", "auto")
    if not upload or not upload.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة. استخدم MP4 أو MOV أو MKV أو WEBM أو AVI.")
        return redirect(url_for("index"))
    if profile_key not in PROFILES:
        profile_key = "auto"

    job = uuid.uuid4().hex
    workdir = Path(tempfile.mkdtemp(prefix="lamine-video-"))
    source = workdir / f"source{suffix}"
    output = workdir / "lamine_processed.mp4"
    success = False
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            raise ValueError("empty upload")
        original = run_probe(source)
        validate_video_dimensions(original)
        if original["video_streams"] != 1 or original["subtitle_streams"] or original["other_streams"]:
            flash("يحتوي الملف على مسارات إضافية أو ترجمات. أوقف المحرك التحويل حتى لا يفقد جزءاً من المحتوى.")
            return redirect(url_for("index"))

        # Refuse conversions that would silently downgrade HDR/10-bit source material.
        if original["hdr"]:
            flash("اكتشف المحرك فيديو HDR أو 10-bit. أوقف التحويل لحماية الألوان والتدرج؛ دعم هذا النوع يحتاج مسار ترميز متخصصاً.")
            return redirect(url_for("index"))

        profile = choose_auto_profile(original) if profile_key == "auto" else PROFILES[profile_key]
        command = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-filter_threads", "1", "-filter_complex_threads", "1", "-threads", "1",
            "-probesize", "5M", "-analyzeduration", "5M", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", profile["preset"], "-crf", profile["crf"],
            "-threads", "1", "-x264-params", "rc-lookahead=5:sync-lookahead=0:threads=1",
            "-pix_fmt", "yuv420p", "-fps_mode", "passthrough",
            *(["-c:a", "copy"] if original.get("audio_codec") == "aac" else ["-c:a", "aac", "-b:a", "128k"]),
            "-map_metadata", "0", "-map_chapters", "0",
            "-max_muxing_queue_size", "2048", "-movflags", "+faststart",
            str(output)
        ]
        subprocess.run(command, capture_output=True, text=True, timeout=3600, check=True)
        if not output.exists() or output.stat().st_size == 0:
            raise RuntimeError("FFmpeg produced no output")

        processed = run_probe(output)
        # Verify that the essential visual timeline geometry was not altered.
        if (processed["width"], processed["height"]) != (original["width"], original["height"]):
            raise RuntimeError("Output dimensions differ from source")
        if original["duration"] and abs(processed["duration"] - original["duration"]) > max(1.0, original["duration"] * 0.01):
            raise RuntimeError("Output duration differs from source")

        success = True
        response = send_file(
            output, as_attachment=True, download_name="lamine_processed_video.mp4",
            mimetype="video/mp4"
        )
        response.headers["X-Lamine-Engine"] = "faithful-encoding-v2"
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        app.logger.info(
            "Processed job=%s profile=%s source_mb=%.2f output_mb=%.2f "
            "resolution=%sx%s audio_tracks=%s duration=%.2fs",
            job, profile["label"], original["size_mb"], processed["size_mb"],
            processed["width"], processed["height"], processed["audio_streams"], processed["duration"]
        )
        return response
    except subprocess.TimeoutExpired:
        app.logger.warning("Processing timed out for job %s", job)
        flash("استغرقت المعالجة وقتاً أطول من الحد المسموح. جرّب ملفاً أقصر أو أصغر.")
    except Exception:
        app.logger.exception("Video processing failed for job %s", job)
        flash("تعذرت المعالجة أو فشل فحص سلامة الناتج. لم يتم تسليم ملف غير متحقق منه.")
    finally:
        source.unlink(missing_ok=True)
        if not success:
            shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))




def _source_metadata(source):
    info = run_probe(source)
    validate_video_dimensions(info)
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    info["file_name"] = source.name
    info["sha256"] = digest.hexdigest()
    info["size_bytes"] = source.stat().st_size
    return info


def _json_download(payload, filename, prefix):
    workdir = Path(tempfile.mkdtemp(prefix=prefix))
    report = workdir / filename
    report.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    response = send_file(report, as_attachment=True, download_name=filename,
                         mimetype="application/json")
    response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
    return response


@app.post("/plan")
@single_render_slot
def create_editorial_plan():
    upload = request.files.get("video")
    if not upload or not upload.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة.")
        return redirect(url_for("index"))
    workdir = Path(tempfile.mkdtemp(prefix="lamine-plan-"))
    source = workdir / f"source{suffix}"
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            raise ValueError("empty upload")
        info = _source_metadata(source)
        info["file_name"] = secure_filename(upload.filename)
        plan = build_editorial_plan(
            info, title=request.form.get("title", ""),
            objective=request.form.get("objective", ""),
            audience=request.form.get("audience", ""),
            narration=request.form.get("narration", ""),
            source_notes=request.form.get("source_notes", ""),
        )
        return _json_download(plan, "lamine_editorial_plan.json", "lamine-plan-export-")
    except ValueError as exc:
        flash(str(exc))
    except Exception:
        app.logger.exception("Editorial plan generation failed")
        flash("تعذر إنشاء الخطة التحريرية.")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))


@app.post("/timeline")
@single_render_slot
def create_timeline():
    upload = request.files.get("video")
    if not upload or not upload.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة.")
        return redirect(url_for("index"))
    workdir = Path(tempfile.mkdtemp(prefix="lamine-timeline-"))
    source = workdir / f"source{suffix}"
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            raise ValueError("empty upload")
        info = _source_metadata(source)
        info["file_name"] = secure_filename(upload.filename)
        segments = []
        for index in range(1, 13):
            kind = request.form.get(f"type_{index}", "").strip()
            if not kind:
                continue
            segments.append({
                "start": request.form.get(f"start_{index}", ""),
                "end": request.form.get(f"end_{index}", ""),
                "type": kind,
                "title": request.form.get(f"title_{index}", ""),
                "notes": request.form.get(f"notes_{index}", ""),
            })
        plan = build_timeline(info, segments)
        return _json_download(plan, "lamine_timeline_edl.json", "lamine-timeline-export-")
    except ValueError as exc:
        flash(str(exc))
    except Exception:
        app.logger.exception("Timeline generation failed")
        flash("تعذر إنشاء مخطط التوقيت.")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))



@app.post("/render")
@single_render_slot
def render_editorial_video():
    upload = request.files.get("video")
    if not upload or not upload.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))
    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة.")
        return redirect(url_for("index"))

    workdir = Path(tempfile.mkdtemp(prefix="lamine-render-"))
    source = workdir / f"source{suffix}"
    output = workdir / "lamine_editorial_render.mp4"
    try:
        upload.save(source)
        if source.stat().st_size == 0:
            raise ValueError("empty upload")
        info = run_probe(source)
        validate_video_dimensions(info)
        if float(info.get("duration", 0)) > 300:
            raise ValueError("المرحلة الأولى تدعم فيديو لا تتجاوز مدته خمس دقائق.")
        if info.get("video_streams", 1) > 1:
            raise ValueError("يحتوي المصدر أكثر من مسار فيديو. أوقف التركيب حتى لا يُسقط المحرك مساراً إضافياً.")
        if info.get("hdr", False):
            raise ValueError("هذا المصدر HDR أو 10-bit. أوقف التركيب لحماية معلومات الألوان؛ يلزم مسار معالجة متخصص.")
        if info.get("audio_streams", 0) > 1 or info.get("subtitle_streams", 0) or info.get("other_streams", 0):
            raise ValueError("هذا المصدر يحتوي مسارات صوتية متعددة أو ترجمة أو بيانات إضافية. أوقف التركيب حتى لا تُفقد.")
        segments = []
        for index in range(1, 13):
            kind = request.form.get(f"type_{index}", "").strip()
            if not kind:
                continue
            segments.append({
                "start": request.form.get(f"start_{index}", ""),
                "end": request.form.get(f"end_{index}", ""),
                "type": kind,
                "title": request.form.get(f"title_{index}", ""),
                "notes": request.form.get(f"notes_{index}", ""),
            })
        timeline = build_timeline(info, segments)
        render_segments = []
        for item in timeline["segments"]:
            item = dict(item)
            if item["type"] in {"image", "voiceover"}:
                asset = request.files.get(f"asset_{item['order']}")
                if not asset or not asset.filename:
                    raise ValueError(f"يرجى إرفاق ملف الإضافة للعنصر: {item['title']}")
                asset_suffix = Path(secure_filename(asset.filename)).suffix.lower()
                allowed_assets = (
                    {".png", ".jpg", ".jpeg", ".webp"} if item["type"] == "image"
                    else {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
                )
                if asset_suffix not in allowed_assets:
                    raise ValueError("امتداد ملف الإضافة لا يطابق نوع العنصر.")
                asset_path = workdir / f"asset_{item['order']}{asset_suffix}"
                asset.save(asset_path)
                if not asset_path.is_file() or asset_path.stat().st_size == 0:
                    raise ValueError("ملف الإضافة فارغ أو تعذر حفظه.")
                asset_size = asset_path.stat().st_size
                asset_limit = (
                    MAX_IMAGE_ASSET_BYTES if item["type"] == "image"
                    else MAX_VOICEOVER_ASSET_BYTES
                )
                if asset_size > asset_limit:
                    limit_mb = asset_limit // (1024 * 1024)
                    raise ValueError(
                        f"حجم ملف الإضافة يتجاوز الحد المسموح ({limit_mb} ميغابايت)."
                    )
                item["asset_path"] = str(asset_path)
            render_segments.append(item)
        render_editorial_timeline(source, output, render_segments)
        rendered = run_probe(output)
        if rendered.get("video_streams", 1) != 1:
            raise ValueError("الناتج لا يحتوي مسار فيديو واحداً سليماً؛ أوقف المحرك تسليمه.")
        if rendered.get("hdr", False):
            raise ValueError("تعذر التحقق من خصائص الألوان في الناتج؛ أوقف المحرك تسليمه.")
        if rendered.get("subtitle_streams", 0) or rendered.get("other_streams", 0):
            raise ValueError("يحتوي الناتج مسارات إضافية غير متوقعة؛ أوقف المحرك تسليمه.")
        if (rendered["width"], rendered["height"]) != (info["width"], info["height"]):
            raise ValueError("تغيّرت أبعاد الفيديو أثناء التركيب؛ أوقف المحرك تسليم الناتج.")
        if info["duration"] and abs(rendered["duration"] - info["duration"]) > max(1.0, info["duration"] * 0.01):
            raise ValueError("مدة الناتج لا تطابق مدة المصدر.")
        expected_audio = 1 if info.get("audio_streams", 0) or any(
            item["type"] == "voiceover" for item in render_segments
        ) else 0
        if rendered.get("audio_streams", 0) != expected_audio:
            raise ValueError("فشل التحقق من المسار الصوتي في الفيديو الناتج.")
        response = send_file(
            output, as_attachment=True, download_name="lamine_editorial_video.mp4",
            mimetype="video/mp4"
        )
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        return response
    except ValueError as exc:
        flash(str(exc))
    except Exception:
        app.logger.exception("Editorial video rendering failed")
        flash("تعذر تركيب الفيديو. راجع سجل المعالجة أو جرّب ملفاً أقصر.")
    shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))



if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
