# LAMINE VIDEO ENGINE

محرك ويب لإعادة ترميز الفيديو مع فحوصات سلامة تمنع تسليم ناتج معروف بأنه فقد خصائص أساسية من المصدر.

## الوظائف الحالية
- استقبال MP4 وMOV وMKV وWEBM وAVI وM4V، بحد رفع 200 MiB.
- تحليل الدقة والمدة والترميز ومعدل الإطارات والمسارات الصوتية وخصائص HDR.
- إعادة ترميز فيديو SDR أحادي المسار إلى H.264 داخل MP4.
- تمرير معدل الإطارات كما هو عبر `-fps_mode passthrough`، وعدم تغيير أبعاد الفيديو.
- تضمين المسارات الصوتية المتعددة المتاحة في المصدر وإعادة ترميزها إلى AAC.
- الاحتفاظ ببيانات الملف الوصفية والفصول عند دعمها في حاوية MP4.
- فحص أبعاد ومدة الناتج قبل إتاحة التنزيل.
- رفض ملفات HDR/10-bit أو ملفات ذات مسارات ترجمة/بيانات إضافية أو أكثر من مسار فيديو، بدلاً من إسقاط هذه العناصر بصمت.
- ترويسات أمان HTTP أساسية واختبارات آلية عبر GitHub Actions.

## حدود مهمة
- إعادة الترميز ليست عملية عديمة الفقد؛ H.264 مع CRF يوازن الجودة والحجم وقد يغير تفاصيل الصورة بدرجة ما.
- الصوت يعاد ترميزه إلى AAC؛ لا توجد مطابقة بتّية للصوت الأصلي.
- لا يدعم هذا الإصدار حفظ مسارات الترجمة أو المرفقات أو المسارات غير المرئية؛ لذلك يرفض الملفات التي تحتوي عليها.
- لا يدعم HDR/10-bit في مسار التحويل الحالي، ويوقف هذه الملفات لحماية خصائص الألوان.
- لا يوجد حتى الآن نظام طوابير أو تخزين دائم أو استئناف للمهام. الطلبات الطويلة قد تتأثر بحدود استضافة Render المجانية.
- لا يضمن المحرك قبول YouTube للفيديو أو تجاوز Content ID أو تغيير تصنيف المحتوى المعاد استخدامه. حقوق الاستخدام مستقلة تماماً عن الترميز.

## الاختبار محلياً
المتطلبات: Python 3.12 وFFmpeg.

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python app.py
```

افتح `http://localhost:10000`.

## النشر
المشروع يحتوي على Dockerfile وrender.yaml. إعدادات Render الحالية تستخدم الخطة المجانية والنشر التلقائي معطل؛ لا تنشر تغييرات الفرع التجريبي إلى الخدمة الحية قبل مراجعة نتائج الاختبارات وتجربة ملفات فعلية.

لا تحفظ ملفات المستخدمين أو مخرجاتهم في GitHub.

## Originality Studio — المرحلة التأسيسية
- يتيح المسار `/inspect` فحص ملف المصدر وإخراج تقرير JSON قابل للتنزيل.
- يتضمن التقرير بصمة SHA-256 للملف وخصائصه التقنية وتصريح المستخدم عن أساس الاستخدام ووصفاً لمساهمته التحريرية.
- التصريح ليس تحققاً قانونياً، ولا يثبت الملكية أو الترخيص.
- التقرير يوثق معلومات المصدر والإضافات المعلنة فقط؛ ولا يغيّر بصمة الفيديو ولا يتنبأ بنتيجة Content ID أو مراجعة تحقيق الربح.
- واجهة الاستوديو منفصلة عن مسار إعادة الترميز حتى لا يتغير سلوك المعالجة الأساسية دون اختبارات.

### الخطوة التالية
بناء محرر إنتاج فعلي لإضافة مواد أنشأها المستخدم (تعليق صوتي، بطاقات شرح، فصول ومراجع) بعد معاينة صريحة، ثم التحقق من استمرار وجود المادة المصدرية وعدم حذفها دون قصد.


## Editorial Studio — planning stage
- يوفر المسار `/plan` نموذجاً لإعداد موجز إنتاج تحريري مرتبط بملف المصدر.
- يتضمن الموجز الهدف والجمهور ونص التعليق الأصلي وملاحظات المصادر والحقوق.
- يرفق المحرك بصمة SHA-256 وخصائص المصدر، ويصدر خطة JSON من أربعة أقسام: افتتاحية، مادة مصدرية، تحليل أصلي، وخاتمة.
- هذه المرحلة تنشئ خطة إنتاج فقط؛ لا تنفذ المونتاج أو تركيب الصوت والرسوم داخل الفيديو بعد.
- لا يثبت الموجز ملكية المادة أو الإذن باستخدامها، ولا يضمن قبول المنصات أو تحقيق الربح.


## Timeline Editor — EDL planning
- يوفر المسار `/timeline` نموذجاً لتحديد حتى خمسة عناصر تحريرية ضمن توقيت المصدر بالثواني.
- أنواع العناصر: تعليق صوتي، بطاقة عنوان، صورة توضيحية، فصل، وشرح بصري.
- يتحقق الخادم من صلاحية التوقيت، ووقوعه داخل مدة المصدر، وعدم تداخل العناصر.
- يصدر ملف JSON بصيغة Edit Decision List يتضمن بصمة المصدر وترتيب العناصر ومددها.
- أصبح مخطط التوقيت مدخلاً لمحرك تركيب فعلي محدود: عناوين عربية، صور مرفوعة، وتعليقات صوتية مرفوعة.
- لا تُقبل الملفات كدليل ملكية، ولا يثبت مخطط التحرير حق استخدام المصدر أو الأصول الإضافية.

## First-stage editorial rendering

The Timeline Editor now offers a limited FFmpeg render action for creator-authored Arabic title cards, chapter labels, and short explanatory overlays. It uses an ASS subtitle layer with Noto Arabic fonts, keeps the original video duration and frame dimensions, maps the source audio when present, and exports an MP4. This is a real render stage, not a promise of platform originality or copyright clearance.

The first render stage is intentionally limited to source videos up to five minutes. It supports Arabic text overlays, one uploaded still image per image segment, and one uploaded voiceover file per voiceover segment. Assets are synchronized to the segment start/end times. The app rejects sources with multiple audio tracks, subtitles, or other auxiliary streams rather than silently dropping them. Rendered MP4 files are probed again for dimensions, duration, and audio-track integrity before download. The engine does not add invisible frames, distort source media, or attempt to bypass automated copyright matching.

CI includes a synthetic FFmpeg integration test that checks the rendered MP4's video and audio streams, dimensions, and duration.

Supported added-asset formats: PNG/JPG/JPEG/WEBP images and MP3/WAV/M4A/AAC/OGG voiceover audio. Each addition must be supplied by the creator or used with appropriate permission. The current interface provides five timeline rows; the underlying planner accepts up to twelve.
