import json
import logging
import os
import secrets
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from flask import Flask, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
logging.basicConfig(level=logging.INFO)

ALLOWED = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
PROFILES = {
    "auto": {"label": "ذكي تلقائي"},
    "balanced": {"crf": "20", "preset": "medium", "label": "متوازن"},
    "quality": {"crf": "17", "preset": "slow", "label": "جودة عالية"},
    "compact": {"crf": "25", "preset": "medium", "label": "حجم أصغر"},
}


def run_probe(path):
    command = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,width,height,bit_rate,avg_frame_rate",
        "-of", "json", str(path)
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=True)
    data = json.loads(result.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    if not video:
        raise ValueError("No video stream found")
    return {
        "duration": round(float(fmt.get("duration") or 0), 1),
        "size_mb": round(int(fmt.get("size") or path.stat().st_size) / 1048576, 2),
        "format": fmt.get("format_name", "غير معروف"),
        "video_codec": video.get("codec_name", "غير معروف"),
        "audio_codec": audio.get("codec_name", "لا يوجد"),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": video.get("avg_frame_rate", "غير معروف"),
    }


def choose_auto_profile(info):
    # Adaptive quality preset based on source dimensions; preserves source resolution.
    height = info.get("height", 0)
    if height >= 2160:
        return {"crf": "19", "preset": "medium", "label": "ذكي تلقائي · 4K"}
    if height >= 1080:
        return {"crf": "20", "preset": "medium", "label": "ذكي تلقائي · HD"}
    if height >= 720:
        return {"crf": "21", "preset": "medium", "label": "ذكي تلقائي · 720p"}
    return {"crf": "22", "preset": "fast", "label": "ذكي تلقائي · دقة منخفضة"}


@app.get("/health")
def health():
    return {"status": "ok"}, 200


@app.get("/")
def index():
    return render_template("index.html", profiles=PROFILES)


@app.post("/analyze")
def analyze():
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
        return jsonify({"status": "ok", "analysis": info})
    except subprocess.TimeoutExpired:
        return jsonify({"error": "تعذر تحليل الملف ضمن الوقت المحدد."}), 422
    except Exception:
        app.logger.exception("Video preflight analysis failed")
        return jsonify({"error": "تعذر قراءة بيانات الفيديو. تحقق من سلامة الملف."}), 422
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


@app.post("/process")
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
        profile = choose_auto_profile(original) if profile_key == "auto" else PROFILES[profile_key]
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", profile["preset"], "-crf", profile["crf"],
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1",
            str(output)
        ]
        subprocess.run(command, capture_output=True, text=True, timeout=3600, check=True)
        if not output.exists() or output.stat().st_size == 0:
            raise RuntimeError("FFmpeg produced no output")
        processed = run_probe(output)
        success = True
        response = send_file(
            output, as_attachment=True, download_name="lamine_processed_video.mp4",
            mimetype="video/mp4"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        app.logger.info(
            "Processed job=%s profile=%s source_mb=%.2f output_mb=%.2f",
            job, profile["label"], original["size_mb"], processed["size_mb"]
        )
        return response
    except subprocess.TimeoutExpired:
        app.logger.warning("Processing timed out for job %s", job)
        flash("استغرقت المعالجة وقتاً أطول من الحد المسموح. جرّب ملفاً أقصر أو أصغر.")
    except Exception:
        app.logger.exception("Video processing failed for job %s", job)
        flash("تعذرت معالجة الملف. قد يكون تالفاً أو غير مدعوم.")
    finally:
        source.unlink(missing_ok=True)
        if not success:
            shutil.rmtree(workdir, ignore_errors=True)
    return redirect(url_for("index"))


@app.errorhandler(413)
def too_large(_error):
    flash("حجم الملف يتجاوز الحد المسموح (200 ميغابايت).")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
