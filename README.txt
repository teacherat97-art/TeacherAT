# TeacherAT Pro Platform

## التشغيل المحلي

1. فك الضغط وافتح مجلد المشروع في Visual Studio Code.
2. أنشئ/فعّل بيئة Python افتراضية.
3. ثبّت جميع الاعتماديات:

```bash
python -m pip install -r requirements.txt
```

4. للتجربة المحلية بدون Vercel يستخدم المشروع SQLite والتخزين الخاص المحلي تلقائياً.
5. شغّل:

```bash
python app.py
```

6. افتح `http://127.0.0.1:5000`.

للإنتاج على Vercel اقرأ `VERCEL_DEPLOYMENT_AR.md`. لا تستخدم SQLite أو التخزين المحلي كحل إنتاجي على Vercel.

---

## بيانات الإدارة والتواصل

بيانات الإنتاج الحساسة وإعدادات التواصل تضبط من Environment Variables كما هو موضح في `.env.example`. لا تضع كلمة مرور المدير أو مفاتيح Zoom أو قاعدة البيانات داخل الكود.

---

## هيكل البيانات الجديد

النظام يعتمد هذا المسار:

```text
data/
  grade3/
    english/
      term1/
        unit1.json
      term2/
      term3/
```

أي:

```text
السنة ← المادة ← الفصل ← الوحدة ← الدروس
```

---

## كيف تضيف وحدة جديدة دون تعديل app.py؟

مثال: إضافة وحدة في الإنجليزية، السنة الثالثة، الفصل الأول:

1. ادخل إلى:

```text
data/grade3/english/term1/
```

2. أنشئ ملفاً جديداً:

```text
unit1.json
```

3. اكتب الوحدة بهذا الشكل:

```json
{
  "schema_version": "teacherat_unit_v2",
  "unit_id": "unit1",
  "unit_order": 1,
  "unit_title_ar": "عنوان الوحدة بالعربية",
  "unit_title_en": "Unit Title",
  "lessons": [
    {
      "lesson_id": "lesson1",
      "lesson_order": 1,
      "lesson_title_ar": "عنوان الدرس بالعربية",
      "lesson_title_en": "Lesson Title",
      "alpha_state": "lesson",
      "vocabulary": [],
      "structures": [],
      "reading": {},
      "speaking": {"title_ar": "تدرب على الكلام", "items": []},
      "exercises": {
        "multiple_choice": [],
        "true_false": [],
        "fill_blanks": []
      }
    }
  ]
}
```

4. أعد تشغيل الموقع فقط. لا تعدل app.py.

---

## حالات Alpha AT

يمكن استعمال هذه الحالات داخل كل درس:

```text
welcome
guide
lesson
quiz
success
try_again
```

مثال داخل الدرس:

```json
"alpha_state": "lesson"
```

---

## ملاحظة مهمة

النظام يقرأ ملفات JSON تلقائياً من المجلدات، لذلك أنت كصانع محتوى تضيف الدروس فقط في مكانها الصحيح.