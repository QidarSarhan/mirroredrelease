# MirroredRelease

<p align="center"><img src="docs/banner.svg" alt="MirroredRelease banner"></p>

[English](README.md) · الإصدار العام الأول `v0.1.0` · ترخيص Apache-2.0

**تأكّد من أن النسخة التي ستنشرها تطابق الأصل.**

تقارن الأداة بين مجلدين محليين لملفات الإصدار، أو بين مجلد وملف بيان. تشمل المقارنة المسار النسبي والحجم وبصمة SHA-256 وأذونات POSIX. يتطلب التشغيل نظام Linux مع Python 3.11 وإمكانية قراءة معرّفات نقاط التركيب.

## تثبيت سريع

```bash
npx skills add QidarSarhan/mirroredrelease
```

## تجربة سريعة

شغّل الأمرين من جذر المستودع باستخدام ملفات التجربة المرفقة.

```sh
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage match
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage drift
```

تعطي تجربة التطابق النتيجة `IDENTICAL` (رمز الخروج 0). وتعطي تجربة الاختلاف النتيجة `MISMATCH` (رمز الخروج 3). عند إضافة `--output json` تظهر النتيجة في الحقل `status`، ويظهر نوع الاختلاف `CONTENT_MISMATCH` في `mismatches[0].type`. نسختا `widget.txt` متساويتان في الحجم ومختلفتان في البصمة. يحدّد مسؤول الإصدار النسخة المرجعية.

قارن النتائج مع [المخرجات المتوقعة](docs/demo/mirroredrelease-output.txt). استخدم نسخًا محلية ثابتة وخالية من الأسرار، واحفظ ملف البيان خارج المجلد المفحوص. قد تكشف أسماء الملفات والبصمات معلومات حساسة.

## التثبيت والتحقق

انسخ مجلد `skills/mirroredrelease/` كاملًا إلى [مسار التثبيت المناسب](README.md#install). لإنشاء الحزمة `dist/mirroredrelease-skill.zip` شغّل `python3 -I tools/build.py --dist`. اطلب تشغيل التجربتين صراحةً بعد التثبيت.

تتضمن إعدادات التكامل المستمر على Ubuntu مع Python 3.11 الأمرين التاليين.

```sh
python -I -W error -m unittest discover -s tests
python -I tools/build.py --check
```

[الأوامر وصيغ الملفات](skills/mirroredrelease/references/input-format.md) · [حدود الفحص](skills/mirroredrelease/references/limits.md) · [نتائج التحقق](https://github.com/QidarSarhan/mirroredrelease/actions/workflows/ci.yml)
