# LAMINE VIDEO ENGINE — MVP

واجهة ويب أولية لمعالجة الفيديو عبر FFmpeg.

## ما الذي يفعله؟
- يستقبل ملفات MP4 / MOV / MKV / WEBM / AVI / M4V.
- يعيد ترميز الفيديو إلى H.264 وAAC بصيغة MP4.
- يهيئ الملف للتشغيل السريع عبر الإنترنت.
- يزيل البيانات الوصفية غير الضرورية.

**مهم:** هذا ليس أداة لتجاوز YouTube Content ID أو إخفاء مصدر محتوى محمي. تغيير الترميز أو البيانات الوصفية لا يمنع التعرف على المحتوى ولا يمنح حق نشره.

## تشغيل محلياً
1. ثبّت Python 3.12 وFFmpeg.
2. نفّذ:
   ```bash
   pip install -r requirements.txt
   python app.py
   ```
3. افتح `http://localhost:10000`.

## النشر على Render
المشروع يحتوي على Dockerfile و`render.yaml`. اربط مستودع GitHub في Render، ثم أنشئ Web Service من المستودع. لا تنشر ملفات الفيديو أو المخرجات إلى GitHub.
