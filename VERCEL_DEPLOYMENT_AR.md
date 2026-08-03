# TeacherAT — نسخة Vercel Production

هذه النسخة أعيد تجهيزها للعمل على Vercel بدون Render.

## ما يعتمد عليه الإنتاج

- Flask 3 / Python 3.12
- PostgreSQL عبر `DATABASE_URL` (إجباري داخل Vercel)
- Vercel Blob **Private** للملفات الجديدة (CV، وصولات الدفع، ملفات الدروس)
- Zoom Server-to-Server OAuth للحصص المباشرة
- الدفع الحالي: تحويل RIP + رفع الوصل + قبول/رفض يدوي من المدير

## قبل أول نشر

1. أنشئ PostgreSQL واربطه بالمشروع.
2. أنشئ Vercel Blob Store واجعله **Private** واربطه بالمشروع.
3. اضبط جميع متغيرات `.env.example` في Vercel Environment Variables.
4. اجعل `SECRET_KEY` عشوائياً وطويلاً، و`ADMIN_PASSWORD` 12 حرفاً على الأقل.
5. في Zoom أنشئ Server-to-Server OAuth App وأدخل:
   - `ZOOM_ACCOUNT_ID`
   - `ZOOM_CLIENT_ID`
   - `ZOOM_CLIENT_SECRET`
   - `ZOOM_HOST_USER_ID` (بريد المضيف أو User ID الفعلي)

## نقل البيانات الحالية من SQLite إلى PostgreSQL

نفّذ محلياً بعد وضع `DATABASE_URL`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`:

```bash
python migrate_sqlite_to_postgres.py
```

الأداة تنشئ الجداول، تنقل البيانات الحالية، تضبط sequences، ثم تستبدل كلمة مرور المدير القديمة بكلمة `ADMIN_PASSWORD` الإنتاجية.

إذا أردت قاعدة جديدة فارغة بدلاً من نقل البيانات:

```bash
python init_db.py
python create_admin.py
```

## فحص ما بعد النشر

بعد تسجيل الدخول كمدير افتح:

```text
/admin/system-status
```

يجب أن ترى:

- PostgreSQL: يعمل
- Private Blob: جاهز
- Zoom: جميع المتغيرات موجودة
- Vercel runtime: يعمل داخل Vercel

واختبر كذلك:

1. تسجيل تلميذ جديد وتسجيل الدخول/الخروج.
2. تسجيل أستاذ ورفع CV ثم قبول الأستاذ من المدير.
3. إنشاء دورة للأستاذ ضمن مستوياته ومواده الموافق عليها فقط.
4. إنشاء اجتماع Zoom تجريبي.
5. إرسال طلب اشتراك من طالب ورفع وصل دفع ثم قبوله من المدير.
6. فتح درس مجاني، ثم درس Premium بحساب غير مشترك ومشترك للتأكد من الصلاحيات.

## ملاحظة مهمة حول رفع الملفات

طلبات Vercel Functions لها حد لحجم body. لذلك ضبطت الرفع عبر Flask عند حوالي 4MB لتفادي 413. هذا مناسب لوصولات الدفع وCV والصور/PDF الصغيرة. الفيديوهات الكبيرة يجب رفعها مباشرة إلى مخزن وسائط/Blob بطريقة client upload قبل اعتمادها في الإنتاج بدلاً من تمريرها عبر Flask Function.

## ما ليس موجوداً عمداً

- لا يوجد Render ولا إعدادات أو روابط تخص Render.
- `render_template()` داخل Flask لا علاقة له بخدمة Render.com ولا يجب حذفه.
- لا يوجد Google Meet؛ نظام الحصص المباشرة في هذه النسخة هو Zoom.
- لا توجد بوابة دفع بطاقات آلية؛ الدفع هو RIP مع مراجعة الوصل من المدير.
