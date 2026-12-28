import os
import uuid
import subprocess
from pathlib import Path
from flask import Flask, render_template, request, send_file, flash, redirect, url_for

BASE = Path(__file__).resolve().parent
UPLOADS = BASE / "uploads"
OUTPUTS = BASE / "outputs"
UPLOADS.mkdir(exist_ok=True)
OUTPUTS.mkdir(exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-in-production")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
ALLOWED = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/process")
def process():
    f = request.files.get("video")
    if not f or not f.filename:
        flash("اختر ملف فيديو أولاً.")
        return redirect(url_for("index"))

    suffix = Path(f.filename).suffix.lower()
    if suffix not in ALLOWED:
        flash("صيغة الملف غير مدعومة.")
        return redirect(url_for("index"))

    job = uuid.uuid4().hex
    source = UPLOADS / f"{job}{suffix}"
    output = OUTPUTS / f"{job}_processed.mp4"
    f.save(source)

    # Standard compatibility/quality re-encode. This is not a Content ID bypass.
    cmd = [
        "ffmpeg", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-map_metadata", "-1",
        str(output)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if result.returncode != 0 or not output.exists():
            raise RuntimeError(result.stderr[-1800:])
    except Exception as exc:
        source.unlink(missing_ok=True)
        output.unlink(missing_ok=True)
        flash("تعذرت معالجة الفيديو. تأكد من تثبيت FFmpeg وأن الملف سليم.")
        app.logger.exception("FFmpeg processing failed: %s", exc)
        return redirect(url_for("index"))
    finally:
        source.unlink(missing_ok=True)

    return send_file(output, as_attachment=True, download_name="lamine_processed_video.mp4")

@app.errorhandler(413)
def too_large(_):
    flash("حجم الملف أكبر من الحد المسموح (500 ميغابايت).")
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
