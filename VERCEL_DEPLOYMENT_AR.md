# TeacherAT — نشر نسخة الإنتاج على Vercel

هذه النسخة تستخدم Flask / Python مع PostgreSQL وVercel Blob الخاص، والحصص المباشرة عبر Google Meet.

## متطلبات الإنتاج
- Python 3.12 وFlask.
- PostgreSQL عبر `DATABASE_URL`.
- Vercel Blob خاص، مع أحد خيارَي المصادقة:
  - **OIDC (الموصى به للمتاجر المرتبطة حديثًا)**: عند ربط متجر Blob بمشروع Vercel تُضاف تلقائيًا `BLOB_STORE_ID` ويُحقن `VERCEL_OIDC_TOKEN` وقت التشغيل.
  - **توكن يدوي**: `BLOB_READ_WRITE_TOKEN` (يُضاف عند اختياره أثناء الربط أو يدويًا في Environment Variables).
- Google OAuth + Google Meet API للحصص المباشرة.
- الدفع الحالي: تحويل RIP + رفع الوصل + مراجعة الإدارة.

## متغيرات البيئة الأساسية
انسخ أسماء المتغيرات من `.env.example` إلى Vercel Environment Variables. لا ترفع ملف `.env` الحقيقي إلى Git أو ZIP عام.

الأهم: `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `DATABASE_URL`, `STORAGE_BACKEND=vercel_blob`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`، إضافة إلى مصادقة Vercel Blob: إمّا `BLOB_READ_WRITE_TOKEN` أو (`BLOB_STORE_ID` + `VERCEL_OIDC_TOKEN` — والثاني يُحقن تلقائيًا من Vercel).

حد رفع الملفات يتحكم به `MAX_UPLOAD_BYTES` (الافتراضي 8 ميغابايت = `8388608`، ويُعرض الحد تلقائيًا للمستخدم في نموذج الدفع وعند تجاوزه).

السعر المعتمد للمحتوى هو 1000 دج/شهر، وللحصة المباشرة 2000 دج/شهر. الجمع بينهما = 3000 دج/شهر.

## دورة الإنجليزية التفاعلية A0-C2
- ملف الدورة `data/english_foundation/teacherat_a0_c2.html` يُقدَّم عبر `/english-foundation/curriculum`، وليس من مجلد `static` العام.
- الوصول يحتاج اشتراكًا خادميًا بقيمة 1000 دج لمدة 31 يومًا بعد مراجعة وصل الدفع؛ حسابات المدير تتجاوز الاشتراك.
- أبقِ ملف الدورة ضمن ملفات النشر، واختبر المسار بحساب مدير، وحساب باشتراك نشط، وحساب دون اشتراك بعد كل نشر.

## Google Meet
في Google Cloud:
1. فعّل Google Meet REST API.
2. أنشئ OAuth Client مناسبًا لتطبيق الويب.
3. أضف Redirect URI المطابق تمامًا لقيمة `GOOGLE_REDIRECT_URI`.
4. ضع Client ID وClient Secret في Vercel فقط.
5. كل أستاذ يربط حساب Google الخاص به من لوحة الأستاذ قبل إنشاء أول حصة.

## قاعدة البيانات
لا تعِد تهيئة قاعدة الإنتاج عند كل نشر. إذا كانت قاعدة PostgreSQL الحالية تعمل وتحتوي المستخدمين والاشتراكات، اترك `DATABASE_URL` كما هو وانشر الكود فقط.

لإنشاء قاعدة جديدة فقط استخدم أدوات التهيئة الموجودة بالمشروع. نقل SQLite إلى PostgreSQL مطلوب فقط عند الانتقال لأول مرة من قاعدة محلية قديمة.

## بعد النشر
افتح `/admin/system-status` وتأكد من:
- PostgreSQL يعمل.
- Private Blob جاهز.
- إعدادات Google Meet مكتملة.
- التطبيق يعمل داخل Vercel.

ثم اختبر: تسجيل الدخول، طالب وأستاذ، رفع CV، رفع وصل دفع، درس مجاني وPremium، الأداة التعليمية، الألعاب التعليمية، وربط Google وإنشاء Meet تجريبي.

## الملفات المستثناة من ZIP
المجلدات/الملفات التي استُبعدت عمدًا من النسخة المرسلة للمراجعة مثل `.git`, `__pycache__`, البيئات الافتراضية، caches، `private_uploads` المحلية، `.env` الحقيقي، وأي ZIP قديم ليست مطلوبة لاستبدال كود الإنتاج. لا تحذف بيانات Vercel/PostgreSQL/Blob الموجودة على الإنترنت عند نشر هذه النسخة.
