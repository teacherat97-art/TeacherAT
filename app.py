from __future__ import annotations

import difflib
import hashlib
import json
import unicodedata
import os
import re
import secrets
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
from types import SimpleNamespace
from datetime import datetime, timedelta
from io import BytesIO
import logging
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote
from dotenv import load_dotenv
from werkzeug.utils import secure_filename
from sqlalchemy import text, or_, inspect
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from flask import Flask, render_template, request, redirect, url_for, send_file, abort, session, jsonify
from flask_login import LoginManager, current_user, login_required, login_user, logout_user

from models import db, User, StudentProfile, TeacherProfile, Course, Enrollment, ZoomMeeting, SubscriptionRequest, ContentGrade, ContentStream, ContentSubject, ContentTerm, ContentUnit, ContentLesson, LessonFile, ContentDeletionRequest, PasswordResetRequest, BoardItem, ScheduleSlot, AccessRule, AccessUsage, PreservedLessonEntitlement, EducationalAccessRequest, PeakRaceActivationCode
from db_config import database_uri
from security_utils import configure_security
from storage_service import save_private_upload, read_private_reference, delete_private_reference, StorageError, storage_status
from google_meet_service import (
    GoogleMeetError,
    google_configured,
    build_google_authorization_url,
    exchange_code_for_refresh_token,
    encrypt_refresh_token,
    decrypt_refresh_token,
    create_google_meet_space,
    revoke_google_token,
)

app = Flask(__name__)
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv()

app.config["SQLALCHEMY_DATABASE_URI"] = database_uri()
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
_secret_key = os.getenv("SECRET_KEY")
_is_production = bool(
    os.getenv("VERCEL")
    or os.getenv("PRODUCTION")
    or (os.getenv("FLASK_ENV") or "").strip().lower() == "production"
    or (os.getenv("APP_ENV") or "").strip().lower() == "production"
)
if not _secret_key:
    if _is_production:
        raise RuntimeError("SECRET_KEY is required in production.")
    _secret_key = "local-development-only-change-me"
app.config["SECRET_KEY"] = _secret_key
# Vercel Functions have a request body limit. Keep server uploads below it.
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_BYTES", str(8 * 1024 * 1024)))
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}

DATA_DIR = BASE_DIR / "data"
CONFIG_DIR = BASE_DIR / "config"
CATALOG_FILE = DATA_DIR / "catalog.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
ADMIN_EMAIL_INTERNAL = os.getenv("ADMIN_EMAIL", "teacherat97@gmail.com").strip().lower()
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

CONTENT_SUBSCRIPTION_PRICE_DZD = 1000
LIVE_SUBSCRIPTION_PRICE_DZD = 2000
SUBSCRIPTION_DURATION_DAYS = 31
FOUNDATION_COURSE_ACCESS_ID = "english_foundation_a0_c2"

CONTENT_PRICE_LABEL = f"{CONTENT_SUBSCRIPTION_PRICE_DZD} دينار شهرياً"
LIVE_PRICE_LABEL = f"{LIVE_SUBSCRIPTION_PRICE_DZD} دينار شهرياً لكل مادة"

TEACHERAT_BENEFICIARY = os.getenv("TEACHERAT_BENEFICIARY", "ABDELBASSET BACHIRI")
TEACHERAT_RIP = os.getenv("TEACHERAT_RIP", "00799999002263427694")
TEACHERAT_WHATSAPP = os.getenv("TEACHERAT_WHATSAPP", "+213559462344")
TEACHERAT_EMAIL = os.getenv("TEACHERAT_EMAIL", "abdelbassetbachiri@gmail.com")
ALLOWED_PAYMENT_EXTENSIONS = {
    "jpg", "jpeg", "png", "webp", "gif", "bmp",
    "heic", "heif", "tif", "tiff",
    "pdf", "doc", "docx", "txt",
}
BLOCKED_PAYMENT_EXTENSIONS = {
    "exe", "bat", "cmd", "com", "scr", "msi", "ps1", "sh", "bash",
    "py", "js", "vbs", "jar", "dll", "php", "html", "htm", "svg", "lnk",
}

# Public TeacherAT Windows notebook catalogue. This is presentation data only;
# it deliberately does not introduce a product table or alter subscription logic.
TEACHER_AT_RELEASE_DOWNLOAD_BASE = "https://github.com/teacherat97-art/TeacherAT/releases/download/v1.0.0"
_TEACHER_AT_RELEASE_SPECS = (
    {
        "key": "primary_teacher",
        "audience": "teacher",
        "stage": "primary",
        "grade_codes": ("3AP", "4AP", "5AP"),
        "label_ar": "نسخة الأستاذ للطور الابتدائي",
        "label_en": "Primary Teacher",
        "filename": "TeacherAT_Primary_Teacher_Setup_v1.0.exe",
        "description": "تشمل مستويات 3AP و4AP و5AP للاستخدام التعليمي على Windows.",
    },
    {
        "key": "middle_teacher",
        "audience": "teacher",
        "stage": "middle",
        "grade_codes": ("1AM", "2AM", "3AM", "4AM"),
        "label_ar": "نسخة الأستاذ للطور المتوسط",
        "label_en": "Middle Teacher",
        "filename": "TeacherAT_Middle_Teacher_Setup_v1.0.exe",
        "description": "تشمل مستويات 1AM و2AM و3AM و4AM للاستخدام التعليمي على Windows.",
    },
    {
        "key": "student_3ap",
        "audience": "student",
        "stage": "primary",
        "grade_codes": ("3AP",),
        "label_ar": "كراسة التلميذ — 3AP",
        "label_en": "Student 3AP",
        "filename": "TeacherAT_Student_3AP_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 3AP.",
    },
    {
        "key": "student_4ap",
        "audience": "student",
        "stage": "primary",
        "grade_codes": ("4AP",),
        "label_ar": "كراسة التلميذ — 4AP",
        "label_en": "Student 4AP",
        "filename": "TeacherAT_Student_4AP_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 4AP.",
    },
    {
        "key": "student_5ap",
        "audience": "student",
        "stage": "primary",
        "grade_codes": ("5AP",),
        "label_ar": "كراسة التلميذ — 5AP",
        "label_en": "Student 5AP",
        "filename": "TeacherAT_Student_5AP_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 5AP.",
    },
    {
        "key": "student_1am",
        "audience": "student",
        "stage": "middle",
        "grade_codes": ("1AM",),
        "label_ar": "كراسة التلميذ — 1AM",
        "label_en": "Student 1AM",
        "filename": "TeacherAT_Student_1AM_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 1AM.",
    },
    {
        "key": "student_2am",
        "audience": "student",
        "stage": "middle",
        "grade_codes": ("2AM",),
        "label_ar": "كراسة التلميذ — 2AM",
        "label_en": "Student 2AM",
        "filename": "TeacherAT_Student_2AM_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 2AM.",
    },
    {
        "key": "student_3am",
        "audience": "student",
        "stage": "middle",
        "grade_codes": ("3AM",),
        "label_ar": "كراسة التلميذ — 3AM",
        "label_en": "Student 3AM",
        "filename": "TeacherAT_Student_3AM_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 3AM.",
    },
    {
        "key": "student_4am",
        "audience": "student",
        "stage": "middle",
        "grade_codes": ("4AM",),
        "label_ar": "كراسة التلميذ — 4AM",
        "label_en": "Student 4AM",
        "filename": "TeacherAT_Student_4AM_Setup_v1.0.exe",
        "description": "كراسة اللغة الإنجليزية التفاعلية لمستوى 4AM.",
    },
)
# Verified installer sizes (MB), confirmed against the published release v1.0.0
# assets. Update these values when publishing a new release; the UI always shows
# a real verified value, never "unknown".
TEACHER_AT_RELEASE_FILE_SIZES = {
    "TeacherAT_Primary_Teacher_Setup_v1.0.exe": 2.41,
    "TeacherAT_Middle_Teacher_Setup_v1.0.exe": 2.46,
    "TeacherAT_Student_3AP_Setup_v1.0.exe": 2.37,
    "TeacherAT_Student_4AP_Setup_v1.0.exe": 2.38,
    "TeacherAT_Student_5AP_Setup_v1.0.exe": 2.38,
    "TeacherAT_Student_1AM_Setup_v1.0.exe": 2.37,
    "TeacherAT_Student_2AM_Setup_v1.0.exe": 2.38,
    "TeacherAT_Student_3AM_Setup_v1.0.exe": 2.38,
    "TeacherAT_Student_4AM_Setup_v1.0.exe": 2.39,
}


def _teacher_at_release_file_size(filename):
    """Return the verified size label, e.g. "2.37 MB". Empty if unlisted."""
    size_mb = TEACHER_AT_RELEASE_FILE_SIZES.get(filename)
    if size_mb is None:
        return ""
    return f"{size_mb:.2f} MB"


TEACHER_AT_RELEASES = tuple(
    {
        **spec,
        "version": "v1.0.0",
        "file_type": "EXE",
        "file_size": _teacher_at_release_file_size(spec["filename"]),
        "download_url": f"{TEACHER_AT_RELEASE_DOWNLOAD_BASE}/{spec['filename']}",
    }
    for spec in _TEACHER_AT_RELEASE_SPECS
)
TEACHER_AT_PRICING = {
    "student": (
        {"duration": "90 يومًا", "days": 90, "price_dzd": 2500},
        {"duration": "180 يومًا", "days": 180, "price_dzd": 4500},
        {"duration": "12 شهرًا", "days": 365, "price_dzd": 6000, "previous_price_dzd": 7000},
    ),
    "teacher": (
        {"duration": "90 يومًا", "days": 90, "price_dzd": 3000},
        {"duration": "180 يومًا", "days": 180, "price_dzd": 5000},
        {"duration": "12 شهرًا", "days": 365, "price_dzd": 6500, "previous_price_dzd": 7500},
    ),
}
TEACHER_AT_FEATURES = (
    {"title": "مطابقة المحتوى الدراسي", "description": "محتوى منظم حسب المستوى والمنهج المستهدف."},
    {"title": "نطق إنجليزي", "description": "مساعدة على الاستماع والنطق من خلال الميزات الصوتية المتاحة في البرنامج."},
    {"title": "ترجمة", "description": "مساعدة على فهم الكلمات والمصطلحات الإنجليزية بالعربية."},
    {"title": "تطبيقات وتمارين", "description": "تمارين وأنشطة لتثبيت التعلم."},
    {"title": "الحلول التفاعلية", "description": "إظهار الحلول عند الحاجة للتصحيح الذاتي."},
    {"title": "الطباعة", "description": "إتاحة الطباعة عندما تكون مدعومة في النسخة."},
)
TEACHER_AT_WORKFLOW = (
    {"title": "افتح الدرس", "description": "ابدأ من محتوى اللغة الإنجليزية المناسب لمستواك."},
    {"title": "استمع وكرّر", "description": "استخدم الميزات الصوتية المتاحة للاستماع والتدرب على النطق."},
    {"title": "أجب داخل النشاط", "description": "طبّق ما تعلمته عبر التطبيقات والتمارين المتاحة."},
    {"title": "اعرف ما يلي", "description": "انتقل إلى الخطوة التالية بعد مراجعة إجاباتك."},
)


db.init_app(app)
configure_security(app)
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("teacherat")


def get_gemini_client():
    key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=key)
    except Exception:
        logger.exception("Failed to initialize Google GenAI client")
        return None


def enhance_lesson_builder_with_gemini(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return payload
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        return payload

    lesson_payload = payload.get("lesson") if isinstance(payload.get("lesson"), dict) else {}
    lesson_text = (
        lesson_payload.get("summary")
        or lesson_payload.get("content")
        or payload.get("lesson_text")
        or payload.get("raw_text")
        or ""
    )
    if not lesson_text:
        return payload

    client = get_gemini_client()
    if client is None:
        return payload

    prompt = (
        "You are helping generate a lesson in English for a TeacherAT curriculum. "
        "Improve and structure the lesson below. Return a compact JSON object with keys: "
        "lesson_title, objectives, vocabulary, content, activities. Keep the output valid JSON only.\n\n"
        f"Lesson input:\n{lesson_text}"
    )

    try:
        response = client.models.generate_content(model="gemini-2.0-flash", contents=prompt)
        text = getattr(response, "text", None) or getattr(response, "output_text", None) or str(response)
        payload.setdefault("lesson", {})
        payload["lesson"]["ai_generated_summary"] = text.strip()
        payload["lesson"]["ai_enabled"] = True
        return payload
    except Exception:
        logger.exception("Gemini enrichment failed for lesson builder")
        return payload


def build_gemini_lesson_generation_prompt(input_data: Dict[str, Any]) -> str:
    grade = str(input_data.get("grade") or input_data.get("grade_id") or "3AP")
    subject = str(input_data.get("subject") or input_data.get("subject_id") or "english")
    unit_number = input_data.get("unit_number") or 1
    lesson_title = str(input_data.get("lesson_title") or "Lesson").strip() or "Lesson"
    stage = str(input_data.get("stage") or "primary")
    term = str(input_data.get("term") or "term1")
    stream = input_data.get("stream")
    notes = str(input_data.get("notes") or "").strip()

    stream_text = f"\nالشعبة: {stream}" if stream else ""
    notes_text = f"\nملاحظات المعلم: {notes}" if notes else ""

    return (
        "أنت معلم ومنهجي جزائري متخصص في المناهج الرسمية. "
        "أنشئ درسًا مطابقًا للمناهج الجزائرية الرسمية للجيل الثاني 2026. "
        "يجب أن تكون النتيجة JSON فقط، بدون markdown ولا شرح إضافي.\n\n"
        "القواعد:\n"
        "1) استخدم عنوان الدرس العربي أو الإنجليزي حسب الطلب.\n"
        "2) اجعل الأهداف (objectives) قائمة من جمل قصيرة وواضحة.\n"
        "3) اجعل المفردات (vocabulary) قائمة كلمات مناسبة للمستوى.\n"
        "4) اجعل المحتوى (content) قائمة من فقرات قصيرة ومتماسكة.\n"
        "5) أضف أنشطة (activities) مناسبة من نوع quiz أو matching أو comprehension حسب المستوى.\n"
        "6) لا تستخدم أي نص خارج JSON.\n\n"
        f"المرحلة: {stage}\n"
        f"المستوى: {grade}\n"
        f"المادة: {subject}\n"
        f"الوحدة: {unit_number}\n"
        f"الفصل: {term}{stream_text}{notes_text}\n"
        f"عنوان الدرس المقترح: {lesson_title}\n\n"
        "الإخراج المطلوب: {\n"
        "  \"lesson_title\": \"...\",\n"
        "  \"objectives\": [\"...\"],\n"
        "  \"vocabulary\": [\"...\"],\n"
        "  \"content\": [\"...\"],\n"
        "  \"activities\": [{\n"
        "    \"type\": \"quiz\",\n"
        "    \"question\": \"...\",\n"
        "    \"options\": [\"...\"],\n"
        "    \"answer\": \"...\"\n"
        "  }]\n"
        "}\n"
    )


def normalize_generated_ai_lesson(raw: Any) -> Dict[str, Any]:
    fallback = {
        "lesson_title": "درس جديد",
        "objectives": ["تطوير مهارات القراءة والفهم.", "تطبيق المفردات في جمل صحيحة."],
        "vocabulary": ["lesson", "topic", "practice"],
        "content": ["شرح الدرس بشكل واضح ومبسط."],
        "activities": [{"type": "quiz", "question": "اختر الإجابة الصحيحة.", "options": ["الخيار الأول", "الخيار الثاني", "الخيار الثالث"], "answer": "الخيار الأول"}],
    }

    if not isinstance(raw, dict):
        return fallback

    title = str(raw.get("lesson_title") or raw.get("title") or "درس جديد").strip() or fallback["lesson_title"]
    objectives = raw.get("objectives")
    vocabulary = raw.get("vocabulary")
    content = raw.get("content")
    activities = raw.get("activities")

    if not isinstance(objectives, list) or not objectives:
        objectives = fallback["objectives"]
    if not isinstance(vocabulary, list) or not vocabulary:
        vocabulary = fallback["vocabulary"]
    if not isinstance(content, list) or not content:
        content = fallback["content"]
    if not isinstance(activities, list) or not activities:
        activities = fallback["activities"]

    return {
        "lesson_title": title,
        "objectives": [str(item).strip() for item in objectives if str(item).strip()],
        "vocabulary": [str(item).strip() for item in vocabulary if str(item).strip()],
        "content": [str(item).strip() for item in content if str(item).strip()],
        "activities": activities,
    }


def generate_lesson_with_gemini(request_data: Dict[str, Any]) -> Dict[str, Any]:
    key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("مفتاح Gemini غير موجود. أضف GEMINI_API_KEY إلى ملف .env قبل استخدام إنشاء الدرس بالذكاء الاصطناعي.")

    try:
        from google import genai
        client = genai.Client(api_key=key)
    except Exception as exc:
        logger.exception("Gemini client initialization failed")
        raise RuntimeError(f"فشل تهيئة عميل Gemini: {exc}") from exc

    prompt = build_gemini_lesson_generation_prompt(request_data)
    try:
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        text = getattr(response, "text", None) or getattr(response, "output_text", None) or str(response)
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("` ")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        payload = json.loads(cleaned)
        result = normalize_generated_ai_lesson(payload)
        return result
    except json.JSONDecodeError:
        logger.exception("Gemini lesson generation returned invalid JSON")
        raise RuntimeError("استجاب النموذج بتنسيق JSON غير صالح. حاول مرة أخرى.")
    except Exception as exc:
        logger.exception("Gemini lesson generation request failed")
        raise RuntimeError(f"فشل إنشاء الدرس عبر Gemini: {exc}") from exc


def ensure_database_schema_compatibility() -> None:
    """Backfill missing columns in pre-existing SQLite databases.

    Older local databases may still be missing the Google Meet fields added in a
    later migration. Those columns are referenced by the admin dashboard and the
    teacher dashboard, so we add them automatically at startup when they are not
    present.
    """
    try:
        with app.app_context():
            engine = db.engine
            if engine.dialect.name != "sqlite":
                return

            with engine.begin() as conn:
                teacher_columns = {
                    row[1]
                    for row in conn.exec_driver_sql("PRAGMA table_info(teacher_profile)").fetchall()
                }
                if "google_refresh_token" not in teacher_columns:
                    conn.exec_driver_sql("ALTER TABLE teacher_profile ADD COLUMN google_refresh_token TEXT")
                if "google_connected_at" not in teacher_columns:
                    conn.exec_driver_sql("ALTER TABLE teacher_profile ADD COLUMN google_connected_at DATETIME")

                zoom_columns = {
                    row[1]
                    for row in conn.exec_driver_sql("PRAGMA table_info(zoom_meeting)").fetchall()
                }
                if "provider" not in zoom_columns:
                    conn.exec_driver_sql("ALTER TABLE zoom_meeting ADD COLUMN provider VARCHAR(30) NOT NULL DEFAULT 'zoom'")
                if "google_event_id" not in zoom_columns:
                    conn.exec_driver_sql("ALTER TABLE zoom_meeting ADD COLUMN google_event_id VARCHAR(255)")
    except Exception:
        logger.exception("Failed to ensure database schema compatibility")


SCHEDULE_DAY_LABELS = ("السبت", "الأحد", "الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة")
SCHEDULE_GRADE_CHOICES = (
    ("3AP", "الثالثة ابتدائي"),
    ("4AP", "الرابعة ابتدائي"),
    ("5AP", "الخامسة ابتدائي"),
    ("1MS", "الأولى متوسط"),
    ("2MS", "الثانية متوسط"),
    ("3MS", "الثالثة متوسط"),
    ("4MS", "الرابعة متوسط"),
)
SCHEDULE_GRADES = {grade for grade, _ in SCHEDULE_GRADE_CHOICES}
SCHEDULE_GRADE_LABELS = dict(SCHEDULE_GRADE_CHOICES)
ENGLISH_LEVELS = {"A0", "A1", "A2", "B1", "B2", "C1", "C2"}


def ensure_enrollment_schedule_schema(engine):
    if not inspect(engine).has_table("student_profile"):
        return

    existing_columns = {
        column["name"] for column in inspect(engine).get_columns("student_profile")
    }
    column_definitions = {
        "enrollment_track": "VARCHAR(30) NOT NULL DEFAULT 'school_year'",
        "school_year": "VARCHAR(50)",
        "english_level": "VARCHAR(2)",
    }
    with engine.begin() as connection:
        for column_name, definition in column_definitions.items():
            if column_name in existing_columns:
                continue
            if engine.dialect.name == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE student_profile ADD COLUMN IF NOT EXISTS {column_name} {definition}"
                )
            else:
                connection.exec_driver_sql(
                    f"ALTER TABLE student_profile ADD COLUMN {column_name} {definition}"
                )
        connection.exec_driver_sql(
            "UPDATE student_profile SET school_year = grade "
            "WHERE enrollment_track = 'school_year' AND school_year IS NULL"
        )


def ensure_schedule_slot_schema(engine):
    """Add the explicit student binding to an existing schedule_slot table."""
    inspector = inspect(engine)
    if not inspector.has_table("schedule_slot"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("schedule_slot")}
    with engine.begin() as connection:
        if "student_profile_id" not in existing_columns:
            if engine.dialect.name == "postgresql":
                connection.exec_driver_sql(
                    "ALTER TABLE schedule_slot "
                    "ADD COLUMN IF NOT EXISTS student_profile_id INTEGER"
                )
            else:
                connection.exec_driver_sql(
                    "ALTER TABLE schedule_slot ADD COLUMN student_profile_id INTEGER"
                )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_schedule_slot_student_profile_id "
            "ON schedule_slot (student_profile_id)"
        )

    if engine.dialect.name != "postgresql":
        return
    existing_foreign_keys = {
        fk.get("name") for fk in inspect(engine).get_foreign_keys("schedule_slot")
    }
    if "fk_schedule_slot_student_profile" not in existing_foreign_keys:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE schedule_slot ADD CONSTRAINT fk_schedule_slot_student_profile "
                "FOREIGN KEY (student_profile_id) REFERENCES student_profile(id) "
                "ON DELETE SET NULL"
            )


LEGACY_SEED_SCHEDULE_NOTES = (
    "نُقل إلى هذا الموعد من الأحد 18:00 حسب الجدول النهائي.",
    "نُقل إلى هذا الموعد من الأحد 17:00 حسب الجدول النهائي.",
    "نُقل إلى هذا الموعد من الجمعة 18:00 حسب التصحيح النهائي.",
    "موعد مؤكد دون تغيير.",
)


def default_schedule_rows():
    """The final weekly timetable announced by the teacher.

    Rows are the single source of truth for the student schedule surfaces. They
    carry no free-text notes so a student card shows the slot only; the
    administrator can add a note later from /admin/schedules.
    """
    rows = []

    def add(key, day, time, lesson_type, school_year=None, student_names=None, notes=None):
        rows.append({
            "slot_key": key,
            "day_of_week": day,
            "start_time": time,
            "lesson_type": lesson_type,
            "school_year": school_year,
            "student_names": student_names,
            "notes": notes,
            "is_active": True,
            "created_at": datetime.utcnow(),
        })

    group_slots = (
        ("sat-0900-2ms", 0, "09:00", "2MS"),
        ("sat-1400-5ap", 0, "14:00", "5AP"),
        ("sat-1800-1ms", 0, "18:00", "1MS"),
        ("mon-1800-3ap", 2, "18:00", "3AP"),
        ("tue-1400-4ap", 3, "14:00", "4AP"),
        ("tue-1500-4ms", 3, "15:00", "4MS"),
        ("tue-1600-3ms", 3, "16:00", "3MS"),
        ("tue-1700-5ap", 3, "17:00", "5AP"),
        ("wed-1700-1ms", 4, "17:00", "1MS"),
        ("wed-1800-3ap", 4, "18:00", "3AP"),
        ("thu-1700-4ap", 5, "17:00", "4AP"),
        ("thu-1800-4ms", 5, "18:00", "4MS"),
        ("fri-1000-2ms", 6, "10:00", "2MS"),
        ("fri-1700-3ms", 6, "17:00", "3MS"),
    )
    for key, day, time, school_year in group_slots:
        add(f"group-{key}", day, time, "group", school_year=school_year)

    individual_slots = (
        ("sat-1000", 0, "10:00", "زكريا"),
        ("sat-1100", 0, "11:00", "مريم، معاذ، يسرى"),
        ("sat-1700", 0, "17:00", "فدوى"),
        ("sat-1900", 0, "19:00", "هبة، ماريا"),
        ("sun-1700", 1, "17:00", "زاهر"),
        ("sun-1800", 1, "18:00", "آدم، أنس"),
        ("sun-1900", 1, "19:00", "حمزة"),
        ("mon-1700", 2, "17:00", "فدوى"),
        ("mon-1900", 2, "19:00", "يحيى"),
        ("tue-1800", 3, "18:00", "زكريا"),
        ("wed-1900", 4, "19:00", "يحيى"),
        ("thu-1900", 5, "19:00", "هبة، ماريا"),
        ("fri-1400", 6, "14:00", "آدم، أنس"),
        ("fri-1800", 6, "18:00", "زاهر"),
        ("fri-1900", 6, "19:00", "حمزة"),
    )
    for key, day, time, student_names in individual_slots:
        add(f"individual-{key}", day, time, "individual", student_names=student_names)
    return rows


def clear_legacy_seed_schedule_notes(engine):
    """Drop the editorial notes written by earlier seed runs.

    Only the exact legacy strings are cleared, so notes typed by an
    administrator are never touched and no appointment is modified.
    """
    table = ScheduleSlot.__table__
    if not inspect(engine).has_table(table.name):
        return
    with engine.begin() as connection:
        connection.execute(
            table.update()
            .where(table.c.notes.in_(LEGACY_SEED_SCHEDULE_NOTES))
            .values(notes=None)
        )


def seed_default_schedule_slots(engine):
    rows = default_schedule_rows()
    table = ScheduleSlot.__table__
    clear_legacy_seed_schedule_notes(engine)
    if engine.dialect.name == "postgresql":
        statement = postgresql_insert(table).values(rows).on_conflict_do_nothing(
            index_elements=["slot_key"]
        )
    elif engine.dialect.name == "sqlite":
        statement = sqlite_insert(table).values(rows).on_conflict_do_nothing(
            index_elements=["slot_key"]
        )
    else:
        with engine.begin() as connection:
            existing_keys = set(connection.execute(db.select(table.c.slot_key)).scalars())
            missing_rows = [row for row in rows if row["slot_key"] not in existing_keys]
            if missing_rows:
                connection.execute(table.insert(), missing_rows)
        return
    with engine.begin() as connection:
        connection.execute(statement)


with app.app_context():
    db.create_all()
    ensure_database_schema_compatibility()
    ensure_enrollment_schedule_schema(db.engine)
    ensure_schedule_slot_schema(db.engine)
    seed_default_schedule_slots(db.engine)


PASSWORD_RESET_TOKEN_MAX_AGE = int(os.getenv("PASSWORD_RESET_TOKEN_MAX_AGE", "3600"))

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def normalize_email(value: str) -> str:
    return (value or "").strip().lower()

def valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(normalize_email(value)))

def normalize_algerian_phone(value: str) -> str:
    raw = re.sub(r"[\s().-]+", "", (value or "").strip())
    if not raw:
        return ""
    if raw.startswith("00213"):
        raw = "+213" + raw[5:]
    elif raw.startswith("213") and not raw.startswith("+213"):
        raw = "+" + raw
    if re.fullmatch(r"0[5-7]\d{8}", raw):
        return "+213" + raw[1:]
    if re.fullmatch(r"\+213[5-7]\d{8}", raw):
        return raw
    return raw

def phone_lookup_values(value: str) -> list[str]:
    raw = (value or "").strip()
    canonical = normalize_algerian_phone(raw)
    values = []
    for item in (raw, canonical):
        if item and item not in values:
            values.append(item)
    if canonical.startswith("+213") and len(canonical) == 13:
        local = "0" + canonical[4:]
        if local not in values:
            values.append(local)
        intl00 = "00213" + canonical[4:]
        if intl00 not in values:
            values.append(intl00)
    return values

def _password_reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="teacherat-password-reset-v1")

def _public_base_url() -> str:
    configured = (os.getenv("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    return request.host_url.rstrip("/")

def _send_password_reset_email(user: User, reset_request: PasswordResetRequest) -> bool:
    smtp_host = (os.getenv("SMTP_HOST") or "").strip()
    smtp_user = (os.getenv("SMTP_USERNAME") or "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD") or ""
    from_email = (os.getenv("SMTP_FROM_EMAIL") or smtp_user or TEACHERAT_EMAIL).strip()
    if not smtp_host or not smtp_user or not smtp_password or not from_email or not user.email:
        logger.warning("Password-reset email is not configured; missing SMTP settings or user email.")
        return False

    try:
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
    except ValueError:
        smtp_port = 587
    use_tls = (os.getenv("SMTP_USE_TLS", "true").strip().lower() not in {"0", "false", "no"})

    token = _password_reset_serializer().dumps({
        "request_id": reset_request.id,
        "user_id": user.id,
        "email": (user.email or "").strip().lower(),
    })
    reset_url = f"{_public_base_url()}{url_for('reset_password_token', token=token)}"

    msg = EmailMessage()
    msg["Subject"] = "TeacherAT - إعادة تعيين كلمة المرور"
    msg["From"] = f"TeacherAT <{from_email}>"
    msg["To"] = user.email
    msg.set_content(
        "مرحبًا،\n\n"
        "تلقينا طلبًا لإعادة تعيين كلمة المرور لحسابك في TeacherAT.\n"
        "افتح الرابط التالي واختر كلمة مرور جديدة:\n\n"
        f"{reset_url}\n\n"
        f"صلاحية الرابط: {PASSWORD_RESET_TOKEN_MAX_AGE // 60} دقيقة.\n"
        "إذا لم تطلب إعادة التعيين فتجاهل هذه الرسالة.\n\n"
        "TeacherAT"
    )

    context = ssl.create_default_context()
    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        if use_tls:
            server.starttls(context=context)
        server.login(smtp_user, smtp_password)
        server.send_message(msg)
    return True

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "يرجى تسجيل الدخول أولاً."
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id: str) -> Optional[User]:
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


@app.before_request
def enforce_account_status():
    # If an administrator disables an account while its owner still has an
    # active session, invalidate that session on the very next request.
    if current_user.is_authenticated and not getattr(current_user, "is_active_account", True):
        logout_user()
        if request.endpoint and request.endpoint != "static":
            return redirect(url_for("login"))
    return None


def read_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


LESSON_CONTENT_DIR = DATA_DIR / "lesson_content" / "english"
IMPORTED_CURRICULUM_DIR = DATA_DIR / "imported_curriculum"
LESSON_CONTENT_GRADES = {"3AP", "4AP", "5AP", "1MS", "2MS", "3MS", "4MS"}


def lesson_content_index_path(grade_id: str) -> Path:
    return LESSON_CONTENT_DIR / normalize_student_grade(grade_id) / "index.json"


def load_lesson_content_index(grade_id: str) -> Optional[Dict[str, Any]]:
    path = lesson_content_index_path(grade_id)
    if not path.exists():
        return None
    try:
        payload = read_json(path)
    except (json.JSONDecodeError, OSError):
        return None
    return payload if isinstance(payload, dict) else None


def load_lesson_content(grade_id: str, lesson_id: str) -> Optional[Dict[str, Any]]:
    safe_id = str(lesson_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", safe_id):
        return None
    path = LESSON_CONTENT_DIR / normalize_student_grade(grade_id) / "lessons" / f"{safe_id}.json"
    if not path.exists():
        return None
    try:
        payload = read_json(path)
    except (json.JSONDecodeError, OSError):
        return None
    return payload if isinstance(payload, dict) and payload.get("resource_type") == "lesson_content" else None


def load_imported_curriculum(grade_id: str) -> Optional[Dict[str, Any]]:
    normalized_grade = normalize_student_grade(grade_id)
    if normalized_grade not in LESSON_CONTENT_GRADES:
        return None
    path = IMPORTED_CURRICULUM_DIR / f"{normalized_grade}.json"
    if not path.is_file():
        return None
    try:
        payload = read_json(path)
    except (json.JSONDecodeError, OSError):
        logging.getLogger(__name__).exception("Could not read imported curriculum file %s", path)
        return None
    return payload if isinstance(payload, dict) and isinstance(payload.get("lessons"), list) else None


def load_imported_lesson(grade_id: str, lesson_id: str) -> Optional[Dict[str, Any]]:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(lesson_id or "")):
        return None
    curriculum = load_imported_curriculum(grade_id)
    if not curriculum:
        return None
    return next(
        (lesson for lesson in curriculum["lessons"] if lesson.get("lesson_id") == lesson_id),
        None,
    )


def find_imported_lesson_location(grade_id: str, lesson_id: str):
    index = load_lesson_content_index(grade_id) or {}
    for term in index.get("terms") or []:
        for unit in term.get("units") or []:
            lesson = next(
                (
                    row
                    for row in unit.get("lessons") or []
                    if str(row.get("lesson_id") or "") == lesson_id
                ),
                None,
            )
            if lesson:
                return term, unit, lesson
    return None


def find_lesson_content_for_imported_lesson(
    grade_id: str,
    term: Dict[str, Any],
    unit: Dict[str, Any],
    indexed_lesson: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    lesson_dir = LESSON_CONTENT_DIR / normalize_student_grade(grade_id) / "lessons"
    expected_title = _norm_title(
        indexed_lesson.get("title")
        or indexed_lesson.get("title_en")
        or indexed_lesson.get("title_ar")
    )
    if not expected_title or not lesson_dir.is_dir():
        return None

    candidates = []
    for path in sorted(lesson_dir.glob("*.json")):
        payload = load_lesson_content(grade_id, path.stem)
        if not payload:
            continue
        curriculum = payload.get("curriculum") or {}
        payload_term = curriculum.get("term") or {}
        payload_unit = curriculum.get("sequence_or_unit") or {}
        payload_lesson = curriculum.get("lesson") or {}
        if (
            curriculum.get("level") != normalize_student_grade(grade_id)
            or str(payload_term.get("id")) != str(term.get("term_id"))
            or str(payload_unit.get("id")) != str(unit.get("unit_id"))
            or _norm_title(payload_lesson.get("canonical_title") or payload_lesson.get("title"))
            != expected_title
        ):
            continue
        candidates.append(payload)

    if len(candidates) == 1:
        return candidates[0]

    expected_numbers = {
        str(indexed_lesson.get(key))
        for key in ("lesson_number", "number_in_section")
        if indexed_lesson.get(key) is not None
    }
    numbered_candidates = [
        payload
        for payload in candidates
        if str(
            ((payload.get("curriculum") or {}).get("lesson") or {}).get(
                "number_in_section"
            )
            or ((payload.get("curriculum") or {}).get("lesson") or {}).get("number")
        )
        in expected_numbers
    ]
    return numbered_candidates[0] if len(numbered_candidates) == 1 else None


def align_lesson_content_with_imported_index(
    payload: Dict[str, Any],
    term: Dict[str, Any],
    unit: Dict[str, Any],
    indexed_lesson: Dict[str, Any],
) -> Dict[str, Any]:
    aligned_payload = dict(payload)
    curriculum = dict(payload.get("curriculum") or {})
    curriculum["term"] = {
        "id": term.get("term_id"),
        "number": term.get("term_number"),
        "title_ar": term.get("title_ar"),
        "title_en": term.get("title_en"),
    }
    curriculum["sequence_or_unit"] = {
        "id": unit.get("unit_id"),
        "order": unit.get("unit_order"),
        "title_ar": unit.get("title_ar"),
        "title_en": unit.get("title_en"),
    }
    curriculum["section"] = indexed_lesson.get("section")
    lesson = dict(curriculum.get("lesson") or {})
    lesson.update(
        {
            "id": indexed_lesson.get("lesson_id"),
            "number": indexed_lesson.get("lesson_number"),
            "number_in_section": indexed_lesson.get("number_in_section"),
            "title": indexed_lesson.get("title") or lesson.get("title"),
            "title_ar": indexed_lesson.get("title_ar") or lesson.get("title_ar"),
            "canonical_title": indexed_lesson.get("title")
            or lesson.get("canonical_title")
            or lesson.get("title"),
        }
    )
    curriculum["lesson"] = lesson
    aligned_payload["curriculum"] = curriculum
    return aligned_payload


def lesson_content_matches_imported_index(
    payload: Dict[str, Any], indexed_lesson: Dict[str, Any]
) -> bool:
    payload_lesson = ((payload.get("curriculum") or {}).get("lesson") or {})
    indexed_titles = {
        _norm_title(indexed_lesson.get(key))
        for key in ("title", "title_en", "title_ar")
    } - {""}
    payload_titles = {
        _norm_title(payload_lesson.get(key))
        for key in ("canonical_title", "title", "title_ar")
    } - {""}
    return bool(indexed_titles & payload_titles)


def lesson_content_available(grade_id: str) -> bool:
    return load_lesson_content_index(grade_id) is not None


def _lesson_builder_title_from_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "درس جديد"
    match = re.search(r"(?:عنوان|title)\s*[:\-]?\s*(.+)", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "درس جديد")
    return first_line[:120].strip() or "درس جديد"


def _slugify_filename(value: Any, fallback: str = "lesson") -> str:
    raw = str(value or "").strip()
    candidate = raw or fallback
    candidate = candidate.replace("ـ", " ")
    candidate = re.sub(r"[^\w\s-]+", " ", candidate, flags=re.UNICODE)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    candidate = candidate.replace(" ", "_")
    candidate = re.sub(r"_+", "_", candidate)
    return (candidate or fallback).lower()[:80]


def _coerce_unit_number(value: Any) -> int:
    if value is None or value == "":
        return 1
    if isinstance(value, (int, float)):
        return max(1, int(value))
    text = str(value).strip()
    if not text:
        return 1
    match = re.search(r"(\d+)", text)
    return max(1, int(match.group(1))) if match else 1


def _lesson_builder_grade_meta(grade_id: str) -> Dict[str, str]:
    normalized = normalize_student_grade(grade_id)
    meta = CANONICAL_GRADE_META.get(normalized, {})
    return {
        "grade_id": normalized,
        "name_ar": meta.get("name_ar") or normalized,
        "name_en": meta.get("name_en") or normalized,
        "stage_key": meta.get("stage_key") or "primary",
    }


def persist_lesson_builder_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Persist generated lesson-builder JSON on the server instead of downloading locally."""
    if not isinstance(payload, dict):
        raise ValueError("Payload JSON غير صالح.")

    try:
        lesson_payload = payload.get("lesson") if isinstance(payload.get("lesson"), dict) else {}
        tool_payload = payload.get("tool") if isinstance(payload.get("tool"), dict) else {}
        games_payload = payload.get("games") if isinstance(payload.get("games"), dict) else {}

        def pick_first(*values):
            for value in values:
                if value is not None and value != "":
                    return value
            return None

        grade_id = normalize_student_grade(str(pick_first(payload.get("grade"), payload.get("grade_id"), lesson_payload.get("grade"), lesson_payload.get("grade_id"), "3AP")))
        subject_value = pick_first(payload.get("subject"), payload.get("subject_id"), lesson_payload.get("subject"), lesson_payload.get("subject_id"), "english")
        subject_slug = re.sub(r"[^a-z0-9]+", "_", str(subject_value).strip().lower()).strip("_") or "english"
        subject_label = subject_slug.replace("_", " ").title()

        term_id = str(pick_first(payload.get("term_id"), lesson_payload.get("term_id"), "term1"))
        unit_number = _coerce_unit_number(
            pick_first(
                payload.get("unit_number"),
                lesson_payload.get("unit_number"),
                payload.get("unit_id"),
                lesson_payload.get("unit_id"),
                1,
            )
        )

        title = str(
            pick_first(
                payload.get("lesson_title"),
                lesson_payload.get("lesson_title"),
                payload.get("title"),
                lesson_payload.get("title"),
                _lesson_builder_title_from_text(lesson_payload.get("summary") or payload.get("raw_text") or payload.get("content") or "درس جديد"),
            )
        ).strip() or "درس جديد"
        title_ar = str(
            pick_first(
                payload.get("title_ar"),
                lesson_payload.get("title_ar"),
                lesson_payload.get("title"),
                payload.get("title"),
                title,
            )
        ).strip() or title

        unit_title = str(
            pick_first(
                payload.get("unit_title"),
                lesson_payload.get("unit_title"),
                payload.get("unit_name"),
                lesson_payload.get("unit_name"),
                f"Unit {unit_number}",
            )
        ).strip() or f"Unit {unit_number}"

        unit_slug = _slugify_filename(unit_title, f"unit_{unit_number}")
        lesson_slug = _slugify_filename(title, f"lesson_{unit_number}")
        lesson_id = str(
            pick_first(
                payload.get("lesson_id"),
                lesson_payload.get("lesson_id"),
                f"u{unit_number}_{lesson_slug}",
            )
        ).strip() or f"u{unit_number}_{lesson_slug}"
        unit_id = str(
            pick_first(
                payload.get("unit_id"),
                lesson_payload.get("unit_id"),
                f"u{unit_number}_{unit_slug}",
            )
        ).strip() or f"u{unit_number}_{unit_slug}"
        unit_folder_name = f"unit_{unit_number:02d}_{unit_slug}"

        content_items = []
        for source in (payload, lesson_payload):
            for key in ("content", "reading", "text", "summary"):
                value = source.get(key)
                if value is None:
                    continue
                if isinstance(value, list):
                    content_items.extend(str(item).strip() for item in value if str(item).strip())
                elif isinstance(value, (tuple, set)):
                    content_items.extend(str(item).strip() for item in value if str(item).strip())
                elif isinstance(value, str):
                    text = value.strip()
                    if text:
                        content_items.append(text)

        vocab_items = []
        for source in (payload, lesson_payload):
            values = source.get("vocabulary")
            if values is None:
                continue
            if isinstance(values, list):
                vocab_items.extend(values)
            elif isinstance(values, tuple):
                vocab_items.extend(list(values))
            elif isinstance(values, dict):
                vocab_items.append(values)
            else:
                vocab_items.append(values)

        objective_items = []
        for source in (payload, lesson_payload):
            values = source.get("objectives")
            if values is None:
                continue
            if isinstance(values, list):
                objective_items.extend(values)
            elif isinstance(values, tuple):
                objective_items.extend(list(values))
            else:
                objective_items.append(values)

        activities = []
        for source in (payload, lesson_payload):
            values = source.get("activities")
            if values is None:
                continue
            if isinstance(values, list):
                activities.extend(values)
            elif isinstance(values, tuple):
                activities.extend(list(values))
            else:
                activities.append(values)

        subject_root = DATA_DIR / "lesson_content" / subject_slug
        target_dir = subject_root / grade_id
        os.makedirs(str(target_dir), exist_ok=True)
        unit_dir = target_dir / unit_folder_name
        os.makedirs(str(unit_dir), exist_ok=True)
        lesson_dir = unit_dir / "lessons"
        os.makedirs(str(lesson_dir), exist_ok=True)

        generated_blocks = []

        if vocab_items:
            word_items = []
            for item in vocab_items:
                if isinstance(item, str):
                    word_items.append({"word": item, "meaning_ar": item, "speakable": True})
                elif isinstance(item, dict):
                    word_items.append({
                        "word": str(item.get("word") or item.get("en") or item.get("word_en") or "").strip(),
                        "meaning_ar": str(item.get("meaning_ar") or item.get("meaning") or item.get("ar") or "").strip(),
                        "speakable": bool(item.get("speakable", True)),
                    })
            valid_vocabulary = [entry for entry in word_items if entry.get("word")]
            if valid_vocabulary:
                generated_blocks.append({
                    "type": "vocabulary",
                    "title_ar": "المفردات",
                    "title_en": "Vocabulary",
                    "items": valid_vocabulary,
                })

        reading_text = "\n\n".join(str(part).strip() for part in content_items if str(part).strip())
        if reading_text:
            generated_blocks.append({
                "type": "reading",
                "title_ar": "القراءة والفهم",
                "title_en": "Reading",
                "text_en": reading_text,
                "speakable": True,
            })

        clean_objectives = [str(item).strip() for item in objective_items if str(item).strip()]
        if clean_objectives:
            generated_blocks.append({
                "type": "summary",
                "title_ar": "الخلاصة",
                "title_en": "Summary",
                "items": [{"text": item} for item in clean_objectives],
            })

        canonical_content = {
            "schema_version": "teacherat_lesson_content_v1",
            "platform": "TeacherAT",
            "resource_type": "lesson_content",
            "curriculum": {
                "country": "Algeria",
                "subject": subject_label,
                "subject_id": subject_slug,
                "level": grade_id,
                "level_name_ar": _lesson_builder_grade_meta(grade_id)["name_ar"],
                "level_name_en": _lesson_builder_grade_meta(grade_id)["name_en"],
                "term": {"id": term_id, "number": int(str(term_id).replace("term", "") or 1), "title_ar": "الفصل", "title_en": None},
                "sequence_or_unit": {"id": unit_id, "order": unit_number, "title_ar": unit_title, "title_en": unit_title},
                "section": {"id": f"{unit_id}_s1", "order": 1, "title_en": "Generated section"},
                "lesson": {
                    "id": lesson_id,
                    "number": 1,
                    "number_in_section": 1,
                    "title": title,
                    "title_ar": title_ar,
                    "canonical_title": title,
                },
            },
            "objectives": clean_objectives or ["تطوير مهارات القراءة والفهم.", "تطبيق المفردات في جمل صحيحة."],
            "content_blocks": generated_blocks or [{
                "type": "summary",
                "title_ar": "ملخص الدرس",
                "title_en": "Lesson summary",
                "items": [{"text": title}],
            }],
            "activities": activities or [],
            "lesson_links": {
                "educational_tool": {
                    "available": True,
                    "grade_id": grade_id,
                    "subject_id": subject_slug,
                    "term_id": term_id,
                    "unit_id": unit_id,
                    "lesson_id": lesson_id,
                },
                "educational_games": {
                    "available": True,
                    "grade_id": grade_id,
                    "subject_id": subject_slug,
                    "lesson_id": lesson_id,
                },
            },
        }

        lesson_path = lesson_dir / f"{lesson_id}.json"
        with lesson_path.open("w", encoding="utf-8") as file:
            json.dump(canonical_content, file, ensure_ascii=False, indent=2)
            file.write("\n")

        index_path = target_dir / "index.json"
        index_payload = load_lesson_content_index(grade_id) or {
            "schema_version": "teacherat_lesson_content_index_v1",
            "grade_id": grade_id,
            "grade_name_ar": _lesson_builder_grade_meta(grade_id)["name_ar"],
            "grade_name_en": _lesson_builder_grade_meta(grade_id)["name_en"],
            "terms": [],
        }

        terms = index_payload.setdefault("terms", [])
        term_entry = next((item for item in terms if str(item.get("term_id")) == str(term_id)), None)
        if term_entry is None:
            term_entry = {
                "term_id": term_id,
                "term_number": int(str(term_id).replace("term", "") or 1),
                "title_ar": "الفصل",
                "title_en": None,
                "units": [],
            }
            terms.append(term_entry)

        units = term_entry.setdefault("units", [])
        unit_entry = next((item for item in units if str(item.get("unit_id")) == str(unit_id)), None)
        if unit_entry is None:
            unit_entry = {
                "unit_id": unit_id,
                "unit_order": unit_number,
                "title_ar": unit_title,
                "title_en": unit_title,
                "lessons": [],
            }
            units.append(unit_entry)

        entry = {
            "lesson_id": lesson_id,
            "lesson_number": len(unit_entry.get("lessons") or []) + 1,
            "number_in_section": len(unit_entry.get("lessons") or []) + 1,
            "section": None,
            "title": title,
            "title_ar": title_ar,
        }
        existing_index_entries = unit_entry.get("lessons") or []
        existing_index = next((item for item in existing_index_entries if str(item.get("lesson_id")) == str(lesson_id)), None)
        if existing_index is not None:
            existing_index.update(entry)
        else:
            unit_entry.setdefault("lessons", []).append(entry)

        with index_path.open("w", encoding="utf-8") as file:
            json.dump(index_payload, file, ensure_ascii=False, indent=2)
            file.write("\n")

        generated_dir = BASE_DIR / "data" / "generated" / "lesson_builder" / grade_id / unit_folder_name
        os.makedirs(str(generated_dir), exist_ok=True)
        if tool_payload:
            with (generated_dir / f"{lesson_id}_tool.json").open("w", encoding="utf-8") as file:
                json.dump(tool_payload, file, ensure_ascii=False, indent=2)
                file.write("\n")
        if games_payload:
            with (generated_dir / f"{lesson_id}_games.json").open("w", encoding="utf-8") as file:
                json.dump(games_payload, file, ensure_ascii=False, indent=2)
                file.write("\n")

        return {
            "ok": True,
            "status": "success",
            "grade_id": grade_id,
            "subject_id": subject_slug,
            "unit_number": unit_number,
            "unit_id": unit_id,
            "title": title,
            "lesson_id": lesson_id,
            "lesson_file": str(lesson_path.relative_to(BASE_DIR)),
            "index_file": str(index_path.relative_to(BASE_DIR)),
            "unit_folder": str(unit_dir.relative_to(BASE_DIR)),
        }
    except Exception as exc:  # pragma: no cover - safety fallback for server-side storage issues
        logger.exception("Lesson Builder persist_lesson_builder_payload failed")
        traceback.print_exc()
        return {"ok": False, "status": "error", "error": str(exc)}


def canonical_curriculum_terms(grade_id: str) -> List[Dict[str, Any]]:
    """Return the canonical JSON curriculum tree for one supported English grade."""
    index = load_lesson_content_index(grade_id)
    if not index:
        return []
    terms = index.get("terms") or []
    return [term for term in terms if isinstance(term, dict)]


def canonical_curriculum_term(grade_id: str, term_id: str) -> Optional[Dict[str, Any]]:
    wanted = str(term_id or "").strip()
    return next((term for term in canonical_curriculum_terms(grade_id) if str(term.get("term_id") or "") == wanted), None)


def canonical_term_view_rows(grade) -> List[Dict[str, Any]]:
    """Build grade-page term cards from static JSON, enriched with optional DB term IDs."""
    rows = []
    db_terms = {}
    if getattr(grade, "id", None):
        db_terms = {str(term.term_id): term for term in _grade_direct_terms(grade)}
    for order, term in enumerate(canonical_curriculum_terms(grade.grade_id), start=1):
        term_id = str(term.get("term_id") or "")
        rows.append({
            "term_id": term_id,
            "term_order": int(term.get("term_order") or order),
            "title_ar": term.get("title_ar") or f"الفصل {order}",
            "title_en": term.get("title_en") or "",
            "unit_count": len(term.get("units") or []),
            "lesson_count": sum(len(unit.get("lessons") or []) for unit in (term.get("units") or [])),
            "db_term": db_terms.get(term_id),
        })
    return rows


CANONICAL_GRADE_META = {
    "3AP": {"stage_key": "primary", "name_ar": "السنة الثالثة ابتدائي", "name_en": "Third Year Primary", "grade_order": 3},
    "4AP": {"stage_key": "primary", "name_ar": "السنة الرابعة ابتدائي", "name_en": "Fourth Year Primary", "grade_order": 4},
    "5AP": {"stage_key": "primary", "name_ar": "السنة الخامسة ابتدائي", "name_en": "Fifth Year Primary", "grade_order": 5},
    "1MS": {"stage_key": "middle", "name_ar": "السنة الأولى متوسط", "name_en": "First Year Middle School", "grade_order": 1},
    "2MS": {"stage_key": "middle", "name_ar": "السنة الثانية متوسط", "name_en": "Second Year Middle School", "grade_order": 2},
    "3MS": {"stage_key": "middle", "name_ar": "السنة الثالثة متوسط", "name_en": "Third Year Middle School", "grade_order": 3},
    "4MS": {"stage_key": "middle", "name_ar": "السنة الرابعة متوسط", "name_en": "Fourth Year Middle School", "grade_order": 4},
}


def canonical_grade_view(grade_id: str):
    grade_id = normalize_student_grade(grade_id)
    meta = CANONICAL_GRADE_META.get(grade_id)
    if not meta or not lesson_content_available(grade_id):
        return None
    db_grade = ContentGrade.query.filter_by(grade_id=grade_id).first()
    return SimpleNamespace(
        id=db_grade.id if db_grade else None,
        grade_id=grade_id,
        stage_key=meta["stage_key"],
        name_ar=(db_grade.name_ar if db_grade else meta["name_ar"]),
        name_en=(db_grade.name_en if db_grade and db_grade.name_en else meta["name_en"]),
        grade_order=(db_grade.grade_order if db_grade else meta["grade_order"]),
        db_grade=db_grade,
        is_canonical=True,
    )


def canonical_grade_rows_for_stage(stage_key: str):
    rows = []
    seen = set()
    for grade_id, meta in CANONICAL_GRADE_META.items():
        if meta["stage_key"] != stage_key or not lesson_content_available(grade_id):
            continue
        grade = canonical_grade_view(grade_id)
        if grade:
            rows.append(grade); seen.add(grade_id)
    # Preserve DB-only grades/tracks without allowing them to hide canonical grades.
    for db_grade in ContentGrade.query.filter_by(stage_key=stage_key).order_by(ContentGrade.grade_order.asc(), ContentGrade.id.asc()).all():
        if db_grade.grade_id in seen:
            continue
        rows.append(SimpleNamespace(id=db_grade.id, grade_id=db_grade.grade_id, stage_key=db_grade.stage_key, name_ar=db_grade.name_ar, name_en=db_grade.name_en, grade_order=db_grade.grade_order, db_grade=db_grade, is_canonical=False))
    return sorted(rows, key=lambda g: (int(getattr(g, "grade_order", 999) or 999), str(g.grade_id)))


def _norm_title(value: Any) -> str:
    value = re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()
    return re.sub(r"\s+", " ", value)


def resolve_lesson_content_for_db_lesson(lesson) -> Optional[Dict[str, Any]]:
    """Resolve a legacy/database lesson to canonical JSON without changing DB schema."""
    try:
        grade_id = normalize_student_grade(get_lesson_grade_id(lesson))
        index = load_lesson_content_index(grade_id)
        if not index or not lesson.unit or not lesson.unit.subject or not lesson.unit.subject.term:
            return None
        db_term_id = str(lesson.unit.subject.term.term_id or "")
        terms = index.get("terms") or []
        term_candidates = [t for t in terms if str(t.get("term_id")) == db_term_id]
        if not term_candidates and grade_id.endswith("MS"):
            term_candidates = terms
        if not term_candidates:
            term_candidates = terms
        unit_title_candidates = {_norm_title(lesson.unit.title_en), _norm_title(lesson.unit.title_ar)} - {""}
        lesson_title_candidates = {_norm_title(lesson.title_en), _norm_title(lesson.title_ar)} - {""}
        for term in term_candidates:
            units = term.get("units") or []
            ordered = [u for u in units if int(u.get("unit_order") or -1) == int(lesson.unit.unit_order or -2)]
            titled = [u for u in units if unit_title_candidates & {_norm_title(u.get("title_en")), _norm_title(u.get("title_ar"))}]
            # Never search unrelated units silently. If no scoped unit can be identified,
            # return None so the existing legacy renderer remains the safe fallback.
            candidates = titled or ordered
            for unit in candidates:
                rows = unit.get("lessons") or []
                # Prefer exact title, then stable lesson order.
                for row in rows:
                    if lesson_title_candidates & {_norm_title(row.get("title")), _norm_title(row.get("title_ar"))}:
                        return load_lesson_content(grade_id, row.get("lesson_id"))
                for row in rows:
                    if int(row.get("lesson_number") or -1) == int(lesson.lesson_order or -2):
                        return load_lesson_content(grade_id, row.get("lesson_id"))
        return None
    except (AttributeError, TypeError, ValueError):
        return None


ENGLISH_GAME_GRADE_MAP = {
    "3AP": "grade3", "4AP": "grade4", "5AP": "grade5",
    "1MS": "middle1", "2MS": "middle2", "3MS": "middle3", "4MS": "middle4",
}


def _english_games_catalog_disk_path(grade_id: str) -> Optional[Path]:
    folder = ENGLISH_GAME_GRADE_MAP.get(normalize_student_grade(grade_id))
    if not folder:
        return None
    return BASE_DIR / "data" / "games" / "english" / folder / "catalog.json"


def english_game_lesson_exists(grade_id: str, lesson_id: str) -> bool:
    """True only when the exact lesson exists in data/games for this grade."""
    path = _english_games_catalog_disk_path(grade_id)
    if not path or not path.exists():
        return False
    try:
        payload = read_json(path)
    except (json.JSONDecodeError, OSError):
        return False
    wanted = str(lesson_id or "").strip()
    if not wanted:
        return False
    return any(str(item.get("lesson_id") or "").strip() == wanted for item in (payload.get("lessons") or []))


def lesson_builder_artifact_path(grade_id: str, lesson_id: str, suffix: str) -> Optional[Path]:
    """Find the Lesson Builder artifact (tool/games) for one exact lesson id."""
    normalized_grade = normalize_student_grade(grade_id)
    wanted = str(lesson_id or "").strip()
    if not normalized_grade or not wanted:
        return None
    root = BASE_DIR / "data" / "generated" / "lesson_builder" / normalized_grade
    if not root.is_dir():
        return None
    filename = f"{wanted}_{suffix}.json"
    direct = root / filename
    if direct.is_file():
        return direct
    for folder in sorted(root.iterdir()):
        if folder.is_dir():
            candidate = folder / filename
            if candidate.is_file():
                return candidate
    return None


def lesson_content_tool_url(payload: Dict[str, Any], grade_id: Optional[str] = None) -> Optional[str]:
    """Tool link tied to the exact lesson id; hidden when the lesson does not exist."""
    cur = (payload or {}).get("curriculum") or {}
    term = cur.get("term") or {}
    unit = cur.get("sequence_or_unit") or {}
    lesson = cur.get("lesson") or {}
    lesson_id = str(lesson.get("id") or "").strip()
    level = normalize_student_grade(grade_id or cur.get("level") or "")
    if not lesson_id or level not in ENGLISH_GAME_GRADE_MAP:
        return None
    # lesson_page() resolves the grade from catalog.json, whose ids are
    # grade3/grade4/grade5/1MS..4MS. Using the student-facing code (3AP..) here
    # made the end-of-lesson Tool link 404 with "حدث خطأ".
    code = catalog_grade_id_for(level)
    if not code or not english_game_lesson_exists(level, lesson_id):
        return None
    if grade_id:
        # Resolve against the catalog tree, not the Lesson Content ids: a link
        # that cannot resolve lands the student on the "حدث خطأ" page.
        target = catalog_tool_target(
            code,
            "english",
            str(term.get("id") or "term1"),
            str(unit.get("id") or ""),
            lesson_id,
        )
        if not target:
            return None
        term_id, unit_id = target
        return url_for(
            "lesson_page",
            grade_id=code,
            subject_id="english",
            term_id=term_id,
            unit_id=unit_id,
            lesson_id=lesson_id,
        )
    link = ((payload.get("lesson_links") or {}).get("educational_tool") or {})
    if not link.get("available"):
        return None
    try:
        return url_for("lesson_page", grade_id=link["grade_id"], subject_id=link["subject_id"], term_id=link["term_id"], unit_id=link["unit_id"], lesson_id=link["lesson_id"])
    except (KeyError, TypeError):
        return None


def lesson_content_games_url(payload: Dict[str, Any], grade_id: Optional[str] = None) -> Optional[str]:
    """Games link tied to the exact lesson id; hidden when the lesson has no game data."""
    cur = (payload or {}).get("curriculum") or {}
    lesson = cur.get("lesson") or {}
    lesson_id = str(lesson.get("id") or "").strip()
    level = normalize_student_grade(grade_id or cur.get("level") or "")
    if not lesson_id or level not in ENGLISH_GAME_GRADE_MAP:
        return None
    if not english_game_lesson_exists(level, lesson_id):
        return None
    return url_for("english_games", grade_id=level, lesson_id=lesson_id)


FREE_TRIAL_GRADES = ("3AP", "4AP", "5AP", "1MS", "2MS", "3MS", "4MS")
PEAK_RACE_GRADE_CODES = ("3AP", "4AP", "5AP", "1AM", "2AM", "3AM", "4AM")

def _canonical_trial_rows(grade_id: str) -> List[Dict[str, Any]]:
    grade_id = normalize_student_grade(grade_id)
    index = load_lesson_content_index(grade_id) or {}
    rows = []
    for term in index.get("terms") or []:
        for unit in term.get("units") or []:
            unit_id = str(unit.get("unit_id") or "")
            for row in unit.get("lessons") or []:
                item = dict(row)
                item["term_id"] = str(term.get("term_id") or "")
                item["unit_id"] = unit_id
                rows.append(item)
    meaningful = [r for r in rows if str(r.get("unit_id") or "").lower() not in {"preliminary", "intro"} and "get ready" not in str(r.get("title_en") or "").lower()]
    return meaningful if len(meaningful) >= 6 else rows

def free_trial_lesson_ids(grade_id: str, kind: str = "tool") -> List[str]:
    """Return the same two stable daily lesson identities for Tool and Games.

    Curriculum Lesson Content is deliberately excluded from the free-trial product.
    """
    grade_id = normalize_student_grade(grade_id)
    if kind not in {"tool", "game"}:
        return []
    rows = _canonical_trial_rows(grade_id)
    day = datetime.utcnow().date().isoformat()
    ranked = sorted((r for r in rows if r.get("lesson_id")), key=lambda r: hashlib.sha256(f"TeacherAT|{day}|{grade_id}|{r.get('lesson_id')}".encode("utf-8")).hexdigest())
    return [str(r.get("lesson_id")) for r in ranked[:2]]

def is_free_trial_item(kind: str, grade_id: str, lesson_id: str) -> bool:
    if kind not in {"tool", "game"}:
        return False
    return str(lesson_id or "") in free_trial_lesson_ids(grade_id, kind)

def _trial_card(grade_id: str, lesson_id: str, kind: str) -> Optional[Dict[str, Any]]:
    payload = load_lesson_content(grade_id, lesson_id)
    if not payload:
        return None
    cur = payload.get("curriculum") or {}; term = cur.get("term") or {}; unit = cur.get("sequence_or_unit") or {}
    lesson_meta = cur.get("lesson") or {}
    title = lesson_meta.get("canonical_title") or lesson_meta.get("title") or lesson_id
    title_ar = lesson_meta.get("title_ar") or ""
    if kind == "lesson":
        href = url_for("lesson_content_page", grade_id=grade_id, term_id=str(term.get("id")), unit_id=str(unit.get("id")), lesson_id=lesson_id)
    elif kind == "tool":
        href = lesson_content_tool_url(payload)
    else:
        href = url_for("english_games", grade_id=grade_id, lesson_id=lesson_id)
    return {"grade_id": grade_id, "lesson_id": lesson_id, "kind": kind, "title_en": title, "title_ar": title_ar, "href": href} if href else None

def homepage_free_trials() -> List[Dict[str, Any]]:
    names = {"3AP":"السنة الثالثة ابتدائي","4AP":"السنة الرابعة ابتدائي","5AP":"السنة الخامسة ابتدائي","1MS":"السنة الأولى متوسط","2MS":"السنة الثانية متوسط","3MS":"السنة الثالثة متوسط","4MS":"السنة الرابعة متوسط"}
    result=[]
    for grade_id in FREE_TRIAL_GRADES:
        group={"grade_id":grade_id,"name_ar":names[grade_id],"tools":[],"games":[]}
        # Tool and Games are coupled to the exact same two lesson identities.
        for lesson_id in free_trial_lesson_ids(grade_id, "tool"):
            tool_card=_trial_card(grade_id,lesson_id,"tool")
            game_card=_trial_card(grade_id,lesson_id,"game")
            if tool_card: group["tools"].append(tool_card)
            if game_card: group["games"].append(game_card)
        result.append(group)
    return result


def load_settings() -> Dict[str, Any]:
    if not SETTINGS_FILE.exists():
        return {
            "app": {
                "name": "TeacherAT",
                "tool_name_ar": "الأداة التعليمية TeacherAT",
                "slogan": "Education Beyond Limits",
            },
            "public_contact": {
                "email": "Abdelbassetbachiri@gmail.com",
                "whatsapp_local": "059462344",
                "whatsapp_international": "+21359462344",
                "location_ar": "الجزائر - المسيلة - عين الملح",
            },
        }

    settings = read_json(SETTINGS_FILE)

    if "app" not in settings:
        settings["app"] = {
            "name": settings.get("app_name", "TeacherAT"),
            "tool_name_ar": settings.get("tool_name_ar", "الأداة التعليمية TeacherAT"),
            "slogan": settings.get("slogan", "Education Beyond Limits"),
        }

    if "public_contact" not in settings:
        settings["public_contact"] = settings.get("contact", {})

    settings["public_contact"].setdefault("email", "Abdelbassetbachiri@gmail.com")
    settings["public_contact"].setdefault("whatsapp_local", "059462344")
    settings["public_contact"].setdefault("whatsapp_international", "+21359462344")
    settings["public_contact"].setdefault("location_ar", "الجزائر - المسيلة - عين الملح")

    return settings


def load_catalog() -> Dict[str, Any]:
    if not CATALOG_FILE.exists():
        return {"grades": []}
    return read_json(CATALOG_FILE)


def normalize_text(text: str) -> str:
    text = str(text or "").strip().lower()
    replacements = {"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"}
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = "".join(
        ch for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )
    return " ".join(text.split())



# ============================================================
# TeacherAT access helpers
# ============================================================

def normalize_student_grade(raw_grade):
    """Normalize legacy registration values to the canonical TeacherAT grade ids."""
    value = str(raw_grade or "").strip()
    am_aliases = {"1AM": "1MS", "2AM": "2MS", "3AM": "3MS", "4AM": "4MS"}
    if value.upper() in am_aliases:
        return am_aliases[value.upper()]
    direct = {
        "1": "1AP", "2": "2AP", "3": "3AP", "4": "4AP", "5": "5AP",
        "grade1": "1AP", "grade2": "2AP", "grade3": "3AP", "grade4": "4AP", "grade5": "5AP",
        "primary_1": "1AP", "primary_2": "2AP", "primary_3": "3AP", "primary_4": "4AP", "primary_5": "5AP",
        "middle_1": "1MS", "middle_2": "2MS", "middle_3": "3MS", "middle_4": "4MS", "bem": "4MS",
        "1Sec": "1AS", "2Sec": "2AS", "3Sec": "3AS", "bac": "3AS",
    }
    if value in direct:
        return direct[value]
    if value.startswith("secondary_1"):
        return "1AS"
    if value.startswith("secondary_2"):
        return "2AS"
    if value.startswith("secondary_3") or value.startswith("bac_"):
        return "3AS"
    return value


def teacher_at_grade_code(raw_grade):
    """Map stored student-grade values to the notebook's public grade codes."""
    normalized = str(normalize_student_grade(raw_grade) or "").strip().upper()
    aliases = {
        "1MS": "1AM", "2MS": "2AM", "3MS": "3AM", "4MS": "4AM",
        "MIDDLE_1": "1AM", "MIDDLE_2": "2AM", "MIDDLE_3": "3AM", "MIDDLE_4": "4AM",
    }
    code = aliases.get(normalized, normalized)
    return code if code in {"3AP", "4AP", "5AP", "1AM", "2AM", "3AM", "4AM"} else None


def teacher_at_student_releases():
    return tuple(release for release in TEACHER_AT_RELEASES if release["audience"] == "student")


def teacher_at_teacher_releases():
    return tuple(release for release in TEACHER_AT_RELEASES if release["audience"] == "teacher")


def teacher_at_release_for_grade(raw_grade):
    grade_code = teacher_at_grade_code(raw_grade)
    if not grade_code:
        return None
    return next(
        (release for release in teacher_at_student_releases() if grade_code in release["grade_codes"]),
        None,
    )


def teacher_at_release_groups():
    student_releases = teacher_at_student_releases()
    return {
        "teacher": teacher_at_teacher_releases(),
        "student_primary": tuple(release for release in student_releases if release["stage"] == "primary"),
        "student_middle": tuple(release for release in student_releases if release["stage"] == "middle"),
    }


def teacher_at_whatsapp_url(edition_key=None, grade_code=None):
    release = next((item for item in TEACHER_AT_RELEASES if item["key"] == edition_key), None)
    edition_label = release["label_en"] if release else "TeacherAT Windows notebook"
    level_label = grade_code or ""
    message = (
        "مرحبًا، أريد تفعيل كراسة الدروس TeacherAT.\n"
        f"النسخة المطلوبة: {edition_label}\n"
        f"المستوى: {level_label}\n"
        "سأرسل إثبات الدفع وMachine ID واسم العميل."
    )
    whatsapp_number = (TEACHERAT_WHATSAPP or "+213559462344").strip().replace("+", "")
    return f"https://wa.me/{whatsapp_number}?text={quote(message)}"


def normalize_student_stream(raw_grade):
    value = str(raw_grade or "").strip()
    mapping = {
        "secondary_1_science_tech": "common_science_technology",
        "secondary_1_letters": "common_literature",
        "secondary_2_experimental_science": "experimental_sciences",
        "secondary_2_mathematics": "mathematics",
        "secondary_2_technical_math": "technical_math_civil",
        "secondary_2_management_economy": "management_economics",
        "secondary_2_letters_philosophy": "literature_philosophy",
        "secondary_2_foreign_languages": "foreign_languages",
        "secondary_3_experimental_science": "experimental_sciences",
        "secondary_3_mathematics": "mathematics",
        "secondary_3_technical_math": "technical_math_civil",
        "secondary_3_management_economy": "management_economics",
        "secondary_3_letters_philosophy": "literature_philosophy",
        "secondary_3_foreign_languages": "foreign_languages",
        "bac_experimental_science": "experimental_sciences",
        "bac_mathematics": "mathematics",
        "bac_technical_math": "technical_math_civil",
        "bac_management_economy": "management_economics",
        "bac_letters_philosophy": "literature_philosophy",
        "bac_foreign_languages": "foreign_languages",
    }
    return mapping.get(value)


def get_lesson_grade_id(lesson):
    try:
        return lesson.unit.subject.grade.grade_id
    except Exception:
        return None


def student_can_access_grade(grade_id):
    if not current_user.is_authenticated:
        return False
    if getattr(current_user, "role", None) in ["admin", "teacher"]:
        return True
    if getattr(current_user, "role", None) != "student" or not current_user.student_profile:
        return False
    student_grade = normalize_student_grade(current_user.student_profile.grade)
    target_grade = normalize_student_grade(grade_id)
    if is_foundation_grade(str(grade_id or "")):
        return True
    return student_grade == target_grade


def require_grade_access(grade):
    if not grade:
        return render_template("404.html", message="لم يتم العثور على المستوى.", alpha_state="try_again"), 404
    if not current_user.is_authenticated:
        return render_template("404.html", message="هذه الصفحة خاصة بصاحب المحتوى.", alpha_state="locked"), 403
    if current_user.role == "admin":
        return None
    grade_id = normalize_student_grade(getattr(grade, "grade_id", ""))
    if current_user.role == "teacher":
        teacher = current_user.teacher_profile
        allowed = {normalize_student_grade(x) for x in teacher_grade_list(teacher)} if teacher else set()
        if grade_id in allowed or is_foundation_grade(grade_id):
            return None
    if current_user.role == "student" and user_has_school_grade_scope(current_user, grade_id):
        return None
    return render_template("404.html", message="الدروس والدورات خاصة بالأستاذ صاحب المحتوى وليست ضمن اشتراك الأدوات والألعاب.", alpha_state="locked"), 403


def teacher_subject_list(teacher):
    if not teacher or not getattr(teacher, "teaching_subjects", None):
        return []
    items = [item.strip() for item in teacher.teaching_subjects.split(",") if item.strip()]
    # Registration UI historically used "english" for foundation teachers,
    # while the foundation content tree uses "english_foundation".
    if getattr(teacher, "teaching_stage", None) == "foundation" and "english" in items and "english_foundation" not in items:
        items.append("english_foundation")
    return items


def teacher_grade_list(teacher):
    if not teacher or not getattr(teacher, "teaching_grades", None):
        return []
    result = []
    for item in [item.strip() for item in teacher.teaching_grades.split(",") if item.strip()]:
        result.append(item if is_foundation_grade(item) else normalize_student_grade(item))
    return list(dict.fromkeys(result))


def grade_display_name(grade_id):
    grade = ContentGrade.query.filter_by(grade_id=grade_id).first()
    if grade:
        return grade.name_ar
    # Timetable grades keep a readable Arabic label even before the content tree
    # is seeded, so a raw code such as "5AP" never reaches the interface.
    return SCHEDULE_GRADE_LABELS.get(str(grade_id or "").strip(), grade_id)


def subject_display_name(subject_id):
    subject = ContentSubject.query.filter_by(subject_id=subject_id).first()
    return subject.name_ar if subject else subject_id


def unique_subjects_for_dropdown(grade_id=None):
    """Return one clean option per subject id/name from the v2 content tree."""
    subjects = ContentSubject.query.order_by(ContentSubject.name_ar.asc(), ContentSubject.subject_id.asc()).all()
    seen = set()
    result = []
    for subject in subjects:
        if grade_id:
            grade = subject.grade
            if not grade or grade.grade_id != grade_id:
                continue
        key = subject.subject_id or subject.name_ar
        if key in seen:
            continue
        seen.add(key)
        result.append(subject)
    return result




# ============================================================
# Subscription helpers
# ============================================================

_EDUCATIONAL_ACCESS_SCHEMA_READY = False

@app.before_request
def ensure_educational_access_schema():
    """Create only the new entitlement table when absent; never alter legacy tables."""
    global _EDUCATIONAL_ACCESS_SCHEMA_READY
    if _EDUCATIONAL_ACCESS_SCHEMA_READY:
        return None
    try:
        EducationalAccessRequest.__table__.create(bind=db.engine, checkfirst=True)
        _EDUCATIONAL_ACCESS_SCHEMA_READY = True
    except Exception:
        logger.exception("Could not ensure educational_access_request table")
    return None


def expire_due_subscriptions():
    """Mark elapsed subscriptions as expired without disabling the student account."""
    now = datetime.utcnow()
    changed = SubscriptionRequest.query.filter(
        SubscriptionRequest.status == "active",
        SubscriptionRequest.expires_at.isnot(None),
        SubscriptionRequest.expires_at < now,
    ).update({SubscriptionRequest.status: "expired"}, synchronize_session=False)
    if changed:
        db.session.commit()


def active_subscription(student_id, subscription_type, teacher_id=None, course_id=None):
    expire_due_subscriptions()
    query = SubscriptionRequest.query.filter_by(
        student_id=student_id,
        subscription_type=subscription_type,
        status="active"
    )

    if teacher_id is not None:
        query = query.filter_by(teacher_id=teacher_id)

    if course_id is not None:
        query = query.filter_by(course_id=course_id)

    now = datetime.utcnow()

    return (
        query
        .filter((SubscriptionRequest.expires_at == None) | (SubscriptionRequest.expires_at >= now))
        .first()
    )


def has_active_content_subscription(student, teacher_id):
    """True only for an active content subscription with this exact teacher."""
    if not student or not teacher_id:
        return False

    return active_subscription(
        student_id=student.id,
        subscription_type="content",
        teacher_id=teacher_id
    ) is not None


def has_any_active_content_subscription(student):
    """Shared TeacherAT-tool entitlement.

    One active CONTENT subscription with any teacher unlocks the single shared
    JSON educational tool. It does NOT unlock another teacher's premium lessons.
    """
    if not student:
        return False

    return active_subscription(
        student_id=student.id,
        subscription_type="content"
    ) is not None


def has_active_live_subscription(student, course_id):
    if not student or not course_id:
        return False

    return active_subscription(
        student_id=student.id,
        subscription_type="live",
        course_id=course_id
    ) is not None


def pending_subscription(student_id, subscription_type, teacher_id=None, course_id=None):
    query = SubscriptionRequest.query.filter_by(
        student_id=student_id,
        subscription_type=subscription_type,
        status="pending"
    )

    if teacher_id is not None:
        query = query.filter_by(teacher_id=teacher_id)

    if course_id is not None:
        query = query.filter_by(course_id=course_id)

    return query.first()


def subscription_days_remaining(subscription):
    """Return the number of calendar days remaining for an active subscription."""
    if not subscription or not subscription.expires_at:
        return None
    remaining = subscription.expires_at - datetime.utcnow()
    if remaining.total_seconds() <= 0:
        return 0
    return max(1, remaining.days + (1 if remaining.seconds else 0))


def expire_due_educational_access():
    now = datetime.utcnow()
    changed = EducationalAccessRequest.query.filter(
        EducationalAccessRequest.status == "active",
        EducationalAccessRequest.expires_at.isnot(None),
        EducationalAccessRequest.expires_at < now,
    ).update({EducationalAccessRequest.status: "expired"}, synchronize_session=False)
    if changed:
        db.session.commit()

# Subscription scopes accepted by EducationalAccessRequest.grade_id.
# A school-year scope unlocks only its own grade (lessons + tool + games).
# The CEFR scope unlocks the A0-C2 platform only and never mixes with grades.
SCHOOL_SUBSCRIPTION_SCOPES = (
    "3AP", "4AP", "5AP", "1MS", "2MS", "3MS", "4MS",
)


def is_school_subscription_scope(grade_id) -> bool:
    return normalize_student_grade(grade_id) in SCHOOL_SUBSCRIPTION_SCOPES


def is_cefr_subscription_scope(grade_id) -> bool:
    return str(grade_id or "").strip().lower() == FOUNDATION_COURSE_ACCESS_ID


def is_valid_subscription_scope(grade_id) -> bool:
    return is_school_subscription_scope(grade_id) or is_cefr_subscription_scope(grade_id)


def access_scope_for(target_id, enrollment_track=None):
    """Resolve the single subscription scope that controls one content target.

    Returns None when the target cannot be purchased (unknown level or
    incomplete structure such as 1AP/2AP/secondary).
    """
    if enrollment_track == "english_levels":
        return FOUNDATION_COURSE_ACCESS_ID
    raw = str(target_id or "").strip()
    if is_foundation_grade(raw) or raw.lower() == FOUNDATION_COURSE_ACCESS_ID:
        return FOUNDATION_COURSE_ACCESS_ID
    normalized = normalize_student_grade(raw)
    if normalized in SCHOOL_SUBSCRIPTION_SCOPES:
        return normalized
    return None


def active_educational_access(user, grade_id):
    """Return the active entitlement for one exact scope.

    Checks everything in strict scope isolation: a 3AP request never unlocks
    4AP, and neither of them unlocks the A0-C2 platform (or the reverse).
    """
    if not user or not getattr(user, "is_authenticated", False):
        return None
    scope = access_scope_for(grade_id)
    if not scope:
        return None
    expire_due_educational_access()
    now = datetime.utcnow()
    req = (EducationalAccessRequest.query
           .filter_by(user_id=user.id, grade_id=scope, status="active")
           .filter((EducationalAccessRequest.expires_at == None) | (EducationalAccessRequest.expires_at >= now))
           .order_by(EducationalAccessRequest.expires_at.desc())
           .first())
    return req or None


def active_educational_accesses(user):
    """All active entitlements of one user (one row per scope)."""
    if not user or not getattr(user, "is_authenticated", False):
        return {}
    expire_due_educational_access()
    now = datetime.utcnow()
    rows = (EducationalAccessRequest.query
            .filter_by(user_id=user.id, status="active")
            .filter((EducationalAccessRequest.expires_at == None) | (EducationalAccessRequest.expires_at >= now))
            .order_by(EducationalAccessRequest.expires_at.desc())
            .all())
    result = {}
    for row in rows:
        scope = access_scope_for(row.grade_id)
        if scope and scope not in result:
            result[scope] = row
    return result


def can_access_scope(user, scope) -> bool:
    """Unified check used by lessons, tool, and games routes."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.role == "admin":
        return True
    return active_educational_access(user, scope) is not None


def user_has_english_level_scope(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.role == "admin":
        return True
    if user.role == "student" and user.student_profile:
        profile = user.student_profile
        if getattr(profile, "enrollment_track", None) == "english_levels":
            return True
        if is_foundation_grade(getattr(profile, "grade", "") or ""):
            return True
    if user.role == "teacher" and user.teacher_profile:
        teacher = user.teacher_profile
        return any(is_foundation_grade(item) for item in teacher_grade_list(teacher)) or getattr(teacher, "teaching_stage", None) == "foundation"
    return False


def user_has_school_grade_scope(user, grade_id) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if user.role == "admin":
        return True
    if user.role == "student" and user.student_profile:
        return normalize_student_grade(user.student_profile.grade) == normalize_student_grade(grade_id)
    if user.role == "teacher" and user.teacher_profile:
        teacher = user.teacher_profile
        return normalize_student_grade(grade_id) in {normalize_student_grade(x) for x in teacher_grade_list(teacher)}
    return False

def pending_educational_access(user, grade_id):
    if not user or not getattr(user, "is_authenticated", False):
        return None
    scope = access_scope_for(grade_id)
    if not scope:
        return None
    return EducationalAccessRequest.query.filter_by(
        user_id=user.id, grade_id=scope, status="pending"
    ).order_by(EducationalAccessRequest.created_at.desc()).first()

def user_can_subscribe_grade(user, grade_id):
    scope = access_scope_for(grade_id)
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if not scope:
        return False
    if scope == FOUNDATION_COURSE_ACCESS_ID:
        return user.role in {"student", "teacher"}
    if user.role == "student":
        return bool(user.student_profile and normalize_student_grade(user.student_profile.grade) == scope)
    return user.role == "teacher"


def _normalized_peak_race_code(value):
    normalized = re.sub(r"[\s-]", "", str(value or "")).upper()
    if normalized.startswith("PR"):
        normalized = normalized[2:]
    return normalized if re.fullmatch(r"[A-F0-9]{36}", normalized) else None


def issue_peak_race_activation_code(grade_id, created_by_id):
    normalized_grade = normalize_student_grade(grade_id)
    if normalized_grade not in FREE_TRIAL_GRADES:
        raise ValueError("Unsupported Peak Race grade")

    raw_code = secrets.token_hex(18).upper()
    display_code = "PR-" + "-".join(
        raw_code[index:index + 4] for index in range(0, len(raw_code), 4)
    )
    record = PeakRaceActivationCode(
        code_digest=hashlib.sha256(raw_code.encode("ascii")).hexdigest(),
        grade_id=normalized_grade,
        created_by_id=created_by_id,
    )
    db.session.add(record)
    db.session.commit()
    return record, display_code


def redeem_peak_race_activation_code(user, grade_id, code):
    normalized_grade = normalize_student_grade(grade_id)
    normalized_code = _normalized_peak_race_code(code)
    if (
        not normalized_code
        or normalized_grade not in FREE_TRIAL_GRADES
        or not user_can_subscribe_grade(user, normalized_grade)
    ):
        return None, "invalid"

    code_digest = hashlib.sha256(normalized_code.encode("ascii")).hexdigest()
    record = (
        PeakRaceActivationCode.query
        .filter_by(code_digest=code_digest)
        .with_for_update()
        .first()
    )
    if not record or record.is_redeemed or record.grade_id != normalized_grade:
        return None, "invalid"

    now = datetime.utcnow()
    current_access = active_educational_access(user, normalized_grade)
    if current_access and not getattr(current_access, "expires_at", None):
        return None, "already_active"

    starts_at = max(now, current_access.expires_at) if current_access else now
    access_request = EducationalAccessRequest(
        user_id=user.id,
        grade_id=normalized_grade,
        status="active",
        price_dzd=CONTENT_SUBSCRIPTION_PRICE_DZD,
        payment_method="activation_code",
        payment_reference=f"PR-{record.id}",
        starts_at=starts_at,
        expires_at=starts_at + timedelta(days=SUBSCRIPTION_DURATION_DAYS),
    )
    db.session.add(access_request)
    db.session.flush()
    record.redeemed_by_id = user.id
    record.redeemed_at = now
    record.access_request_id = access_request.id
    db.session.commit()
    return access_request, None


def foundation_grade_ids():
    return [
        "english_foundation_a0",
        "english_foundation_a1",
        "english_foundation_a2",
        "english_foundation_b1",
        "english_foundation_b2",
        "english_foundation_c1",
        "english_foundation_c2",
    ]


def is_foundation_grade(grade_id):
    return str(grade_id or "").startswith("english_foundation_")


TOOL_LEVEL_DEFINITIONS = [
    {"grade_id": "1AP", "stage": "primary", "name_ar": "السنة الأولى ابتدائي", "name_en": "1st Primary"},
    {"grade_id": "2AP", "stage": "primary", "name_ar": "السنة الثانية ابتدائي", "name_en": "2nd Primary"},
    {"grade_id": "3AP", "stage": "primary", "name_ar": "السنة الثالثة ابتدائي", "name_en": "3rd Primary"},
    {"grade_id": "4AP", "stage": "primary", "name_ar": "السنة الرابعة ابتدائي", "name_en": "4th Primary"},
    {"grade_id": "5AP", "stage": "primary", "name_ar": "السنة الخامسة ابتدائي", "name_en": "5th Primary"},
    {"grade_id": "1MS", "stage": "middle", "name_ar": "السنة الأولى متوسط", "name_en": "1st Middle"},
    {"grade_id": "2MS", "stage": "middle", "name_ar": "السنة الثانية متوسط", "name_en": "2nd Middle"},
    {"grade_id": "3MS", "stage": "middle", "name_ar": "السنة الثالثة متوسط", "name_en": "3rd Middle"},
    {"grade_id": "4MS", "stage": "middle", "name_ar": "السنة الرابعة متوسط", "name_en": "4th Middle"},
    {"grade_id": "1AS", "stage": "secondary", "name_ar": "السنة الأولى ثانوي", "name_en": "1st Secondary"},
    {"grade_id": "2AS", "stage": "secondary", "name_ar": "السنة الثانية ثانوي", "name_en": "2nd Secondary"},
    {"grade_id": "3AS", "stage": "secondary", "name_ar": "السنة الثالثة ثانوي", "name_en": "3rd Secondary"},
]


def tool_levels_for_view():
    available = {}
    for grade in get_grades():
        available[normalize_student_grade(grade.get("grade_id"))] = grade

    student_grade = None
    if current_user.is_authenticated and getattr(current_user, "role", None) == "student" and current_user.student_profile:
        student_grade = normalize_student_grade(current_user.student_profile.grade)

    result = []
    for definition in TOOL_LEVEL_DEFINITIONS:
        if student_grade and definition["grade_id"] != student_grade:
            continue
        row = dict(definition)
        catalog_grade = available.get(definition["grade_id"])
        row["available"] = bool(catalog_grade)
        row["route_grade_id"] = catalog_grade.get("grade_id") if catalog_grade else None
        result.append(row)
    return result


def tool_grade_access_denied(grade_id):
    # Browsing the curriculum structure is public; premium enforcement happens
    # on the actual Tool lesson/quiz route, where free sample IDs are known.
    return False



def _resource_rule(resource_type, resource_key):
    return AccessRule.query.filter_by(resource_type=resource_type, resource_key=resource_key, is_active=True).first()


def _rule_is_free_now(rule):
    if not rule or rule.access_mode != "free":
        return False
    now = datetime.utcnow()
    if rule.starts_at and rule.starts_at > now:
        return False
    if rule.ends_at and rule.ends_at < now:
        return False
    return True


def student_has_level_bundle(student, grade_id):
    """Compatibility helper for legacy templates; new entitlement is user-based."""
    if not student or not getattr(student, "user", None):
        return False
    return active_educational_access(student.user, grade_id) is not None


def resource_access(resource_type, resource_key, grade_id, *, lesson_id=None, consume_trial=False):
    """Server-side Tools/Games access. Teacher role alone never unlocks premium content."""
    grade_id = normalize_student_grade(grade_id)
    kind = "game" if resource_type == "game" else "tool"
    if lesson_id and is_free_trial_item(kind, grade_id, lesson_id):
        return True, "free_trial"
    if current_user.is_authenticated and current_user.role == "admin":
        return True, "admin"
    if current_user.is_authenticated and current_user.role in {"student", "teacher"}:
        # Same unified rule as lessons: only the exact scope of this grade opens
        # the tool/games, never a CEFR subscription and never another grade.
        scope = access_scope_for(grade_id)
        if scope and active_educational_access(current_user, scope):
            return True, "subscription"
        return False, "subscribe"
    return False, "register"


def resource_locked_page(reason, grade_id):
    grade_id = normalize_student_grade(grade_id)
    if reason == "register":
        return render_template(
            "page.html", title="جرّب مجانًا أو أنشئ حسابًا",
            content="يمكنك تجربة العينات المجانية من الصفحة الرئيسية. لفتح جميع الأدوات التعليمية والألعاب لهذه السنة، سجّل الدخول ثم اشترك بـ1000 دج.",
            action_url=url_for("login"), action_label="تسجيل الدخول", alpha_state="locked"
        ), 403
    return render_template(
        "page.html", title="هذا المحتوى يحتاج اشتراك السنة",
        content=f"اشتراك TeacherAT بقيمة 1000 دج لمدة 31 يومًا يفتح دروس وأدوات وألعاب اللغة الإنجليزية لمستوى {grade_id} فقط.",
        action_url=url_for("educational_access_payment", grade_id=grade_id), action_label="الاشتراك بـ1000 دج", alpha_state="locked"
    ), 403


def preserved_lesson_access(student, lesson):
    if not student or not lesson:
        return False
    now = datetime.utcnow()
    return PreservedLessonEntitlement.query.filter(
        PreservedLessonEntitlement.student_id == student.id,
        PreservedLessonEntitlement.lesson_id == lesson.id,
        PreservedLessonEntitlement.expires_at >= now,
    ).first() is not None


def allowed_payment_file(filename):
    if not filename or "." not in filename:
        return False
    extension = filename.rsplit(".", 1)[1].lower()
    if extension in BLOCKED_PAYMENT_EXTENSIONS:
        return False
    return extension in ALLOWED_PAYMENT_EXTENSIONS


def upload_signature_is_valid(file_storage, allowed_kind):
    """Small magic-byte check so renamed HTML/executable files are not accepted."""
    if not file_storage:
        return False
    position = file_storage.stream.tell()
    head = file_storage.stream.read(16)
    file_storage.stream.seek(position)
    kind = str(allowed_kind or "").lower()
    if kind == "pdf":
        return head.startswith(b"%PDF")
    if kind in {"jpg", "jpeg", "image_jpeg"}:
        return head.startswith(b"\xff\xd8\xff")
    if kind in {"png", "image_png"}:
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "webp":
        return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if kind == "gif":
        return head.startswith(b"GIF87a") or head.startswith(b"GIF89a")
    if kind == "bmp":
        return head.startswith(b"BM")
    if kind in {"heic", "heif"}:
        return len(head) >= 12 and head[4:8] == b"ftyp"
    if kind in {"tif", "tiff"}:
        return head.startswith(b"II*\x00") or head.startswith(b"MM\x00*")
    if kind == "docx":
        return head.startswith(b"PK\x03\x04")
    if kind == "doc":
        return head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") or head.startswith(b"PK\x03\x04")
    if kind == "txt":
        if b"\x00" in head:
            return False
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head.decode("cp1256")
            except UnicodeDecodeError:
                return False
        return not head.lstrip().lower().startswith((b"<!doctype", b"<html", b"<script", b"<?php"))
    if kind == "mp4":
        return len(head) >= 12 and head[4:8] == b"ftyp"
    if kind == "mp3":
        return head.startswith(b"ID3") or head[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"}
    return False


def validate_payment_upload(file_storage):
    if not file_storage or not file_storage.filename or not allowed_payment_file(file_storage.filename):
        return False
    extension = file_storage.filename.rsplit(".", 1)[1].lower()
    return upload_signature_is_valid(file_storage, extension)


def trusted_payment_content_type(filename: str) -> str:
    """Return a server-controlled MIME type after payment-file validation."""
    extension = str(filename or "").rsplit(".", 1)[-1].lower() if "." in str(filename or "") else ""
    return {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "gif": "image/gif",
        "bmp": "image/bmp",
        "heic": "image/heic",
        "heif": "image/heif",
        "tif": "image/tiff",
        "tiff": "image/tiff",
        "pdf": "application/pdf",
        "doc": "application/msword",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain; charset=utf-8",
    }.get(extension, "application/octet-stream")


_rate_limit_table_ready = False

def _trusted_client_ip() -> str:
    """Return a client IP without trusting a user-supplied X-Forwarded-For header.

    On Vercel we use the platform-generated X-Vercel-Forwarded-For value.
    Outside Vercel we use the WSGI peer address directly.
    """
    if os.getenv("VERCEL"):
        forwarded = (request.headers.get("X-Vercel-Forwarded-For") or "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded[:100]
    return (request.remote_addr or "unknown")[:100]

def _rate_identity(key: str) -> str:
    return f"{str(key)[:100]}:{_trusted_client_ip()}"[:255]

def _ensure_rate_limit_table() -> None:
    """Create the small shared throttle table when first needed.

    The table lives in the same persistent database as the rest of TeacherAT,
    so counters are shared across Vercel Function instances and survive cold
    starts. CREATE TABLE IF NOT EXISTS keeps deployment backward-compatible and
    avoids requiring a separate manual migration before the first request.
    """
    global _rate_limit_table_ready
    if _rate_limit_table_ready:
        return
    db.session.execute(text(
        """
        CREATE TABLE IF NOT EXISTS teacherat_rate_limit (
            identity VARCHAR(255) PRIMARY KEY,
            window_started_epoch DOUBLE PRECISION NOT NULL,
            event_count INTEGER NOT NULL DEFAULT 0,
            updated_at_epoch DOUBLE PRECISION NOT NULL
        )
        """
    ))
    db.session.commit()
    _rate_limit_table_ready = True

def _session_rate_state(key: str, window_seconds: int, now: float):
    store = dict(session.get("_teacherat_rate_limits", {}) or {})
    events = [float(v) for v in store.get(key, []) if now - float(v) < window_seconds]
    store[key] = events
    session["_teacherat_rate_limits"] = store
    return store, events

def session_rate_limited(key: str, limit: int, window_seconds: int) -> bool:
    now = datetime.utcnow().timestamp()
    identity = _rate_identity(key)
    _, session_events = _session_rate_state(key, window_seconds, now)

    try:
        _ensure_rate_limit_table()
        row = db.session.execute(
            text(
                "SELECT window_started_epoch, event_count "
                "FROM teacherat_rate_limit WHERE identity = :identity"
            ),
            {"identity": identity},
        ).mappings().first()
        if not row or now - float(row["window_started_epoch"]) >= window_seconds:
            db_limited = False
        else:
            db_limited = int(row["event_count"]) >= int(limit)
    except Exception:
        db.session.rollback()
        logger.exception("Shared rate-limit lookup failed; using session fallback")
        db_limited = False

    return db_limited or len(session_events) >= limit

def record_rate_event(key: str, window_seconds: int) -> None:
    now = datetime.utcnow().timestamp()
    identity = _rate_identity(key)

    try:
        _ensure_rate_limit_table()
        # Atomic UPSERT: every Vercel instance increments the same database row.
        db.session.execute(
            text(
                """
                INSERT INTO teacherat_rate_limit
                    (identity, window_started_epoch, event_count, updated_at_epoch)
                VALUES (:identity, :now, 1, :now)
                ON CONFLICT (identity) DO UPDATE SET
                    event_count = CASE
                        WHEN (:now - teacherat_rate_limit.window_started_epoch) >= :window_seconds THEN 1
                        ELSE teacherat_rate_limit.event_count + 1
                    END,
                    window_started_epoch = CASE
                        WHEN (:now - teacherat_rate_limit.window_started_epoch) >= :window_seconds THEN :now
                        ELSE teacherat_rate_limit.window_started_epoch
                    END,
                    updated_at_epoch = :now
                """
            ),
            {"identity": identity, "now": now, "window_seconds": int(window_seconds)},
        )
        # Opportunistic cleanup keeps the shared table small without a cron job.
        db.session.execute(
            text("DELETE FROM teacherat_rate_limit WHERE updated_at_epoch < :cutoff"),
            {"cutoff": now - (7 * 24 * 60 * 60)},
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Shared rate-limit update failed; retaining session fallback")

    store, events = _session_rate_state(key, window_seconds, now)
    events.append(now)
    store[key] = events[-20:]
    session["_teacherat_rate_limits"] = store

def clear_rate_events(key: str) -> None:
    # Clear only the successful browser session. The shared IP counter remains
    # until its short window expires, which resists rapid credential stuffing.
    store = dict(session.get("_teacherat_rate_limits", {}) or {})
    if key in store:
        store.pop(key, None)
        session["_teacherat_rate_limits"] = store


def validate_cv_upload(file_storage):
    return bool(
        file_storage
        and file_storage.filename
        and file_storage.filename.lower().endswith(".pdf")
        and upload_signature_is_valid(file_storage, "pdf")
    )


def validate_lesson_upload(file_storage, file_type):
    if not file_storage or not file_storage.filename or "." not in file_storage.filename:
        return False
    extension = file_storage.filename.rsplit(".", 1)[1].lower()
    allowed = {
        "pdf": {"pdf"},
        "image": {"jpg", "jpeg", "png"},
        "video": {"mp4"},
        "audio": {"mp3"},
    }
    if file_type not in allowed or extension not in allowed[file_type]:
        return False
    return upload_signature_is_valid(file_storage, extension)

def get_grades() -> List[Dict[str, Any]]:
    return load_catalog().get("grades", [])


def get_grade(grade_id: str) -> Optional[Dict[str, Any]]:
    return next(
        (
            grade
            for grade in get_grades()
            if grade.get("grade_id") == grade_id
        ),
        None,
    )


def catalog_grade_id_for(raw_grade: str) -> Optional[str]:
    """Resolve the catalog.json grade id for a student grade code.

    Catalog grade ids are "grade3"/"grade4"/"grade5"/"1MS".."4MS", while the
    student-facing codes are "3AP"/"4AP"/"5AP"/"1MS".."4MS". Routes such as
    lesson_page() look grades up by catalog id, so any URL handed to them must
    use the catalog id and never the student-facing code.
    """
    wanted = normalize_student_grade(raw_grade)
    if not wanted:
        return None
    for grade in get_grades():
        grade_id = str(grade.get("grade_id") or "")
        if grade_id and normalize_student_grade(grade_id) == wanted:
            return grade_id
    return None


def get_subject(grade_id: str, subject_id: str) -> Optional[Dict[str, Any]]:
    grade = get_grade(grade_id)

    if not grade:
        return None

    return next(
        (
            subject
            for subject in grade.get("subjects", [])
            if subject.get("subject_id") == subject_id
        ),
        None,
    )


def load_subject_index(
    grade_id: str,
    subject_id: str,
) -> Optional[Dict[str, Any]]:
    subject = get_subject(grade_id, subject_id)

    if not subject:
        return None

    path = BASE_DIR / subject.get("path", "")

    if not path.exists():
        return None

    return read_json(path)


def get_terms(
    grade_id: str,
    subject_id: str,
) -> List[Dict[str, Any]]:
    subject_index = load_subject_index(grade_id, subject_id)

    if not subject_index:
        return []

    return subject_index.get("terms", [])


def get_term(
    grade_id: str,
    subject_id: str,
    term_id: str,
) -> Optional[Dict[str, Any]]:
    return next(
        (
            term
            for term in get_terms(grade_id, subject_id)
            if term.get("term_id") == term_id
        ),
        None,
    )


def load_units_from_term(
    grade_id: str,
    subject_id: str,
    term_id: str,
) -> List[Dict[str, Any]]:
    term = get_term(grade_id, subject_id, term_id)

    if not term:
        return []

    term_path = BASE_DIR / term.get("path", "")

    if not term_path.exists():
        return []

    units: List[Dict[str, Any]] = []

    for unit_file in sorted(term_path.glob("*.json")):
        try:
            unit_data = read_json(unit_file)
            unit_data["_file_name"] = unit_file.name
            units.append(unit_data)
        except json.JSONDecodeError:
            continue

    return sorted(
        units,
        key=lambda unit: unit.get("unit_order", 999),
    )


def find_unit(
    grade_id: str,
    subject_id: str,
    term_id: str,
    unit_id: str,
) -> Optional[Dict[str, Any]]:
    return next(
        (
            unit
            for unit in load_units_from_term(
                grade_id,
                subject_id,
                term_id,
            )
            if unit.get("unit_id") == unit_id
        ),
        None,
    )


def find_lesson(
    unit: Dict[str, Any],
    lesson_id: str,
) -> Optional[Dict[str, Any]]:
    return next(
        (
            lesson
            for lesson in unit.get("lessons", [])
            if lesson.get("lesson_id") == lesson_id
        ),
        None,
    )


def catalog_tool_lesson_exists(
    grade_id: str,
    subject_id: str,
    term_id: str,
    unit_id: str,
    lesson_id: str,
) -> bool:
    """True only when lesson_page() can resolve this exact catalog path."""
    if not (grade_id and subject_id and term_id and unit_id and lesson_id):
        return False
    unit = find_unit(grade_id, subject_id, term_id, unit_id)
    if not unit:
        return False
    return find_lesson(unit, lesson_id) is not None


def catalog_tool_target(
    grade_id: str,
    subject_id: str,
    term_id: str,
    unit_id: str,
    lesson_id: str,
) -> Optional[tuple]:
    """Resolve the (term_id, unit_id) that actually holds this lesson in catalog.json.

    Lesson Content keeps its own term ids (term1/term2/...), while some grades
    group the identical units and lesson ids under a single catalog term (middle
    school uses "curriculum"). Matching on the unit/lesson ids finds the real
    container so the Tool link opens instead of hitting "حدث خطأ".
    """
    if catalog_tool_lesson_exists(grade_id, subject_id, term_id, unit_id, lesson_id):
        return term_id, unit_id
    if not (grade_id and subject_id and unit_id and lesson_id):
        return None
    for term in get_terms(grade_id, subject_id):
        candidate_term_id = str(term.get("term_id") or "")
        if not candidate_term_id or candidate_term_id == term_id:
            continue
        unit = find_unit(grade_id, subject_id, candidate_term_id, unit_id)
        if unit and find_lesson(unit, lesson_id):
            return candidate_term_id, unit_id
    return None


def is_free_lesson(lesson: Dict[str, Any]) -> bool:
    return (
        lesson.get("access") == "free"
        or lesson.get("is_free") is True
    )


def can_view_lesson(lesson: Dict[str, Any]) -> bool:
    if is_free_lesson(lesson):
        return True

    if not current_user.is_authenticated:
        return False

    if getattr(current_user, "role", None) == "admin":
        return True

    if (
        getattr(current_user, "role", None) == "student"
        and current_user.student_profile
    ):
        return has_any_active_content_subscription(current_user.student_profile)

    return False


def smart_search(query: str) -> List[Dict[str, Any]]:
    q = normalize_text(query)
    if not q:
        return []

    results: List[Dict[str, Any]] = []
    for grade in get_grades():
        for subject in grade.get("subjects", []):
            candidates = [
                grade.get("name_ar", ""),
                grade.get("name_en", ""),
                subject.get("subject_id", ""),
                subject.get("name_ar", ""),
                subject.get("name_en", ""),
                *grade.get("aliases", []),
                *subject.get("aliases", []),
            ]
            normalized = [normalize_text(item) for item in candidates if item]
            exact = q in normalized or any(q in item or item in q for item in normalized)
            fuzzy = max([difflib.SequenceMatcher(None, q, item).ratio() for item in normalized] or [0])

            if exact or fuzzy >= 0.62:
                results.append({"grade": grade, "subject": subject, "score": 1.0 if exact else fuzzy})

    return sorted(results, key=lambda result: result["score"], reverse=True)


def collect_questions(lesson: Dict[str, Any]) -> List[Dict[str, Any]]:
    exercises = lesson.get("exercises", {})
    questions: List[Dict[str, Any]] = []

    for question in exercises.get("multiple_choice", []):
        if question.get("id") and question.get("options"):
            questions.append({"type": "multiple_choice", **question})

    for question in exercises.get("true_false", []):
        if question.get("id"):
            questions.append({
                "type": "true_false",
                **question,
                "options": ["True", "False"],
                "answer": "True" if question.get("answer") is True else "False",
            })

    for question in exercises.get("fill_blanks", []):
        if question.get("id"):
            questions.append({"type": "fill_blanks", **question})

    matching_items = exercises.get("matching", [])
    def matching_target(item: Dict[str, Any]) -> str:
        return str(item.get("right_ar") or item.get("right_en") or "").strip()

    matching_options = list(dict.fromkeys(matching_target(item) for item in matching_items if matching_target(item)))

    for question in matching_items:
        target = matching_target(question)
        if question.get("id") and question.get("left_en") and target:
            has_arabic_target = bool(re.search(r"[\u0600-\u06FF]", target))
            questions.append({
                "type": "matching",
                "id": question.get("id"),
                "instruction_ar": question.get("instruction_ar", "") if has_arabic_target else "",
                "instruction_en": question.get("instruction_en", "") if not has_arabic_target else "",
                "question_ar": f"ما معنى: {question.get('left_en')}؟" if has_arabic_target else "",
                "question_en": (question.get("instruction_en") or f"Choose the correct match for: {question.get('left_en')}") if not has_arabic_target else "",
                "sentence_en": question.get("left_en"),
                "options": matching_options,
                "answer": target,
                "points": question.get("points", 5),
            })

    return questions


def correct_answers(questions: List[Dict[str, Any]], form_data: Dict[str, str]) -> Dict[str, Any]:
    score = 0
    total = sum(int(question.get("points", 0) or 0) for question in questions)
    results = []

    for question in questions:
        question_id = question.get("id")
        user_answer = str(form_data.get(question_id, "")).strip()
        correct_answer = str(question.get("answer", "")).strip()
        accepted_answers = [str(value).strip() for value in (question.get("accepted_answers") or []) if str(value).strip()]
        if correct_answer and correct_answer not in accepted_answers:
            accepted_answers.insert(0, correct_answer)
        if not accepted_answers:
            accepted_answers = [correct_answer]
        # Most educational answers may be compared case-insensitively, but some MCQs
        # intentionally test capitalization or exact spacing (e.g. V vs v, “how old”
        # vs “howold”). If two displayed options collapse to the same normalized text,
        # preserve their exact visible distinction for scoring.
        options = [str(value).strip() for value in (question.get("options") or [])]
        normalized_options = [normalize_text(value) for value in options]
        has_normalized_collision = len(set(normalized_options)) < len(normalized_options)
        if has_normalized_collision:
            user_exact = user_answer.replace("’", "'").replace("‘", "'")
            accepted_exact = [value.replace("’", "'").replace("‘", "'") for value in accepted_answers]
            is_correct = user_exact in accepted_exact
        else:
            is_correct = any(normalize_text(user_answer) == normalize_text(value) for value in accepted_answers)

        if is_correct:
            score += int(question.get("points", 0) or 0)

        results.append({
            "question": question,
            "user_answer": user_answer,
            "correct_answer": correct_answer,
            "is_correct": is_correct,
        })

    return {
        "score": score,
        "total": total,
        "percentage": round((score / total) * 100) if total else 0,
        "results": results,
    }


def payment_upload_accept() -> str:
    return ",".join("." + ext for ext in sorted(ALLOWED_PAYMENT_EXTENSIONS))


def payment_upload_max_mb() -> int:
    try:
        return max(1, int(app.config.get("MAX_CONTENT_LENGTH") or 0) // (1024 * 1024))
    except (TypeError, ValueError):
        return 0


def payment_upload_limit_message() -> str:
    return (
        f"تعذر حفظ الملف: حجم الملف أكبر من الحد المسموح ({payment_upload_max_mb()} ميغابايت). "
        "يرجى ضغط الصورة أو رفع ملف أصغر ثم إعادة المحاولة."
    )


@app.context_processor
def inject_global_context():
    return {
        "settings": load_settings(),
        "current_user": current_user,
        "CONTENT_PRICE_LABEL": CONTENT_PRICE_LABEL,
        "LIVE_PRICE_LABEL": LIVE_PRICE_LABEL,
        "CONTENT_SUBSCRIPTION_PRICE_DZD": CONTENT_SUBSCRIPTION_PRICE_DZD,
        "LIVE_SUBSCRIPTION_PRICE_DZD": LIVE_SUBSCRIPTION_PRICE_DZD,
        "PAYMENT_UPLOAD_ACCEPT": payment_upload_accept(),
        "PAYMENT_UPLOAD_MAX_MB": payment_upload_max_mb(),
        "is_free_trial_item": is_free_trial_item,
        "active_educational_access": active_educational_access,
        "pending_educational_access": pending_educational_access,
        "TEACHERAT_BENEFICIARY": TEACHERAT_BENEFICIARY,
        "TEACHERAT_RIP": TEACHERAT_RIP,
        "TEACHERAT_WHATSAPP": TEACHERAT_WHATSAPP,
        "TEACHERAT_EMAIL": TEACHERAT_EMAIL,
        "alpha_states": {
            "welcome": "مرحباً! أنا Alpha AT، سأرافقك في رحلتك التعليمية.",
            "guide": "اختر بهدوء، وسأساعدك خطوة بخطوة.",
            "lesson": "ركز جيداً في المفردات والجمل، ثم جرّب التمارين.",
            "quiz": "أجب بثقة، وتذكر أن الخطأ جزء من التعلم.",
            "success": "أحسنت! نتيجتك ممتازة، استمر في التقدم.",
            "try_again": "لا بأس! حاول مرة أخرى وستتحسن.",
            "locked": "هذا المحتوى خاص بالمشتركين فقط.",
        },
        "alpha_image_for_state": lambda state: "images/alpha/" + {
            "welcome": "alpha_welcome.png",
            "guide": "alpha_normal.png",
            "lesson": "alpha_normal.png",
            "quiz": "alpha_thinking.png",
            "success": "alpha_success.png",
            "try_again": "alpha_try.png",
            "locked": "alpha_normal.png",
        }.get(state or "welcome", "alpha_normal.png"),
    }


@app.route("/googlec8208efc17b795fe.html")
def google_site_verification():
    """Serve the Google Search Console ownership-verification file."""
    verification_file = BASE_DIR / "googlec8208efc17b795fe.html"
    if not verification_file.is_file():
        abort(404)
    return send_file(verification_file, mimetype="text/html")


@app.route("/")
def home():
    # Public trials contain Educational Tools + Games only; Lesson Content remains private.
    return render_template(
        "home.html",
        free_trial_groups=homepage_free_trials(),
        educational_price=CONTENT_SUBSCRIPTION_PRICE_DZD,
        teacher_at_releases=teacher_at_student_releases(),
        teacher_at_release_groups=teacher_at_release_groups(),
        alpha_state="welcome",
    )


@app.route("/TeacherAT")
@app.route("/teacherat")
def teacher_at():
    release_groups = teacher_at_release_groups()
    student_grade_code = None
    student_release = None
    if current_user.is_authenticated and current_user.role == "student" and current_user.student_profile:
        student_grade_code = teacher_at_grade_code(current_user.student_profile.grade)
        student_release = teacher_at_release_for_grade(current_user.student_profile.grade)

    return render_template(
        "teacher_at.html",
        title="كراسة الدروس TeacherAT",
        alpha_state="guide",
        teacher_at_releases=TEACHER_AT_RELEASES,
        teacher_at_student_releases=teacher_at_student_releases(),
        teacher_at_teacher_releases=release_groups["teacher"],
        teacher_at_primary_releases=release_groups["student_primary"],
        teacher_at_middle_releases=release_groups["student_middle"],
        teacher_at_features=TEACHER_AT_FEATURES,
        teacher_at_workflow=TEACHER_AT_WORKFLOW,
        teacher_at_pricing=TEACHER_AT_PRICING,
        teacher_at_student_grade_code=student_grade_code,
        teacher_at_student_release=student_release,
        teacher_at_whatsapp_url=teacher_at_whatsapp_url,
    )


@app.route("/free-lessons")
def free_lessons():
    # Backward-compatible URL: trials are Tools/Games, never Lesson Content.
    return redirect(url_for("home", _anchor="free-trials"), code=302)


@app.route("/tool")
def tool():
    return render_template("tool.html", tool_levels=tool_levels_for_view(), alpha_state="guide")


@app.route("/games")
def educational_games():
    student_game_grade = None
    if current_user.is_authenticated and current_user.role == "student" and current_user.student_profile:
        student_game_grade = normalize_student_grade(current_user.student_profile.grade)
    return render_template(
        "games/index.html",
        student_game_grade=student_game_grade,
        student_game_grade_code=teacher_at_grade_code(student_game_grade) if student_game_grade else None,
        alpha_state="quiz",
    )


@app.route("/games/peak-race/activate", methods=["GET", "POST"])
@login_required
def activate_peak_race_code():
    grade_choices = [
        {"code": code, "grade_id": normalize_student_grade(code)}
        for code in PEAK_RACE_GRADE_CODES
    ]
    selected_grade = ""
    error = None

    if current_user.role == "student":
        profile = current_user.student_profile
        selected_grade = normalize_student_grade(profile.grade) if profile else ""
        if selected_grade not in FREE_TRIAL_GRADES:
            return render_template(
                "404.html",
                message="لا يوجد مستوى دراسي مدعوم لهذا الحساب.",
                alpha_state="locked",
            ), 403
    elif current_user.role != "teacher":
        return render_template(
            "404.html",
            message="تفعيل أكواد الاشتراك متاح للتلاميذ والأساتذة فقط.",
            alpha_state="locked",
        ), 403

    if request.method == "POST":
        if current_user.role == "teacher":
            selected_grade = normalize_student_grade(request.form.get("grade_id"))
        if selected_grade not in FREE_TRIAL_GRADES:
            error = "اختر مستوى مدعومًا."
        else:
            access_request, error_code = redeem_peak_race_activation_code(
                current_user,
                selected_grade,
                request.form.get("code"),
            )
            if access_request:
                return render_template(
                    "games/peak_race_activate.html",
                    grade_choices=grade_choices,
                    selected_grade=selected_grade,
                    activated_access=access_request,
                    error=None,
                    grade_label=teacher_at_grade_code,
                    alpha_state="success",
                )
            error = (
                "لديك وصول نشط غير محدد الانتهاء لهذا المستوى؛ لم يُستهلك الرمز."
                if error_code == "already_active"
                else "رمز التفعيل غير صالح أو مستخدم أو لا يطابق المستوى."
            )

    return render_template(
        "games/peak_race_activate.html",
        grade_choices=grade_choices,
        selected_grade=selected_grade,
        activated_access=None,
        error=error,
        grade_label=teacher_at_grade_code,
        alpha_state="guide",
    )


@app.route(
    "/games/peak-race/<grade_id>/",
    defaults={"asset_path": "index.html"},
)
@app.route("/games/peak-race/<grade_id>/<path:asset_path>")
def peak_race_web_asset(grade_id, asset_path):
    grade_id = normalize_student_grade(grade_id)
    if grade_id not in FREE_TRIAL_GRADES:
        return render_template(
            "404.html",
            message="هذا المستوى غير متاح في Peak Race.",
            alpha_state="try_again",
        ), 404

    allowed, reason = resource_access("game", f"peak_race:{grade_id}", grade_id)
    if not allowed:
        return render_template(
            "games/peak_race_locked.html",
            grade_id=grade_id,
            reason=reason,
            grade_label=teacher_at_grade_code,
            alpha_state="locked",
        ), 403

    web_root = (DATA_DIR / "peak_race_web").resolve()
    asset_path_on_disk = (web_root / asset_path).resolve()
    if asset_path_on_disk != web_root and web_root not in asset_path_on_disk.parents:
        abort(404)
    if not asset_path_on_disk.is_file():
        if asset_path == "index.html":
            return render_template(
                "games/peak_race_unavailable.html",
                grade_id=grade_id,
                alpha_state="guide",
            ), 503
        abort(404)

    response = send_file(asset_path_on_disk, max_age=0)
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self' data: blob:; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
        "connect-src 'self' data: blob:; "
        "worker-src 'self' blob:; "
        "font-src 'self' data:; "
        "media-src 'self' data: blob:; "
        "object-src 'none'; base-uri 'self';"
    )
    return response


@app.route("/games/english/<grade_id>")
def english_games(grade_id):
    grade_id = normalize_student_grade(grade_id)
    if grade_id not in FREE_TRIAL_GRADES:
        return render_template("404.html", message="هذا المستوى غير متاح في ألعاب الإنجليزية حالياً.", alpha_state="try_again"), 404

    requested_lesson_id = str(request.args.get("lesson_id", "") or "").strip()
    full_access = bool(
        current_user.is_authenticated
        and (current_user.role == "admin" or active_educational_access(current_user, grade_id))
    )
    if requested_lesson_id:
        allowed, reason = resource_access("game", f"english:{grade_id}", grade_id, lesson_id=requested_lesson_id)
        if not allowed:
            return resource_locked_page(reason, grade_id)
    catalog = build_english_game_catalog(grade_id)
    if not full_access:
        free_ids = set(free_trial_lesson_ids(grade_id, "game"))
        catalog = dict(catalog)
        catalog["lessons"] = [row for row in (catalog.get("lessons") or []) if str(row.get("lesson_id")) in free_ids]
    requested_lesson_available = bool(
        requested_lesson_id
        and any(str(row.get("lesson_id") or "") == requested_lesson_id for row in (catalog.get("lessons") or []))
    )
    return render_template(
        "games/english.html", grade_id=grade_id, access_reason="subscription" if full_access else "free_trial",
        game_catalog=catalog, requested_lesson_id=(requested_lesson_id if requested_lesson_available else ""),
        requested_lesson_missing=bool(requested_lesson_id and not requested_lesson_available), alpha_state="quiz"
    )


def _generated_english_lesson_rows_for_grade(grade_id: str) -> List[Dict[str, Any]]:
    """Include builder-generated lesson JSON in the live English games catalog."""
    normalized = normalize_student_grade(grade_id)
    rows: List[Dict[str, Any]] = []
    index = load_lesson_content_index(normalized) or {}
    for term in index.get("terms") or []:
        term_id = str(term.get("term_id") or "")
        for unit in term.get("units") or []:
            unit_id = str(unit.get("unit_id") or "")
            for row in unit.get("lessons") or []:
                lesson_id = str(row.get("lesson_id") or "").strip()
                if not lesson_id:
                    continue
                payload = load_lesson_content(normalized, lesson_id)
                if not payload or payload.get("resource_type") != "lesson_content":
                    continue
                vocab: List[Dict[str, str]] = []
                listening: List[str] = []
                for block in payload.get("content_blocks") or []:
                    if block.get("type") == "vocabulary":
                        for item in block.get("items") or []:
                            word = str(item.get("word") or item.get("text_en") or item.get("en") or "").strip()
                            meaning = str(item.get("meaning_ar") or item.get("meaning") or item.get("ar") or "").strip()
                            if word:
                                vocab.append({"en": word, "ar": meaning})
                    if block.get("type") in {"listening", "reading"}:
                        text = str(block.get("text_en") or "").strip()
                        if text:
                            listening.append(text)
                        for item in block.get("items") or []:
                            text = str(item.get("text_en") or "").strip()
                            if text:
                                listening.append(text)
                rows.append({
                    "term_id": term_id,
                    "unit_id": unit_id,
                    "unit_title_ar": unit.get("title_ar") or "",
                    "unit_title_en": unit.get("title_en") or "",
                    "lesson_id": lesson_id,
                    "lesson_order": int(row.get("lesson_number") or 999),
                    "title_ar": row.get("title_ar") or payload.get("curriculum", {}).get("lesson", {}).get("title_ar") or "",
                    "title_en": row.get("title") or payload.get("curriculum", {}).get("lesson", {}).get("title") or "",
                    "vocabulary": vocab,
                    "matching": [],
                    "multiple_choice": [],
                    "listening": listening,
                })
    rows.sort(key=lambda r: (str(r.get("term_id") or ""), int(r.get("lesson_order") or 999), str(r.get("lesson_id") or "")))
    return rows


def build_english_game_catalog(game_grade_id: str) -> Dict[str, Any]:
    """Build reusable English games directly from lesson JSON.

    Adding or replacing lesson JSON automatically feeds the same game engines;
    no per-lesson game code is required.
    """
    grade_map = {"3AP": "grade3", "4AP": "grade4", "5AP": "grade5", "1MS": "middle1", "2MS": "middle2", "3MS": "middle3", "4MS": "middle4"}
    catalog_grade_id = grade_map.get(normalize_student_grade(game_grade_id), game_grade_id)

    generated_rows = _generated_english_lesson_rows_for_grade(game_grade_id)

    # Final TeacherAT game content is stored separately from the educational-tool lessons.
    # Prefer the finalized per-grade game catalog when present; keep the legacy
    # lesson-derived builder below as a compatibility fallback for other grades.
    final_game_catalog = DATA_DIR / "games" / "english" / catalog_grade_id / "catalog.json"
    if final_game_catalog.exists():
        try:
            payload = read_json(final_game_catalog)
            if isinstance(payload, dict) and isinstance(payload.get("lessons"), list):
                payload["grade_id"] = game_grade_id
                merged = list(payload.get("lessons") or [])
                seen = {(str(item.get("lesson_id") or ""), str(item.get("term_id") or ""), str(item.get("unit_id") or "")) for item in merged}
                for row in generated_rows:
                    key = (str(row.get("lesson_id") or ""), str(row.get("term_id") or ""), str(row.get("unit_id") or ""))
                    if key not in seen:
                        merged.append(row)
                        seen.add(key)
                payload["lessons"] = merged
                return payload
        except (json.JSONDecodeError, OSError):
            pass

    if generated_rows:
        return {"grade_id": game_grade_id, "lessons": generated_rows}

    grade = get_grade(catalog_grade_id)
    if not grade:
        return {"grade_id": game_grade_id, "lessons": []}

    subject = get_subject(catalog_grade_id, "english")
    if not subject:
        return {"grade_id": game_grade_id, "lessons": []}

    lesson_rows = []
    for term in get_terms(catalog_grade_id, "english"):
        term_id = term.get("term_id")
        for unit in load_units_from_term(catalog_grade_id, "english", term_id):
            for lesson in unit.get("lessons", []):
                vocab = [
                    {"en": item.get("word_en", item.get("en", "")), "ar": item.get("meaning_ar", item.get("ar", ""))}
                    for item in lesson.get("vocabulary", [])
                    if item.get("word_en", item.get("en")) and item.get("meaning_ar", item.get("ar"))
                ]
                exercises = lesson.get("exercises", {})
                mcq = []
                for q in exercises.get("multiple_choice", []):
                    if q.get("options") and q.get("answer"):
                        mcq.append({
                            "question": q.get("question_ar") or q.get("sentence_en") or q.get("instruction_ar") or "اختر الإجابة الصحيحة.",
                            "options": q.get("options", []),
                            "answer": q.get("answer"),
                        })
                matching = [
                    {"en": q.get("left_en"), "ar": q.get("right_ar")}
                    for q in exercises.get("matching", [])
                    if q.get("left_en") and q.get("right_ar")
                ]
                listening = [
                    item.get("text_en") for item in lesson.get("listening_prompts", []) if item.get("text_en")
                ]
                lesson_rows.append({
                    "term_id": term_id,
                    "unit_id": unit.get("unit_id"),
                    "unit_title_ar": unit.get("unit_title_ar", ""),
                    "unit_title_en": unit.get("unit_title_en", ""),
                    "lesson_id": lesson.get("lesson_id"),
                    "lesson_order": lesson.get("lesson_order", 999),
                    "title_ar": lesson.get("lesson_title_ar", ""),
                    "title_en": lesson.get("lesson_title_en", ""),
                    "vocabulary": vocab,
                    "matching": matching,
                    "multiple_choice": mcq,
                    "listening": listening,
                })
    return {"grade_id": game_grade_id, "lessons": lesson_rows}


def board_items_for_current_viewer():
    now = datetime.utcnow()
    query = BoardItem.query.filter(
        BoardItem.is_active.is_(True),
        (BoardItem.expires_at == None) | (BoardItem.expires_at >= now),
    )
    if current_user.is_authenticated and current_user.role == "student" and current_user.student_profile:
        grade = normalize_student_grade(current_user.student_profile.grade)
        query = query.filter((BoardItem.grade_id == None) | (BoardItem.grade_id == grade))
    return query.order_by(BoardItem.created_at.desc()).all()


SCHEDULE_PARTICIPANT_SPLIT_RE = re.compile(r"[,،;؛/+]|\s+and\s+", re.IGNORECASE)


def schedule_participant_names(slot):
    raw = slot.student_names or ""
    names = (normalize_text(part) for part in SCHEDULE_PARTICIPANT_SPLIT_RE.split(raw))
    return [name for name in names if name]


def schedule_name_tokens(name):
    """Name words, plus the word behind an attached Arabic conjunction.

    "هبة وماريا" keeps "وماريا" as one word, so "ماريا" is added as an alias.
    Words shorter than four characters are left untouched to keep names such as
    "وليد" intact.
    """
    tokens = set(name.split())
    for token in list(tokens):
        if len(token) >= 4 and token.startswith("و"):
            tokens.add(token[1:])
    return tokens


def student_matches_schedule_slot(student, slot):
    """Bind an individual slot to the registered student by name.

    The timetable lists participants by name, so the comparison uses the
    normalized name: a full-name match, or a shared name word ("زكريا" matches
    "زكريا محمد" and "هبة وماريا").
    """
    full_name = normalize_text(getattr(student, "full_name", "") or "")
    if not full_name:
        return False
    name_tokens = schedule_name_tokens(full_name)
    for participant in schedule_participant_names(slot):
        if participant == full_name:
            return True
        if schedule_name_tokens(participant) & name_tokens:
            return True
    return False


def schedule_slots_for_student(student):
    if not student:
        return []

    track = getattr(student, "enrollment_track", "school_year")
    school_year = getattr(student, "school_year", None)
    if track == "school_year" and school_year:
        return (
            ScheduleSlot.query
            .filter_by(
                is_active=True,
                lesson_type="group",
                school_year=normalize_student_grade(school_year),
            )
            .order_by(ScheduleSlot.day_of_week, ScheduleSlot.start_time)
            .all()
        )

    individual_slots = (
        ScheduleSlot.query
        .filter_by(is_active=True, lesson_type="individual")
        .order_by(ScheduleSlot.day_of_week, ScheduleSlot.start_time)
        .all()
    )

    student_id = getattr(student, "id", None)
    visible_slots = []
    for slot in individual_slots:
        if slot.student_profile_id is not None:
            # An explicit binding always wins over name matching.
            if slot.student_profile_id == student_id:
                visible_slots.append(slot)
        elif student_matches_schedule_slot(student, slot):
            visible_slots.append(slot)
    return visible_slots


_SCHEDULE_SLOT_LINKS_READY = False


def matching_students_for_slot(slot, students=None):
    """Registered students whose names match the participants of an individual slot."""
    pool = students if students is not None else StudentProfile.query.all()
    return [student for student in pool if student_matches_schedule_slot(student, slot)]


def unlinked_individual_slots():
    return (
        ScheduleSlot.query
        .filter(
            ScheduleSlot.lesson_type == "individual",
            ScheduleSlot.is_active.is_(True),
            ScheduleSlot.student_profile_id.is_(None),
        )
        .order_by(ScheduleSlot.day_of_week, ScheduleSlot.start_time)
        .all()
    )


def link_individual_slots_to_students():
    """Bind unlinked individual slots to a student record once, when unambiguous.

    A slot is linked only when exactly one registered student matches the
    participant names. Ambiguous or unmatched rows stay unlinked and keep being
    resolved by name at read time.
    """
    students = [
        student for student in StudentProfile.query.all()
        if student_uses_individual_schedule(student)
    ]
    if not students:
        return 0

    linked = 0
    for slot in unlinked_individual_slots():
        candidates = matching_students_for_slot(slot, students)
        if len(candidates) == 1:
            slot.student_profile_id = candidates[0].id
            linked += 1
    if linked:
        db.session.commit()
    return linked


def student_uses_individual_schedule(student):
    """True when the individual lessons are part of this learner's timetable."""
    if not student:
        return False
    return not (
        getattr(student, "enrollment_track", "school_year") == "school_year"
        and getattr(student, "school_year", None)
    )


def link_student_to_individual_slots(student, commit=True):
    """Attach a freshly registered student to the lessons listed under their name.

    Called right after the account is stored, so a new learner sees their
    individual lessons on the first dashboard visit instead of waiting for the
    next restart. A slot is linked only when this student is its single name
    match, so two learners sharing a first name never take each other's lesson.
    """
    if student is None or getattr(student, "id", None) is None:
        return 0

    if not student_uses_individual_schedule(student):
        # Learners on the school-year track only see the timetable of their year.
        return 0

    students = StudentProfile.query.all()
    linked = 0
    for slot in unlinked_individual_slots():
        candidates = matching_students_for_slot(slot, students)
        if len(candidates) == 1 and candidates[0].id == student.id:
            slot.student_profile_id = student.id
            linked += 1
    if linked and commit:
        db.session.commit()
    return linked


def ensure_schedule_slot_links():
    """Run the backfill once, on the first request of the process."""
    global _SCHEDULE_SLOT_LINKS_READY
    if _SCHEDULE_SLOT_LINKS_READY:
        return
    _SCHEDULE_SLOT_LINKS_READY = True
    try:
        link_individual_slots_to_students()
    except Exception:
        db.session.rollback()


@app.before_request
def _backfill_schedule_slot_links():
    if request.endpoint == "static":
        return
    ensure_schedule_slot_links()


def can_manage_schedules():
    if not current_user.is_authenticated:
        return False
    return current_user.role == "admin" or bool(
        current_user.role == "teacher" and teacher_required()
    )


def schedule_slots_for_current_viewer():
    if not current_user.is_authenticated:
        return []
    if current_user.role == "student":
        return schedule_slots_for_student(current_user.student_profile)
    if can_manage_schedules():
        return (
            ScheduleSlot.query
            .filter_by(is_active=True)
            .order_by(ScheduleSlot.day_of_week, ScheduleSlot.start_time)
            .all()
        )
    return []


@app.route("/interactive-board")
def interactive_board():
    items = board_items_for_current_viewer()
    grouped = {
        "announcement": [i for i in items if i.item_type == "announcement"],
        "teacher_note": [i for i in items if i.item_type == "teacher_note"],
        "schedule": [i for i in items if i.item_type == "schedule"],
        "highlight": [i for i in items if i.item_type == "highlight"],
        "challenge": [i for i in items if i.item_type == "challenge"],
    }
    return render_template(
        "interactive_board.html",
        grouped=grouped,
        schedule_slots=schedule_slots_for_current_viewer(),
        schedule_day_labels=SCHEDULE_DAY_LABELS,
        grade_display_name=grade_display_name,
        can_manage_schedules=can_manage_schedules(),
        alpha_state="guide",
    )


@app.route("/admin/access-offers", methods=["GET", "POST"])
@login_required
def admin_access_offers():
    if not current_user_is_primary_admin():
        return render_template("404.html", message="إدارة الوصول والعروض متاحة للمدير الرئيسي فقط.", alpha_state="try_again"), 403
    resources = [
        ("game", "english:3AP", "3AP", "ألعاب الإنجليزية — السنة الثالثة ابتدائي"),
        ("game", "english:4AP", "4AP", "ألعاب الإنجليزية — السنة الرابعة ابتدائي"),
        ("game", "english:5AP", "5AP", "ألعاب الإنجليزية — السنة الخامسة ابتدائي"),
        ("game", "english:1MS", "1MS", "ألعاب الإنجليزية — السنة الأولى متوسط"),
        ("game", "english:2MS", "2MS", "ألعاب الإنجليزية — السنة الثانية متوسط"),
        ("game", "english:3MS", "3MS", "ألعاب الإنجليزية — السنة الثالثة متوسط"),
        ("game", "english:4MS", "4MS", "ألعاب الإنجليزية — السنة الرابعة متوسط"),
        ("tool", "3AP", "3AP", "الأداة التعليمية — السنة الثالثة ابتدائي"),
        ("tool", "4AP", "4AP", "الأداة التعليمية — السنة الرابعة ابتدائي"),
        ("tool", "5AP", "5AP", "الأداة التعليمية — السنة الخامسة ابتدائي"),
        ("tool", "1MS", "1MS", "الأداة التعليمية — السنة الأولى متوسط"),
        ("tool", "2MS", "2MS", "الأداة التعليمية — السنة الثانية متوسط"),
        ("tool", "3MS", "3MS", "الأداة التعليمية — السنة الثالثة متوسط"),
        ("tool", "4MS", "4MS", "الأداة التعليمية — السنة الرابعة متوسط"),
    ]
    if request.method == "POST":
        resource_type = request.form.get("resource_type", "").strip()
        resource_key = request.form.get("resource_key", "").strip()
        selected = next((r for r in resources if r[0] == resource_type and r[1] == resource_key), None)
        if not selected:
            return render_template("404.html", message="المورد المحدد غير معروف.", alpha_state="try_again"), 400
        rule = AccessRule.query.filter_by(resource_type=resource_type, resource_key=resource_key).first()
        if not rule:
            rule = AccessRule(resource_type=resource_type, resource_key=resource_key, grade_id=selected[2])
            db.session.add(rule)
        rule.access_mode = request.form.get("access_mode", "subscription") if request.form.get("access_mode") in {"subscription", "free"} else "subscription"
        rule.guest_plays = max(0, int(request.form.get("guest_plays", 0) or 0))
        rule.student_plays = max(0, int(request.form.get("student_plays", 0) or 0))
        rule.session_minutes = max(0, int(request.form.get("session_minutes", 0) or 0)) or None
        rule.is_active = True
        for field, attr in [("starts_at", "starts_at"), ("ends_at", "ends_at")]:
            raw = request.form.get(field, "").strip()
            value = None
            if raw:
                try:
                    value = datetime.strptime(raw, "%Y-%m-%dT%H:%M")
                except ValueError:
                    pass
            setattr(rule, attr, value)
        db.session.commit()
        return redirect(url_for("admin_access_offers"))
    rules = {(r.resource_type, r.resource_key): r for r in AccessRule.query.all()}
    return render_template("admin/access_offers.html", resources=resources, rules=rules, alpha_state="guide")


@app.route("/admin/peak-race-codes", methods=["GET", "POST"])
@login_required
def admin_peak_race_codes():
    if not current_user_is_primary_admin():
        return render_template(
            "404.html",
            message="إصدار أكواد Peak Race متاح للمدير الرئيسي فقط.",
            alpha_state="try_again",
        ), 403

    issued_code = session.pop("peak_race_issued_code", None)
    error = None
    if request.method == "POST":
        grade_id = normalize_student_grade(request.form.get("grade_id"))
        if grade_id not in FREE_TRIAL_GRADES:
            error = "اختر مستوى مدعومًا."
        else:
            _, issued_code = issue_peak_race_activation_code(
                grade_id,
                current_user.id,
            )
            session["peak_race_issued_code"] = issued_code
            return redirect(url_for("admin_peak_race_codes"))

    codes = (
        PeakRaceActivationCode.query
        .order_by(PeakRaceActivationCode.created_at.desc())
        .limit(100)
        .all()
    )
    return render_template(
        "admin/peak_race_codes.html",
        grade_choices=PEAK_RACE_GRADE_CODES,
        codes=codes,
        issued_code=issued_code,
        error=error,
        grade_label=teacher_at_grade_code,
        alpha_state="guide",
    )


@app.route("/admin/interactive-board", methods=["GET", "POST"])
@login_required
def admin_interactive_board():
    if not admin_required():
        return render_template("404.html", message="هذه الصفحة للمدير فقط.", alpha_state="try_again"), 403

    if request.method == "POST":
        item_type = request.form.get("item_type", "").strip()
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        grade_id = request.form.get("grade_id", "").strip() or None
        link_url = request.form.get("link_url", "").strip() or None
        expires_raw = request.form.get("expires_at", "").strip()
        expires_at = None
        if expires_raw:
            try:
                expires_at = datetime.strptime(expires_raw, "%Y-%m-%dT%H:%M")
            except ValueError:
                expires_at = None

        if item_type in {"announcement", "schedule", "highlight", "challenge"} and title:
            db.session.add(BoardItem(
                item_type=item_type,
                title=title,
                body=body,
                grade_id=grade_id,
                link_url=link_url,
                author_name="إدارة TeacherAT",
                is_active=True,
                expires_at=expires_at,
            ))
            db.session.commit()
        return redirect(url_for("admin_interactive_board"))

    items = BoardItem.query.order_by(BoardItem.created_at.desc()).all()
    return render_template("admin/interactive_board.html", items=items, alpha_state="guide")


@app.route("/admin/interactive-board/<int:item_id>/delete", methods=["POST"])
@login_required
def admin_delete_board_item(item_id):
    if not admin_required():
        return render_template("404.html", message="هذه العملية للمدير فقط.", alpha_state="try_again"), 403
    item = BoardItem.query.get_or_404(item_id)
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for("admin_interactive_board"))


def validated_schedule_slot_form():
    try:
        day_of_week = int(request.form.get("day_of_week", ""))
    except ValueError:
        return None, "اختر يوماً صالحاً."
    if not 0 <= day_of_week < len(SCHEDULE_DAY_LABELS):
        return None, "اليوم المحدد غير صالح."

    start_time = request.form.get("start_time", "").strip()
    try:
        datetime.strptime(start_time, "%H:%M")
    except ValueError:
        return None, "أدخل الوقت بصيغة ساعة:دقيقة."

    lesson_type = request.form.get("lesson_type", "").strip()
    if lesson_type == "group":
        school_year = normalize_student_grade(request.form.get("school_year", "").strip())
        if school_year not in SCHEDULE_GRADES:
            return None, "اختر سنة دراسية مدعومة للحصة الجماعية."
        student_names = None
        student_profile_id = None
    elif lesson_type == "individual":
        school_year = None
        student_names = request.form.get("student_names", "").strip()
        student_profile_id = None
        raw_student_id = request.form.get("student_profile_id", "").strip()
        if raw_student_id:
            try:
                linked_student = db.session.get(StudentProfile, int(raw_student_id))
            except (TypeError, ValueError):
                linked_student = None
            if not linked_student:
                return None, "التلميذ المحدد غير موجود."
            student_profile_id = linked_student.id
            if not student_names:
                student_names = linked_student.full_name
        if not student_names or len(student_names) > 300:
            return None, "أدخل اسم التلميذ أو التلاميذ للحصة الفردية (بحد أقصى 300 حرف)."
    else:
        return None, "نوع الحصة المحدد غير صالح."

    notes = request.form.get("notes", "").strip()
    if len(notes) > 1000:
        return None, "يجب ألا تتجاوز الملاحظات 1000 حرف."
    return {
        "day_of_week": day_of_week,
        "start_time": start_time,
        "lesson_type": lesson_type,
        "school_year": school_year,
        "student_names": student_names,
        "student_profile_id": student_profile_id,
        "notes": notes or None,
    }, None


@app.route("/admin/schedules", methods=["GET", "POST"])
@login_required
def admin_schedules():
    if not can_manage_schedules():
        return render_template(
            "404.html",
            message="إدارة المواعيد متاحة للإدارة والأساتذة فقط.",
            alpha_state="try_again",
        ), 403

    students = StudentProfile.query.order_by(StudentProfile.full_name.asc()).all()

    if request.method == "POST":
        action = request.form.get("action", "").strip()
        if action in {"create", "update"}:
            values, error = validated_schedule_slot_form()
            if error:
                slots = ScheduleSlot.query.order_by(
                    ScheduleSlot.day_of_week, ScheduleSlot.start_time
                ).all()
                return render_template(
                    "admin/schedules.html",
                    slots=slots,
                    students=students,
                    schedule_days=SCHEDULE_DAY_LABELS,
                    schedule_grades=SCHEDULE_GRADE_CHOICES,
                    error=error,
                    alpha_state="try_again",
                ), 400

            if action == "create":
                slot = ScheduleSlot(slot_key=f"admin-{secrets.token_hex(16)}")
                db.session.add(slot)
            else:
                try:
                    slot_id = int(request.form.get("slot_id", ""))
                except ValueError:
                    return render_template(
                        "404.html", message="معرّف الموعد غير صالح.", alpha_state="try_again"
                    ), 400
                slot = ScheduleSlot.query.get_or_404(slot_id)

            for field, value in values.items():
                setattr(slot, field, value)
            slot.is_active = request.form.get("is_active") == "on"
            db.session.commit()
        else:
            return render_template(
                "404.html", message="إجراء إدارة الموعد غير صالح.", alpha_state="try_again"
            ), 400
        return redirect(url_for("admin_schedules"))

    slots = ScheduleSlot.query.order_by(
        ScheduleSlot.day_of_week, ScheduleSlot.start_time
    ).all()
    return render_template(
        "admin/schedules.html",
        slots=slots,
        students=students,
        schedule_days=SCHEDULE_DAY_LABELS,
        schedule_grades=SCHEDULE_GRADE_CHOICES,
        alpha_state="guide",
    )


@app.route("/teacher/interactive-board/note", methods=["POST"])
@login_required
def teacher_board_note():
    teacher = teacher_required()
    if not teacher:
        return render_template("404.html", message="هذه العملية للأساتذة المقبولين فقط.", alpha_state="try_again"), 403
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    grade_id = request.form.get("grade_id", "").strip()
    allowed = set(teacher_grade_list(teacher))
    if not title or grade_id not in allowed:
        return redirect(url_for("teacher_dashboard"))
    db.session.add(BoardItem(
        item_type="teacher_note",
        title=title,
        body=body,
        grade_id=grade_id,
        author_name=teacher.full_name,
        is_active=True,
    ))
    db.session.commit()
    return redirect(url_for("teacher_dashboard"))


@app.route("/search")
def search():
    query = request.args.get("q", "")
    return render_template("search.html", query=query, results=smart_search(query), alpha_state="guide")


@app.route("/about")
def about():
    return render_template("about.html", alpha_state="welcome")


SCHOOL_STRUCTURE_FILE = BASE_DIR / "teacherat_algeria_school_structure.json"

# Marketing badges for public pages. Only grade 3AP-4MS English is complete.
LESSONS_READY_GRADE_IDS = SCHOOL_SUBSCRIPTION_SCOPES
LESSONS_SOON_LABEL = "قريبًا"
LESSONS_COMING_LABEL = "قريبًا"
LESSONS_COMPLETE_LABEL = "مكتمل"


def load_school_structure():
    if not SCHOOL_STRUCTURE_FILE.exists():
        return {}
    try:
        return read_json(SCHOOL_STRUCTURE_FILE) or {}
    except (json.JSONDecodeError, OSError):
        return {}


def _structure_grade_meta(structure):
    meta = {}
    for stage in (structure.get("stages") or []):
        for grade in (stage.get("grades") or []):
            meta.setdefault(str(grade.get("grade_id") or ""), grade)
    return meta


def _subject_names_from_grade(grade_data):
    """Collect subject names (Arabic) for one grade, including stream subjects."""
    names = []
    seen = set()
    sources = list(grade_data.get("terms") or [])
    for stream in (grade_data.get("streams") or []):
        sources.extend(stream.get("terms") or [])
    for term in sources:
        for subject in (term.get("subjects") or []):
            name = subject.get("name_ar") if isinstance(subject, dict) else None
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _stream_names_from_grade(grade_data):
    return [
        stream.get("name_ar") or stream.get("stream_id") or ""
        for stream in (grade_data.get("streams") or [])
    ]


def _term_names_from_grade(grade_data):
    terms = [term.get("name_ar") or term.get("term_id") for term in (grade_data.get("terms") or [])]
    if not terms:
        seen = set()
        for stream in (grade_data.get("streams") or []):
            for term in (stream.get("terms") or []):
                name = term.get("name_ar") or term.get("term_id")
                if name and name not in seen:
                    seen.add(name)
                    terms.append(name)
    return terms


def _is_english_subject(subject_name: str) -> bool:
    return "الإنجليزية" in str(subject_name or "")


def build_lessons_hub():
    """Build the public Lessons page data (grades 1AP -> BAC with subjects).

    Only English in 3AP-4MS carries the "مكتمل" badge. Everything else is a
    marketing status ("قريبًا") and never links to the ready English subscription.
    """
    structure = load_school_structure()
    structure_meta = _structure_grade_meta(structure)
    student_grade = None
    if getattr(current_user, "is_authenticated", False) and getattr(current_user, "role", None) == "student" and getattr(current_user, "student_profile", None):
        student_grade = normalize_student_grade(current_user.student_profile.grade)

    def grade_row(grade_id, extra=None):
        grade_data = structure_meta.get(grade_id) or {}
        subjects = []
        for name in _subject_names_from_grade(grade_data):
            is_english = _is_english_subject(name)
            ready = is_english and grade_id in LESSONS_READY_GRADE_IDS
            subjects.append({
                "name": name,
                "is_english": is_english,
                "ready": ready,
                "status_label": LESSONS_COMPLETE_LABEL if ready else LESSONS_SOON_LABEL,
            })
        # Grade-level subjects are always shown; any grade can be opened
        # regardless of whether its content is complete or announced as "قريبًا".
        row = {
            "grade_id": grade_id,
            "name_ar": grade_data.get("name_ar") or grade_id,
            "name_en": grade_data.get("name_en") or "",
            "terms": _term_names_from_grade(grade_data),
            "streams": _stream_names_from_grade(grade_data),
            "subjects": subjects,
            "english_ready": grade_id in LESSONS_READY_GRADE_IDS,
            "has_english": any(item["is_english"] for item in subjects),
            "status_label": LESSONS_COMPLETE_LABEL if grade_id in LESSONS_READY_GRADE_IDS else LESSONS_SOON_LABEL,
            "is_student_grade": grade_id == student_grade,
        }
        if extra:
            row.update(extra)
        return row

    stage_defs = [
        ("primary", "الابتدائي", "من السنة الأولى إلى السنة الخامسة ابتدائي", ["1AP", "2AP", "3AP", "4AP", "5AP"]),
        ("middle", "المتوسط", "من السنة الأولى إلى السنة الرابعة متوسط", ["1MS", "2MS", "3MS", "4MS"]),
        ("secondary", "الثانوي والبكالوريا", "من السنة الأولى ثانوي إلى البكالوريا", ["1AS", "2AS", "3AS"]),
    ]
    stages = []
    for stage_id, title, description, grade_ids in stage_defs:
        rows = [grade_row(grade_id) for grade_id in grade_ids]
        stages.append({
            "stage_id": stage_id,
            "title": title,
            "description": description,
            "grades": rows,
        })

    return {
        "stages": stages,
        "ready_grade_ids": list(LESSONS_READY_GRADE_IDS),
        "complete_label": LESSONS_COMPLETE_LABEL,
        "soon_label": LESSONS_SOON_LABEL,
        "coming_label": LESSONS_COMING_LABEL,
        "student_grade": student_grade,
    }


def build_courses_page():
    """Build the independent Courses page data (English CEFR A0-C2)."""
    active_scopes = active_educational_accesses(current_user) if getattr(current_user, "is_authenticated", False) else {}
    is_admin = bool(getattr(current_user, "is_authenticated", False) and current_user.role == "admin")
    state = {"active": False, "pending": False, "label": "ابدأ الآن"}
    if is_admin:
        state = {"active": True, "pending": False, "label": "مفتوح لك"}
    elif FOUNDATION_COURSE_ACCESS_ID in active_scopes:
        state = {"active": True, "pending": False, "label": "مفعّل في حسابك"}
    elif current_user.is_authenticated and pending_educational_access(current_user, FOUNDATION_COURSE_ACCESS_ID):
        state = {"active": False, "pending": True, "label": "طلبك قيد المراجعة"}
    can_open = bool(is_admin or state["active"])
    cefr_levels = []
    level_meta = {
        "A0": ("التمهيدي", "الحروف والتحيات والأرقام والتعريف بالنفس"),
        "A1": ("المبتدئ", "المواقف اليومية والأسرة والوقت والتسوق"),
        "A2": ("ما قبل المتوسط", "الماضي والخطط والسفر والصحة والمقارنات"),
        "B1": ("المتوسط", "الآراء وسرد القصص والعمل والدراسة"),
        "B2": ("فوق المتوسط", "النقاش والحجج والتكنولوجيا والشرط المتقدم"),
        "C1": ("المتقدم", "الطلاقة الأكاديمية والتعابير الدقيقة وتحليل النصوص"),
        "C2": ("الإتقان", "الفروق الدلالية والخطابة والنقد الأدبي"),
    }
    total_lessons = 0
    for index, level_code in enumerate(["A0", "A1", "A2", "B1", "B2", "C1", "C2"], start=1):
        name_ar, goal_ar = level_meta[level_code]
        cefr_levels.append({"code": level_code, "name_ar": name_ar, "goal_ar": goal_ar, "order": index})
        total_lessons += 15
    return {
        "scope": FOUNDATION_COURSE_ACCESS_ID,
        "state": state,
        "can_open": can_open,
        "levels": cefr_levels,
        "lesson_count": total_lessons,
        "curriculum_url": url_for("english_foundation_curriculum") if can_open else None,
        "placement_url": url_for("english_placement_test"),
        "subscribe_url": url_for("educational_access_payment", grade_id=FOUNDATION_COURSE_ACCESS_ID),
        "price_dzd": CONTENT_SUBSCRIPTION_PRICE_DZD,
    }


@app.route("/courses")
def courses():
    # Independent Courses page: the English CEFR A0-C2 course only.
    return render_template("courses.html", courses_page=build_courses_page(), alpha_state="guide")


@app.route("/lessons")
def lessons_hub():
    # Independent Lessons page: all levels 1AP -> BAC with their subjects.
    return render_template("lessons.html", lessons_hub=build_lessons_hub(), alpha_state="guide")


@app.route("/contact")
def contact():
    return render_template("contact.html", alpha_state="welcome")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        if session_rate_limited("login_failed", 5, 15 * 60):
            return render_template(
                "auth/login.html",
                error="تم تسجيل عدة محاولات غير ناجحة. انتظر 15 دقيقة ثم حاول مرة أخرى.",
                alpha_state="try_again",
            ), 429

        email_or_phone = request.form.get("email_or_phone", "").strip()
        password = request.form.get("password", "")
        lookup_email = normalize_email(email_or_phone)

        if "@" in email_or_phone:
            user = User.query.filter(db.func.lower(User.email) == lookup_email).first()
        else:
            phone_values = phone_lookup_values(email_or_phone)
            user = User.query.filter(User.phone.in_(phone_values)).first() if phone_values else None

        if not user or not user.check_password(password):
            record_rate_event("login_failed", 15 * 60)
            return render_template("auth/login.html", error="بيانات الدخول غير صحيحة.", alpha_state="try_again")

        if not user.is_active_account:
            record_rate_event("login_failed", 15 * 60)
            return render_template("auth/login.html", error="تعذر تسجيل الدخول إلى هذا الحساب.", alpha_state="try_again")

        clear_rate_events("login_failed")
        login_user(user)
        return redirect(url_for("home"))

    return render_template("auth/login.html", alpha_state="welcome")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))


@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    message = None
    message_type = "guide"
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not current_user.check_password(current_password):
            message = "كلمة المرور الحالية غير صحيحة."
            message_type = "try_again"
        elif len(new_password) < 8:
            message = "كلمة المرور الجديدة يجب أن تكون 8 أحرف على الأقل."
            message_type = "try_again"
        elif new_password != confirm_password:
            message = "تأكيد كلمة المرور لا يطابق كلمة المرور الجديدة."
            message_type = "try_again"
        else:
            current_user.set_password(new_password)
            db.session.commit()
            message = "تم تغيير كلمة المرور بنجاح."
            message_type = "success"

    return render_template("auth/change_password.html", message=message, alpha_state=message_type)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    message = None
    message_type = "guide"
    if request.method == "POST":
        generic_message = "إذا كانت البيانات مرتبطة بحساب قابل للاسترجاع، فستصلك تعليمات إعادة تعيين كلمة المرور عبر البريد الإلكتروني."
        if session_rate_limited("forgot_password", 5, 15 * 60):
            logger.info("Password reset blocked: session rate limited")
            return render_template("auth/forgot_password.html", message=generic_message, alpha_state="guide"), 429
        record_rate_event("forgot_password", 15 * 60)

        identifier = request.form.get("identifier", "").strip()
        user = None
        if identifier:
            if "@" in identifier:
                lookup_email = normalize_email(identifier)
                if valid_email(lookup_email):
                    user = User.query.filter(db.func.lower(User.email) == lookup_email).first()
            else:
                # Legacy/manual fallback only. The public form asks for email, but
                # old accounts may still be discoverable internally by their phone.
                values = phone_lookup_values(identifier)
                if values:
                    user = User.query.filter(User.phone.in_(values)).first()

        # Always keep the public response generic to prevent account enumeration.
        if not user:
            logger.info("Password reset lookup: account not found")
        elif not user.is_active_account:
            logger.info("Password reset lookup: inactive account user_id=%s", user.id)
        elif not user.email:
            logger.info("Password reset lookup: account has no email user_id=%s", user.id)
        else:
            cutoff = datetime.utcnow() - timedelta(minutes=15)
            recent_count = PasswordResetRequest.query.filter(
                PasswordResetRequest.user_id == user.id,
                PasswordResetRequest.created_at >= cutoff,
            ).count()
            if recent_count >= 3:
                logger.info("Password reset blocked: account rate limited user_id=%s", user.id)
            else:
                reset_request = PasswordResetRequest(
                    user_id=user.id,
                    identifier=normalize_email(user.email),
                    status="email_pending",
                )
                db.session.add(reset_request)
                db.session.commit()
                try:
                    if _send_password_reset_email(user, reset_request):
                        reset_request.status = "email_sent"
                        db.session.commit()
                        logger.info("Password reset email sent user_id=%s", user.id)
                    else:
                        db.session.delete(reset_request)
                        db.session.commit()
                        logger.warning("Password reset email not sent user_id=%s", user.id)
                except Exception:
                    logger.exception("Password reset SMTP failure user_id=%s", user.id)
                    try:
                        db.session.delete(reset_request)
                        db.session.commit()
                    except Exception:
                        db.session.rollback()

        message = generic_message
        message_type = "success"

    return render_template("auth/forgot_password.html", message=message, alpha_state=message_type)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password_token(token):
    try:
        payload = _password_reset_serializer().loads(token, max_age=PASSWORD_RESET_TOKEN_MAX_AGE)
    except SignatureExpired:
        return render_template(
            "auth/reset_password.html",
            invalid=True,
            message="انتهت صلاحية رابط إعادة تعيين كلمة المرور. اطلب رابطًا جديدًا.",
            alpha_state="try_again",
        ), 400
    except BadSignature:
        return render_template(
            "auth/reset_password.html",
            invalid=True,
            message="رابط إعادة تعيين كلمة المرور غير صالح.",
            alpha_state="try_again",
        ), 400

    try:
        request_id = int(payload.get("request_id"))
        user_id = int(payload.get("user_id"))
    except (TypeError, ValueError):
        abort(400)

    reset_request = db.session.get(PasswordResetRequest, request_id)
    user = db.session.get(User, user_id)
    token_email = (payload.get("email") or "").strip().lower()
    valid = bool(
        reset_request
        and user
        and reset_request.user_id == user.id
        and reset_request.status == "email_sent"
        and user.email
        and user.email.strip().lower() == token_email
    )
    if not valid:
        return render_template(
            "auth/reset_password.html",
            invalid=True,
            message="هذا الرابط غير صالح أو تم استخدامه من قبل. اطلب رابطًا جديدًا.",
            alpha_state="try_again",
        ), 400

    message = None
    if request.method == "POST":
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        if len(new_password) < 8:
            message = "كلمة المرور الجديدة يجب أن تكون 8 أحرف على الأقل."
        elif new_password != confirm_password:
            message = "تأكيد كلمة المرور لا يطابق كلمة المرور الجديدة."
        else:
            user.set_password(new_password)
            now = datetime.utcnow()
            PasswordResetRequest.query.filter(
                PasswordResetRequest.user_id == user.id,
                PasswordResetRequest.status.in_(["email_pending", "email_sent", "pending"]),
            ).update({"status": "resolved", "resolved_at": now}, synchronize_session=False)
            db.session.commit()
            return render_template(
                "auth/reset_password.html",
                success=True,
                message="تم تعيين كلمة المرور الجديدة بنجاح. يمكنك الآن تسجيل الدخول.",
                alpha_state="success",
            )

    return render_template("auth/reset_password.html", message=message, alpha_state="guide")


@app.route("/admin")
@app.route("/admin/dashboard")
@login_required
def admin_dashboard():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    stats = {
        "students": StudentProfile.query.count(),
        "teachers": TeacherProfile.query.count(),
        "pending_teachers": TeacherProfile.query.filter_by(approval_status="pending").count(),
        "lessons": ContentLesson.query.count(),
        "pending_subscriptions": SubscriptionRequest.query.filter_by(status="pending").count() + EducationalAccessRequest.query.filter_by(status="pending").count(),
        "active_subscriptions": SubscriptionRequest.query.filter_by(status="active").count() + EducationalAccessRequest.query.filter_by(status="active").count(),
        "pending_password_resets": PasswordResetRequest.query.filter_by(status="pending").count(),
        "pending_deletion_requests": ContentDeletionRequest.query.filter_by(status="pending").count(),
    }
    return render_template("admin/dashboard.html", stats=stats, alpha_state="guide")


@app.route("/admin/lesson-builder")
@login_required
def admin_lesson_builder():
    if not admin_required():
        return render_template("404.html", message="هذه الصفحة خاصة بالمدير فقط.", alpha_state="try_again"), 403

    return render_template("admin/lesson_builder.html", alpha_state="guide")


@app.route("/admin/lesson-builder/save", methods=["POST"])
@login_required
def admin_lesson_builder_save():
    if not admin_required():
        return jsonify({"ok": False, "error": "هذه الصفحة خاصة بالمدير فقط."}), 403

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "بيانات الدرس غير صالحة."}), 400

    try:
        print("[LessonBuilder] Incoming payload keys:", sorted(payload.keys()))
        if isinstance(payload.get("lesson"), dict):
            print("[LessonBuilder] lesson keys:", sorted(payload["lesson"].keys()))
        payload = enhance_lesson_builder_with_gemini(payload)
        result = persist_lesson_builder_payload(payload)
        print("[LessonBuilder] Save result:", result)
        if result.get("status") == "error":
            print("[LessonBuilder] Save error payload:", repr(result))
            print(traceback.format_exc())
            return jsonify({"ok": False, "status": "error", "error": result.get("error", "فشل حفظ الدرس."), **result}), 500
        return jsonify({"ok": True, "status": "success", "message": "تم حفظ الدرس في السيرفر مباشرة وتحديثه في المنصة.", **result})
    except Exception as exc:  # pragma: no cover - safety fallback for runtime storage errors
        logger.exception("Lesson Builder server-side save failed")
        traceback.print_exc()
        print("[LessonBuilder] Exception details:", exc)
        return jsonify({"ok": False, "status": "error", "error": str(exc)}), 500


@app.route("/admin/lesson-builder/generate-ai", methods=["POST"])
@login_required
def admin_lesson_builder_generate_ai():
    if not admin_required():
        return jsonify({"ok": False, "error": "هذه الصفحة خاصة بالمدير فقط."}), 403

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "بيانات الدرس غير صالحة."}), 400

    try:
        ai_result = generate_lesson_with_gemini(payload)
        return jsonify({"ok": True, "status": "success", "data": ai_result})
    except Exception as exc:
        logger.exception("Gemini lesson generation failed")
        traceback.print_exc()
        return jsonify({"ok": False, "status": "error", "error": str(exc)}), 500


@app.route("/healthz")
def healthz():
    try:
        db.session.query(User.id).limit(1).all()
        database_ok = True
    except Exception:
        logger.exception("Database health check failed")
        database_ok = False
    return ({"ok": database_ok, "database": database_ok}, 200 if database_ok else 503)


@app.route("/admin/system-status")
@login_required
def admin_system_status():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    try:
        db.session.query(User.id).limit(1).all()
        database_ok = True
    except Exception:
        logger.exception("Database status check failed")
        database_ok = False
    database_kind = "PostgreSQL" if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql") else "SQLite (محلي فقط)"
    return render_template(
        "admin/system_status.html",
        database_ok=database_ok,
        database_kind=database_kind,
        storage=storage_status(),
        google_meet_configured=google_configured(),
        on_vercel=bool(os.getenv("VERCEL")),
        alpha_state="guide",
    )


@app.route("/admin/password-resets")
@login_required
def admin_password_resets():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    items = PasswordResetRequest.query.order_by(PasswordResetRequest.created_at.desc()).all()
    return render_template("admin/password_resets.html", items=items, alpha_state="guide")


@app.route("/admin/password-reset/<int:request_id>/resolve", methods=["POST"])
@login_required
def admin_resolve_password_reset(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    item = PasswordResetRequest.query.get_or_404(request_id)
    item.status = "resolved"
    item.resolved_at = datetime.utcnow()
    db.session.commit()
    return redirect(url_for("admin_password_resets"))


@app.route("/admin/users")
@login_required
def admin_users():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    users = User.query.order_by(User.created_at.desc()).all()

    # Suggest the individual lessons that still match a learner by name but are
    # not bound to any account yet, so the administrator can attach them in one
    # click instead of editing the timetable row by row.
    learnable_students = [
        user.student_profile
        for user in users
        if user.student_profile and student_uses_individual_schedule(user.student_profile)
    ]
    schedule_suggestions = {}
    slot_match_counts = {}
    if learnable_students:
        for slot in unlinked_individual_slots():
            matches = matching_students_for_slot(slot, learnable_students)
            if not matches:
                continue
            slot_match_counts[slot.id] = len(matches)
            for student_profile in matches:
                schedule_suggestions.setdefault(student_profile.user_id, []).append(slot)

    return render_template(
        "admin/users.html",
        users=users,
        schedule_suggestions=schedule_suggestions,
        slot_match_counts=slot_match_counts,
        schedule_day_labels=SCHEDULE_DAY_LABELS,
        primary_admin_id=primary_admin_user_id(),
        can_manage_admin_roles=current_user_is_primary_admin(),
        alpha_state="guide",
    )


@app.route("/admin/users/<int:user_id>/link-schedule/<int:slot_id>", methods=["POST"])
@login_required
def admin_link_schedule_slot(user_id, slot_id):
    if not admin_required():
        return render_template(
            "404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"
        ), 403

    user = db.session.get(User, user_id)
    student = user.student_profile if user else None
    if not student:
        return render_template(
            "404.html", message="هذا المستخدم ليس تلميذاً.", alpha_state="try_again"
        ), 404

    slot = db.session.get(ScheduleSlot, slot_id)
    if not slot or slot.lesson_type != "individual" or not slot.is_active:
        return render_template(
            "404.html", message="الموعد المحدد غير متاح للربط.", alpha_state="try_again"
        ), 404
    if slot.student_profile_id and slot.student_profile_id != student.id:
        return render_template(
            "404.html",
            message="الموعد مرتبط بتلميذ آخر. عدّل الربط من صفحة مواعيد الحصص.",
            alpha_state="try_again",
        ), 400
    if not student_matches_schedule_slot(student, slot):
        return render_template(
            "404.html",
            message="اسم التلميذ لا يطابق الأسماء المكتوبة في هذا الموعد.",
            alpha_state="try_again",
        ), 400

    slot.student_profile_id = student.id
    db.session.commit()
    return redirect(url_for("admin_users"))


@app.route("/admin/user/<int:user_id>/toggle", methods=["POST"])
@login_required
def admin_toggle_user(user_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    user = User.query.get_or_404(user_id)
    if user.role == "admin":
        return redirect(url_for("admin_users"))
    user.is_active_account = not user.is_active_account
    db.session.commit()
    return redirect(url_for("admin_users"))


def primary_admin_user_id():
    row = User.query.filter_by(role="admin").order_by(User.id.asc()).first()
    return row.id if row else None


def primary_admin_teacher_profile():
    """Return a TeacherProfile owned by the primary admin.

    It is created lazily so preserved teacher lessons can always be reassigned
    to the platform owner before an instructor account is deleted.
    """
    admin_id = primary_admin_user_id()
    if not admin_id:
        return None
    admin_user = db.session.get(User, admin_id)
    if not admin_user:
        return None
    if admin_user.teacher_profile:
        return admin_user.teacher_profile

    profile = TeacherProfile(
        user=admin_user,
        full_name="TeacherAT",
        phone=admin_user.phone or "TeacherAT",
        bio="المحتوى المحفوظ والتابع لإدارة TeacherAT.",
        teaching_stage="primary",
        teaching_subjects="english",
        teaching_grades="primary_3,primary_4,primary_5",
        specialization="TeacherAT Administration",
        approval_status="active",
        is_approved=True,
    )
    db.session.add(profile)
    db.session.flush()
    return profile


def safe_delete_storage_reference(reference):
    if not reference:
        return
    try:
        delete_private_reference(reference)
    except StorageError:
        logger.exception("Storage cleanup failed for %s", reference)
        raise


def delete_subscription_record(item):
    if item and item.payment_proof_path:
        safe_delete_storage_reference(item.payment_proof_path)
    if item:
        db.session.delete(item)


def delete_lesson_assets(lesson):
    if not lesson:
        return
    PreservedLessonEntitlement.query.filter_by(lesson_id=lesson.id).delete(synchronize_session=False)
    for lesson_file in list(lesson.files or []):
        if lesson_file.file_path:
            safe_delete_storage_reference(lesson_file.file_path)


def delete_course_completely(course):
    """Delete a course and its enrolments/live sessions/subscription proofs."""
    if not course:
        return
    for sub in list(SubscriptionRequest.query.filter_by(course_id=course.id).all()):
        delete_subscription_record(sub)
    ZoomMeeting.query.filter_by(course_id=course.id).delete(synchronize_session=False)
    Enrollment.query.filter_by(course_id=course.id).delete(synchronize_session=False)
    db.session.delete(course)


def delete_student_account_data(user):
    student = user.student_profile
    if student:
        PreservedLessonEntitlement.query.filter_by(student_id=student.id).delete(synchronize_session=False)
        for sub in list(SubscriptionRequest.query.filter_by(student_id=student.id).all()):
            delete_subscription_record(sub)
        Enrollment.query.filter_by(student_id=student.id).delete(synchronize_session=False)
    AccessUsage.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    PasswordResetRequest.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    ContentDeletionRequest.query.filter_by(requester_id=user.id).delete(synchronize_session=False)
    db.session.delete(user)


def delete_teacher_account_data(user):
    """Delete teacher account while preserving lesson content under primary admin."""
    teacher = user.teacher_profile
    if not teacher:
        PasswordResetRequest.query.filter_by(user_id=user.id).delete(synchronize_session=False)
        ContentDeletionRequest.query.filter_by(requester_id=user.id).delete(synchronize_session=False)
        db.session.delete(user)
        return

    owner_profile = primary_admin_teacher_profile()
    if not owner_profile:
        raise RuntimeError("Primary admin profile is unavailable.")

    # Preserve paid access already purchased: each active content subscriber keeps
    # access to this teacher's existing lessons until the original expiry date.
    teacher_lessons = ContentLesson.query.filter_by(teacher_id=teacher.id).all()
    active_content_subs = SubscriptionRequest.query.filter_by(teacher_id=teacher.id, subscription_type="content", status="active").all()
    now = datetime.utcnow()
    for sub in active_content_subs:
        expiry = sub.expires_at or (sub.starts_at or sub.created_at or now) + timedelta(days=SUBSCRIPTION_DURATION_DAYS)
        if expiry < now:
            continue
        for lesson in teacher_lessons:
            existing = PreservedLessonEntitlement.query.filter_by(student_id=sub.student_id, lesson_id=lesson.id).first()
            if existing:
                if existing.expires_at < expiry:
                    existing.expires_at = expiry
            else:
                db.session.add(PreservedLessonEntitlement(student_id=sub.student_id, lesson_id=lesson.id, expires_at=expiry))

    # Preserve educational lessons and their files under TeacherAT.
    ContentLesson.query.filter_by(teacher_id=teacher.id).update(
        {ContentLesson.teacher_id: owner_profile.id},
        synchronize_session=False,
    )

    # Everything else that belongs to the deleted teacher is cleaned.
    for sub in list(SubscriptionRequest.query.filter_by(teacher_id=teacher.id).all()):
        delete_subscription_record(sub)
    for course in list(Course.query.filter_by(teacher_id=teacher.id).all()):
        delete_course_completely(course)
    ZoomMeeting.query.filter_by(teacher_id=teacher.id).delete(synchronize_session=False)

    if teacher.cv_pdf_path:
        safe_delete_storage_reference(teacher.cv_pdf_path)

    AccessUsage.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    PasswordResetRequest.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    ContentDeletionRequest.query.filter_by(requester_id=user.id).delete(synchronize_session=False)
    db.session.delete(user)



def current_user_is_primary_admin():
    return bool(current_user.is_authenticated and current_user.role == "admin" and current_user.id == primary_admin_user_id())


@app.route("/admin/user/<int:user_id>/delete-permanently", methods=["POST"])
@login_required
def admin_delete_user_permanently(user_id):
    if not current_user_is_primary_admin():
        return render_template(
            "404.html",
            message="الحذف النهائي للحسابات متاح للمدير الرئيسي فقط.",
            alpha_state="try_again",
        ), 403

    if user_id == primary_admin_user_id():
        return render_template(
            "404.html",
            message="لا يمكن حذف حساب المدير الرئيسي.",
            alpha_state="try_again",
        ), 400

    user = User.query.get_or_404(user_id)
    try:
        if user.role == "teacher" or user.teacher_profile:
            delete_teacher_account_data(user)
        elif user.role == "student" or user.student_profile:
            delete_student_account_data(user)
        else:
            AccessUsage.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            PasswordResetRequest.query.filter_by(user_id=user.id).delete(synchronize_session=False)
            ContentDeletionRequest.query.filter_by(requester_id=user.id).delete(synchronize_session=False)
            db.session.delete(user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Permanent user deletion failed")
        return render_template(
            "page.html",
            title="تعذر حذف الحساب",
            content="لم يكتمل الحذف. لم يتم اعتماد حذف جزئي في قاعدة البيانات. تحقق من التخزين ثم أعد المحاولة.",
            alpha_state="try_again",
        ), 500

    return redirect(url_for("admin_users"))


@app.route("/admin/user/<int:user_id>/promote-admin", methods=["POST"])
@login_required
def admin_promote_teacher_to_admin(user_id):
    if not current_user_is_primary_admin():
        return render_template("404.html", message="ترقية المديرين متاحة للمدير الرئيسي فقط.", alpha_state="try_again"), 403
    user = User.query.get_or_404(user_id)
    teacher = user.teacher_profile
    if user.role != "teacher" or not teacher or teacher.approval_status != "active" or not teacher.is_approved:
        return redirect(url_for("admin_users"))
    user.role = "admin"
    db.session.commit()
    return redirect(url_for("admin_users"))


@app.route("/admin/user/<int:user_id>/demote-admin", methods=["POST"])
@login_required
def admin_demote_admin_to_teacher(user_id):
    if not current_user_is_primary_admin():
        return render_template("404.html", message="تغيير صلاحيات المديرين متاح للمدير الرئيسي فقط.", alpha_state="try_again"), 403
    if user_id == current_user.id:
        return redirect(url_for("admin_users"))
    user = User.query.get_or_404(user_id)
    if user.role == "admin" and user.teacher_profile:
        user.role = "teacher"
        db.session.commit()
    return redirect(url_for("admin_users"))


@app.route("/admin/user/<int:user_id>/reset-password", methods=["POST"])
@login_required
def admin_reset_user_password(user_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    user = User.query.get_or_404(user_id)
    if user.role == "admin" and not current_user_is_primary_admin():
        return render_template(
            "404.html",
            message="تعيين كلمة مرور لحساب مدير متاح للمدير الرئيسي فقط.",
            alpha_state="try_again",
        ), 403
    new_password = request.form.get("new_password", "").strip()
    if len(new_password) >= 8:
        user.set_password(new_password)
        db.session.commit()
    return redirect(url_for("admin_users"))


STUDENT_REGISTRATION_GRADES = {
    "primary_1", "primary_2", "primary_3", "primary_4", "primary_5",
    "middle_1", "middle_2", "middle_3", "middle_4",
    "secondary_1_science_tech", "secondary_1_letters",
    "secondary_2_experimental_science", "secondary_2_mathematics",
    "secondary_2_technical_math", "secondary_2_management_economy",
    "secondary_2_letters_philosophy", "secondary_2_foreign_languages",
    "secondary_3_experimental_science", "secondary_3_mathematics",
    "secondary_3_technical_math", "secondary_3_management_economy",
    "secondary_3_letters_philosophy", "secondary_3_foreign_languages",
}
TEACHER_STAGES = {"primary", "middle", "secondary", "foundation"}
TEACHER_SUBJECT_IDS = {
    "arabic", "math", "french", "english", "science_technology", "physics",
    "physics_technology", "natural_science", "history_geography", "islamic",
    "civic", "philosophy", "economics_management", "accounting_finance", "law",
}


def teacher_registration_scope_is_valid(stage, grades, subjects):
    if stage not in TEACHER_STAGES or not grades or not subjects:
        return False
    if any(subject not in TEACHER_SUBJECT_IDS for subject in subjects):
        return False
    if stage == "primary":
        return all(grade.startswith("primary_") for grade in grades)
    if stage == "middle":
        return all(grade.startswith("middle_") for grade in grades)
    if stage == "secondary":
        return all(grade.startswith("secondary_") for grade in grades)
    if stage == "foundation":
        return subjects == ["english"] and all(grade.startswith("english_foundation_") for grade in grades)
    return False


@app.route("/register/student", methods=["GET", "POST"])
def register_student():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        if session_rate_limited("register_student", 5, 30 * 60):
            return render_template("auth/register_student.html", error="تمت محاولات تسجيل كثيرة. انتظر قليلًا ثم أعد المحاولة.", alpha_state="try_again"), 429
        record_rate_event("register_student", 30 * 60)
        full_name = request.form.get("full_name", "").strip()
        enrollment_track = request.form.get("enrollment_track", "school_year").strip() or "school_year"
        raw_grade = request.form.get("grade", "").strip()
        english_level = request.form.get("english_level", "").strip().upper()
        parent_name = request.form.get("parent_name", "").strip()
        email = normalize_email(request.form.get("email", ""))
        parent_phone = normalize_algerian_phone(request.form.get("parent_phone", ""))
        password = request.form.get("password", "")

        def registration_error(message):
            return render_template(
                "auth/register_student.html",
                error=message,
                selected_track=enrollment_track,
                selected_grade=raw_grade,
                selected_english_level=english_level,
                alpha_state="try_again",
            )

        if not all([full_name, parent_name, email, password]):
            return registration_error("يرجى ملء جميع الحقول المطلوبة، بما فيها البريد الإلكتروني.")
        if not valid_email(email):
            return registration_error("يرجى إدخال بريد إلكتروني صالح.")
        if enrollment_track not in {"school_year", "english_levels"}:
            return registration_error("مسار التسجيل المحدد غير صالح.")

        if enrollment_track == "school_year":
            if raw_grade not in STUDENT_REGISTRATION_GRADES:
                return registration_error("السنة الدراسية المختارة غير صالحة.")
            grade = normalize_student_grade(raw_grade)
            school_year = grade
            english_level = None
            stream_id = normalize_student_stream(raw_grade)
        else:
            # The level is optional: A0 is the agreed starting point when the
            # learner does not pick one, and the record keeps no school year.
            english_level = english_level or "A0"
            if english_level not in ENGLISH_LEVELS:
                return registration_error("اختر مستوى صالحاً من A0 إلى C2.")
            grade = f"english_foundation_{english_level.lower()}"
            school_year = None
            stream_id = None

        if len(password) < 8:
            return registration_error("كلمة المرور يجب أن تكون 8 أحرف على الأقل.")

        conditions = [db.func.lower(User.email) == email]
        if parent_phone:
            conditions.append(User.phone.in_(phone_lookup_values(parent_phone)))
        existing_user = User.query.filter(or_(*conditions)).first()
        if existing_user:
            return registration_error("يوجد حساب مسجل بهذا البريد الإلكتروني أو رقم الهاتف.")

        user = User(role="student", email=email, phone=parent_phone or None, is_active_account=True)
        user.set_password(password)

        student = StudentProfile(
            user=user,
            full_name=full_name,
            grade=grade,
            enrollment_track=enrollment_track,
            school_year=school_year,
            english_level=english_level,
            stream_id=stream_id,
            parent_name=parent_name,
            parent_phone=parent_phone or "",
            subscription_status="free",
        )

        db.session.add(user)
        db.session.add(student)
        db.session.commit()

        # Attach the individual lessons already listed under this name so the
        # learner's first dashboard visit shows them. A failure here must never
        # undo a successful registration.
        try:
            link_student_to_individual_slots(student)
        except Exception:
            db.session.rollback()

        clear_rate_events("register_student")
        login_user(user)
        return redirect(url_for("home"))

    return render_template(
        "auth/register_student.html",
        selected_track="school_year",
        selected_grade="",
        selected_english_level="A0",
        alpha_state="welcome",
    )


@app.route("/register/teacher", methods=["GET", "POST"])
def register_teacher():
    if current_user.is_authenticated:
        return redirect(url_for("home"))

    if request.method == "POST":
        if session_rate_limited("register_teacher", 5, 30 * 60):
            return render_template("auth/register_teacher.html", error="تمت محاولات تسجيل كثيرة. انتظر قليلًا ثم أعد المحاولة.", alpha_state="try_again"), 429
        record_rate_event("register_teacher", 30 * 60)
        full_name = request.form.get("full_name", "").strip()
        email = normalize_email(request.form.get("email", ""))
        phone = request.form.get("phone", "").strip()
        bio = request.form.get("bio", "").strip()
        teaching_stage = request.form.get("teaching_stage", "").strip()
        teaching_grade_items = [item.strip() for item in request.form.getlist("teaching_grades") if item.strip()]
        teaching_subject_items = [item.strip() for item in request.form.getlist("teaching_subjects") if item.strip()]
        teaching_grades = ",".join(teaching_grade_items)
        teaching_subjects = ",".join(teaching_subject_items)
        specialization = request.form.get("specialization", "").strip()
        birth_date_raw = request.form.get("birth_date", "").strip()
        password = request.form.get("password", "")
        cv_file = request.files.get("cv_pdf")

        if not all([full_name, email, phone, password, teaching_stage, teaching_subjects, teaching_grades]):
            return render_template("auth/register_teacher.html", alpha_state="try_again")
        if not teacher_registration_scope_is_valid(teaching_stage, teaching_grade_items, teaching_subject_items):
            return render_template("auth/register_teacher.html", alpha_state="try_again")
        birth_date = None
        if birth_date_raw:
            try:
                birth_date = datetime.strptime(birth_date_raw, "%Y-%m-%d").date()
            except ValueError:
                return render_template("auth/register_teacher.html", alpha_state="try_again")
            if birth_date > datetime.utcnow().date():
                return render_template("auth/register_teacher.html", alpha_state="try_again")

        existing_user = User.query.filter(
            (db.func.lower(User.email) == email) | (User.phone == phone)
        ).first()
        if existing_user:
            return render_template("auth/register_teacher.html", alpha_state="try_again")

        if len(password) < 8:
            return render_template("auth/register_teacher.html", alpha_state="try_again")

        cv_path = None
        if cv_file and cv_file.filename:
            if not validate_cv_upload(cv_file):
                return render_template("auth/register_teacher.html", alpha_state="try_again")
            try:
                cv_path = save_private_upload(cv_file, "teacher_cvs", content_type="application/pdf")
            except StorageError:
                logger.exception("Teacher CV upload failed")
                return render_template("auth/register_teacher.html", alpha_state="try_again")

        user = User(role="teacher", email=email, phone=phone, is_active_account=True)
        user.set_password(password)

        teacher = TeacherProfile(
            user=user,
            full_name=full_name,
            phone=phone,
            birth_date=birth_date,
            bio=bio,
            teaching_stage=teaching_stage,
            teaching_subjects=teaching_subjects,
            teaching_grades=teaching_grades,
            specialization=specialization,
            cv_pdf_path=cv_path,
            approval_status="pending",
            is_approved=False,
        )

        db.session.add(user)
        db.session.add(teacher)
        db.session.commit()

        clear_rate_events("register_teacher")
        login_user(user)
        return redirect(url_for("home"))

    return render_template("auth/register_teacher.html", alpha_state="welcome")

@app.route("/admin/students")
@login_required
def admin_students():
    if not admin_required():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح هذه الصفحة.",
            alpha_state="try_again"
        ), 403

    students = StudentProfile.query.all()

    return render_template(
        "admin/students.html",
        students=students,
        alpha_state="guide"
    )


@app.route("/admin/student/activate/<int:student_id>", methods=["POST"])
@login_required
def activate_student(student_id):
    if not admin_required():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح هذه الصفحة.",
            alpha_state="try_again"
        ), 403

    student = StudentProfile.query.get_or_404(student_id)
    student.subscription_status = "active"

    db.session.commit()

    return redirect(url_for("admin_students"))


@app.route("/admin/student/deactivate/<int:student_id>", methods=["POST"])
@login_required
def deactivate_student(student_id):
    if not admin_required():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح هذه الصفحة.",
            alpha_state="try_again"
        ), 403

    student = StudentProfile.query.get_or_404(student_id)
    student.subscription_status = "expired"

    db.session.commit()

    return redirect(url_for("admin_students"))


@app.route("/admin/foundation/<int:grade_db_id>/add-lesson")
@login_required
def admin_add_foundation_lesson(grade_db_id):
    if not can_manage_structure():
        return render_template(
            "404.html",
            message="إضافة دروس الدورة التأسيسية متاحة للمدير حالياً.",
            alpha_state="try_again"
        ), 403

    level = ContentGrade.query.get_or_404(grade_db_id)
    if not is_foundation_grade(level.grade_id):
        return render_template(
            "404.html",
            message="هذا المستوى ليس من الدورة التأسيسية.",
            alpha_state="try_again"
        ), 404

    unit = ensure_foundation_default_unit(level)
    return redirect(url_for("admin_add_lesson", unit_id=unit.id))

@app.route("/admin/add-lesson", methods=["GET", "POST"])
@login_required
def admin_add_lesson():
    if not can_add_unit_or_lesson():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لإضافة درس.",
            alpha_state="try_again"
        ), 403

    selected_unit_id = request.args.get("unit_id", type=int) or request.form.get("unit_id", type=int)
    exam_mode = request.args.get("mode") == "exam"
    if selected_unit_id:
        selected_for_mode = db.session.get(ContentUnit, selected_unit_id)
        exam_mode = exam_mode or is_exam_unit(selected_for_mode)
    if can_manage_structure():
        primary_admin_teacher_profile()
        db.session.commit()
    active_teacher = current_teacher_profile()
    if selected_unit_id:
        units = ContentUnit.query.filter_by(id=selected_unit_id).all()
    else:
        units = ContentUnit.query.join(ContentSubject).join(ContentTerm).order_by(
            ContentTerm.term_order.asc(), ContentSubject.subject_order.asc(), ContentUnit.unit_order.asc()
        ).all()
    if active_teacher and not can_manage_structure():
        units = [unit for unit in units if teacher_can_manage_unit(active_teacher, unit)]
    teachers = TeacherProfile.query.filter_by(
        approval_status="active",
        is_approved=True
    ).order_by(TeacherProfile.full_name.asc()).all()

    if request.method == "POST":
        unit_id = request.form.get("unit_id")
        title_ar = request.form.get("title_ar", "").strip()
        title_en = request.form.get("title_en", "").strip()
        lesson_order = request.form.get("lesson_order", 1)
        access_type = request.form.get("access_type", "premium")
        short_description = request.form.get("short_description", "").strip()
        lesson_text = request.form.get("lesson_text", "").strip()

        try:
            target_unit = db.session.get(ContentUnit, int(unit_id))
            lesson_order = int(lesson_order)
        except (TypeError, ValueError):
            target_unit = None
        if not target_unit or not title_ar:
            return render_template(
                "admin/add_lesson.html",
                units=units,
                teachers=teachers,
                selected_unit_id=selected_unit_id,
                is_admin=can_manage_structure(),
                exam_mode=exam_mode,
                alpha_state="try_again",
            ), 400
        if active_teacher and not can_manage_structure() and not teacher_can_manage_unit(active_teacher, target_unit):
            return render_template("404.html", message="لا يمكنك إضافة درس خارج موادك ومستوياتك المعتمدة.", alpha_state="try_again"), 403

        if access_type not in {"free", "premium"}:
            access_type = "premium"

        if can_manage_structure():
            teacher_id = request.form.get("teacher_id") or None
            teacher_id = int(teacher_id) if teacher_id else None
            if teacher_id and not db.session.get(TeacherProfile, teacher_id):
                teacher_id = None
            if teacher_id is None:
                owner = primary_admin_teacher_profile()
                teacher_id = owner.id if owner else None
        else:
            teacher_id = active_teacher.id if active_teacher else None

        lesson = ContentLesson(
            unit_id=target_unit.id,
            teacher_id=teacher_id,
            title_ar=title_ar,
            title_en=title_en,
            lesson_order=lesson_order,
            access_type=access_type,
            short_description=short_description,
            lesson_text=lesson_text,
            publish_status="published"
        )

        db.session.add(lesson)
        db.session.commit()

        return redirect(url_for("content_unit_lessons", unit_id=lesson.unit_id))

    return render_template(
        "admin/add_lesson.html",
        units=units,
        teachers=teachers,
        selected_unit_id=selected_unit_id,
        is_admin=can_manage_structure(),
        exam_mode=exam_mode,
        alpha_state="guide"
    )
@app.route("/admin/lessons")
@login_required
def admin_lessons():
    return redirect(url_for("content_library"))

@app.route("/admin/content")
@login_required
def admin_content():
    return redirect(url_for("content_library"))

@app.route("/admin/grades")
@login_required
def admin_grades():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    grades = ContentGrade.query.order_by(ContentGrade.stage_key.asc(), ContentGrade.grade_order.asc(), ContentGrade.id.asc()).all()
    return render_template("admin/grades.html", grades=grades, alpha_state="guide")


@app.route("/admin/add-grade", methods=["GET", "POST"])
@login_required
def admin_add_grade():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    if request.method == "POST":
        grade_id = request.form.get("grade_id", "").strip()
        if not grade_id or ContentGrade.query.filter_by(grade_id=grade_id).first():
            return render_template("admin/add_grade.html", alpha_state="try_again"), 400
        grade = ContentGrade(
            grade_id=grade_id,
            name_ar=request.form.get("name_ar", "").strip(),
            name_en=request.form.get("name_en", "").strip(),
            stage_key=request.form.get("stage_key", "").strip() or None,
            grade_order=request.form.get("grade_order", type=int) or 1,
        )
        db.session.add(grade)
        db.session.commit()
        return redirect(url_for("content_library"))
    return render_template("admin/add_grade.html", alpha_state="guide")


@app.route("/admin/add-stream", methods=["GET", "POST"])
@login_required
def admin_add_stream():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    grades = ContentGrade.query.filter_by(stage_key="secondary").order_by(ContentGrade.grade_order.asc()).all()
    selected_grade_id = request.args.get("grade_id", type=int)
    if request.method == "POST":
        grade_id = request.form.get("grade_id", type=int)
        stream_id = request.form.get("stream_id", "").strip()
        if not grade_id or not stream_id or ContentStream.query.filter_by(grade_id=grade_id, stream_id=stream_id).first():
            return render_template("admin/add_stream.html", grades=grades, selected_grade_id=selected_grade_id, alpha_state="try_again"), 400
        stream = ContentStream(
            grade_id=grade_id,
            stream_id=stream_id,
            name_ar=request.form.get("name_ar", "").strip(),
            name_en=request.form.get("name_en", "").strip(),
            stream_order=request.form.get("stream_order", type=int) or 1,
        )
        db.session.add(stream)
        db.session.commit()
        return redirect(url_for("content_grade_terms", grade_db_id=grade_id))
    return render_template("admin/add_stream.html", grades=grades, selected_grade_id=selected_grade_id, alpha_state="guide")


@app.route("/admin/subjects")
@login_required
def admin_subjects():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    subjects = ContentSubject.query.order_by(ContentSubject.id.asc()).all()
    return render_template("admin/subjects.html", subjects=subjects, alpha_state="guide")


@app.route("/admin/add-subject", methods=["GET", "POST"])
@login_required
def admin_add_subject():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    terms = ContentTerm.query.order_by(ContentTerm.term_order.asc(), ContentTerm.id.asc()).all()
    selected_term_id = request.args.get("term_id", type=int)
    if request.method == "POST":
        term_id = request.form.get("term_id", type=int)
        subject_id = request.form.get("subject_id", "").strip()
        if not term_id or not subject_id or ContentSubject.query.filter_by(term_id=term_id, subject_id=subject_id).first():
            return render_template("admin/add_subject.html", terms=terms, selected_term_id=selected_term_id, alpha_state="try_again"), 400
        subject = ContentSubject(
            term_id=term_id,
            subject_id=subject_id,
            name_ar=request.form.get("name_ar", "").strip(),
            name_en=request.form.get("name_en", "").strip(),
            subject_order=request.form.get("subject_order", type=int) or 1,
        )
        db.session.add(subject)
        db.session.commit()
        return redirect(url_for("content_term_subjects_by_id", term_db_id=term_id))
    return render_template("admin/add_subject.html", terms=terms, selected_term_id=selected_term_id, alpha_state="guide")


@app.route("/admin/terms")
@login_required
def admin_terms():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    terms = ContentTerm.query.order_by(ContentTerm.id.asc()).all()
    return render_template("admin/terms.html", terms=terms, alpha_state="guide")


@app.route("/admin/add-term", methods=["GET", "POST"])
@login_required
def admin_add_term():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    grades = ContentGrade.query.order_by(ContentGrade.stage_key.asc(), ContentGrade.grade_order.asc()).all()
    streams = ContentStream.query.order_by(ContentStream.grade_id.asc(), ContentStream.stream_order.asc()).all()
    selected_grade_id = request.args.get("grade_id", type=int)
    selected_stream_id = request.args.get("stream_id", type=int)
    if request.method == "POST":
        grade_id = request.form.get("grade_id", type=int)
        stream_id = request.form.get("stream_id", type=int)
        # Exactly one parent: direct grade or secondary stream.
        if bool(grade_id) == bool(stream_id):
            return render_template("admin/add_term.html", grades=grades, streams=streams, selected_grade_id=selected_grade_id, selected_stream_id=selected_stream_id, alpha_state="try_again"), 400
        term = ContentTerm(
            grade_id=grade_id,
            stream_id=stream_id,
            term_id=request.form.get("term_id", "").strip(),
            name_ar=request.form.get("name_ar", "").strip(),
            name_en=request.form.get("name_en", "").strip(),
            term_order=request.form.get("term_order", type=int) or 1,
        )
        db.session.add(term)
        db.session.commit()
        return redirect(url_for("content_stream_terms", stream_id=stream_id)) if stream_id else redirect(url_for("content_grade_terms", grade_db_id=grade_id))
    return render_template("admin/add_term.html", grades=grades, streams=streams, selected_grade_id=selected_grade_id, selected_stream_id=selected_stream_id, alpha_state="guide")


@app.route("/admin/units")
@login_required
def admin_units():
    return redirect(url_for("content_library"))


@app.route("/admin/add-unit", methods=["GET", "POST"])
@login_required
def admin_add_unit():
    if not can_add_unit_or_lesson():
        return render_template("404.html", message="ليست لديك صلاحية لإضافة وحدة.", alpha_state="try_again"), 403
    selected_subject_id = request.args.get("subject_id", type=int)
    active_teacher = current_teacher_profile()
    subjects = ContentSubject.query.filter_by(id=selected_subject_id).all() if selected_subject_id else ContentSubject.query.order_by(ContentSubject.id.asc()).all()
    if active_teacher and not can_manage_structure():
        subjects = [subject for subject in subjects if teacher_can_manage_subject_grade(active_teacher, subject.grade.grade_id if subject.grade else "", subject.subject_id)]
    if request.method == "POST":
        subject_id = request.form.get("subject_id", type=int)
        unit_order = request.form.get("unit_order", type=int) or 1
        target_subject = db.session.get(ContentSubject, subject_id) if subject_id else None
        if not target_subject or not request.form.get("title_ar", "").strip():
            return render_template("admin/add_unit.html", subjects=subjects, selected_subject_id=selected_subject_id, alpha_state="try_again"), 400
        if active_teacher and not can_manage_structure() and not teacher_can_manage_subject_grade(active_teacher, target_subject.grade.grade_id if target_subject.grade else "", target_subject.subject_id):
            return render_template("404.html", message="لا يمكنك إضافة وحدة خارج موادك ومستوياتك المعتمدة.", alpha_state="try_again"), 403
        unit = ContentUnit(
            subject_id=subject_id,
            unit_order=unit_order,
            title_ar=request.form.get("title_ar", "").strip(),
            title_en=request.form.get("title_en", "").strip(),
            description_ar=request.form.get("description_ar", "").strip(),
        )
        db.session.add(unit)
        db.session.commit()
        return redirect(url_for("content_subject_units", subject_id=subject_id))
    return render_template("admin/add_unit.html", subjects=subjects, selected_subject_id=selected_subject_id, alpha_state="guide")


@app.route("/admin/delete-unit/<int:unit_id>", methods=["POST"])
@login_required
def delete_unit(unit_id):
    if not admin_required():
        return render_template("404.html", message="حذف الوحدات متاح للمدير فقط.", alpha_state="try_again"), 403
    unit = ContentUnit.query.get_or_404(unit_id)
    subject_id = unit.subject_id
    try:
        for lesson in list(unit.lessons or []):
            delete_lesson_assets(lesson)
        db.session.delete(unit)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Unit deletion/storage cleanup failed")
        return render_template("page.html", title="تعذر حذف الوحدة", content="تعذر تنظيف ملفات الوحدة من التخزين. لم يتم اعتماد حذف جزئي.", alpha_state="try_again"), 500
    return redirect(url_for("content_subject_units", subject_id=subject_id))


@app.route("/admin/upload-file/<int:lesson_id>", methods=["POST"])
@login_required
def upload_lesson_file(lesson_id):
    lesson = ContentLesson.query.get_or_404(lesson_id)
    if not can_edit_content_lesson(lesson):
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لرفع ملفات لهذا الدرس.",
            alpha_state="try_again"
        ), 403

    uploaded_file = request.files.get("lesson_file")
    if not uploaded_file or uploaded_file.filename == "":
        return redirect(url_for("edit_lesson", lesson_id=lesson.id))

    file_title = request.form.get("file_title", "").strip()
    file_type = request.form.get("file_type", "pdf").strip().lower()
    access_type = request.form.get("access_type", "premium").strip().lower()
    if access_type not in {"free", "premium"}:
        access_type = "premium"

    if not file_title or not validate_lesson_upload(uploaded_file, file_type):
        return render_template(
            "404.html",
            message="نوع الملف غير مسموح أو محتوى الملف لا يطابق امتداده.",
            alpha_state="try_again"
        ), 400

    # Never trust a browser-supplied MIME type for files served later.
    # validate_lesson_upload() has already verified extension + magic bytes.
    image_ext = uploaded_file.filename.rsplit(".", 1)[-1].lower() if "." in uploaded_file.filename else ""
    trusted_image_type = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}.get(image_ext, "application/octet-stream")
    content_types = {
        "pdf": "application/pdf",
        "image": trusted_image_type,
        "video": "video/mp4",
        "audio": "audio/mpeg",
    }
    try:
        file_reference = save_private_upload(
            uploaded_file,
            "lesson_files",
            content_type=content_types[file_type],
        )
    except StorageError:
        logger.exception("Lesson upload failed")
        return render_template(
            "404.html",
            message="تعذر حفظ الملف. تحقق من ربط التخزين في إعدادات المنصة.",
            alpha_state="try_again"
        ), 503

    lesson_file = LessonFile(
        lesson_id=lesson.id,
        title=file_title,
        file_type=file_type,
        access_type=access_type,
        file_path=file_reference
    )
    db.session.add(lesson_file)
    db.session.commit()
    return redirect(url_for("edit_lesson", lesson_id=lesson.id))


@app.route("/admin/edit-lesson/<int:lesson_id>", methods=["GET", "POST"])
@login_required
def edit_lesson(lesson_id):

    lesson = ContentLesson.query.get_or_404(lesson_id)

    if not can_edit_content_lesson(lesson):
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لتعديل هذا الدرس.",
            alpha_state="try_again"
        ), 403

    if request.method == "POST":
        lesson.title_ar = request.form.get("title_ar", "").strip()
        lesson.title_en = request.form.get("title_en", "").strip()
        lesson.lesson_order = int(request.form.get("lesson_order", 1))
        lesson.access_type = request.form.get("access_type", "premium")
        lesson.short_description = request.form.get("short_description", "").strip()
        lesson.lesson_text = request.form.get("lesson_text", "").strip()

        db.session.commit()

        return redirect(url_for("content_unit_lessons", unit_id=lesson.unit_id))

    return render_template(
        "admin/edit_lesson.html",
        lesson=lesson,
        is_admin=can_manage_structure(),
        alpha_state="guide"
    )

@app.route("/admin/view-lesson/<int:lesson_id>")
@login_required
def admin_view_lesson(lesson_id):

    if not admin_required():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح هذه الصفحة.",
            alpha_state="try_again"
        ), 403

    lesson = ContentLesson.query.get_or_404(lesson_id)

    return render_template(
        "admin/view_lesson.html",
        lesson=lesson,
        alpha_state="lesson"
    )


@app.route("/learn/lesson/<int:lesson_id>")
def learn_lesson(lesson_id):
    """Private Lesson/Course content: owner/admin or a preserved explicit legacy entitlement only."""
    lesson = ContentLesson.query.get_or_404(lesson_id)
    lesson_grade_id = get_lesson_grade_id(lesson)

    can_access_premium = False
    if current_user.is_authenticated:
        if current_user.role == "admin":
            can_access_premium = True
        elif current_user.role == "teacher":
            teacher = teacher_required()
            can_access_premium = bool(teacher and lesson.teacher_id is not None and lesson.teacher_id == teacher.id)
        elif current_user.role == "student":
            profile = current_user.student_profile
            can_access_premium = bool(
                profile
                and student_can_access_grade(lesson_grade_id)
                and preserved_lesson_access(profile, lesson)
            )

    if not can_access_premium:
        return render_template(
            "page.html", title="هذا الدرس متاح ضمن الاشتراك",
            content="هذا الدرس يُفتح باشتراك مستواه (1000 دج لمدة 31 يومًا). جرّب أيضًا الأدوات والألعاب المجانية من الصفحة الرئيسية.",
            action_url=url_for("courses"), action_label="استعرض الدورات والاشتراكات",
            alpha_state="locked"
        ), 403

    lesson_content = resolve_lesson_content_for_db_lesson(lesson)
    if lesson_content:
        return render_template(
            "lesson_content.html", lesson_content=lesson_content,
            tool_url=lesson_content_tool_url(lesson_content), games_url=lesson_content_games_url(lesson_content),
            legacy_lesson=lesson, can_access_premium=True,
            allowed_legacy_file_ids=legacy_allowed_file_ids(lesson), alpha_state="lesson",
        )
    return render_template("learn_lesson.html", lesson=lesson, can_access_premium=True, alpha_state="lesson")

@app.route("/lesson-file/<int:file_id>")
def protected_lesson_file(file_id):
    lesson_file = LessonFile.query.get_or_404(file_id)
    lesson = lesson_file.lesson
    allowed = _lesson_file_access_allowed(lesson_file)

    if not allowed:
        return render_template(
            "404.html",
            message="هذا الملف غير متاح لحسابك.",
            alpha_state="locked",
        ), 403

    try:
        body, content_type, filename = read_private_reference(lesson_file.file_path)
    except FileNotFoundError:
        return render_template("404.html", message="لم يتم العثور على الملف.", alpha_state="try_again"), 404
    except StorageError:
        logger.exception("Lesson file read failed")
        return render_template("404.html", message="تعذر قراءة الملف من التخزين.", alpha_state="try_again"), 503

    response = send_file(
        BytesIO(body),
        mimetype=content_type,
        download_name=filename,
        as_attachment=False,
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/admin/teacher/<int:teacher_id>/cv")
@login_required
def admin_teacher_cv(teacher_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذا الملف.", alpha_state="try_again"), 403
    teacher = TeacherProfile.query.get_or_404(teacher_id)
    if not teacher.cv_pdf_path:
        return render_template("404.html", message="لا توجد سيرة ذاتية مرفوعة.", alpha_state="try_again"), 404
    try:
        body, content_type, filename = read_private_reference(teacher.cv_pdf_path)
    except FileNotFoundError:
        return render_template("404.html", message="لم يتم العثور على ملف السيرة الذاتية.", alpha_state="try_again"), 404
    except StorageError:
        logger.exception("Teacher CV read failed")
        return render_template("404.html", message="تعذر قراءة السيرة الذاتية من التخزين.", alpha_state="try_again"), 503

    response = send_file(
        BytesIO(body),
        mimetype=content_type or "application/pdf",
        download_name=filename,
        as_attachment=False,
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


# ============================================================
# Student content navigation - database based
# المرحلة → السنة → الشعبة/الفصل → المادة → الوحدة → الدرس
# ============================================================


@app.route("/content")
@login_required
def content_library():
    # Content bookmarks open the public Lessons page (grades 1AP -> BAC).
    return redirect(url_for("lessons_hub"))


@app.route("/content/stage/<stage_key>")
@login_required
def content_stage(stage_key):
    stage = stage_info(stage_key)
    if not stage:
        return render_template("404.html", message="لم يتم العثور على المرحلة.", alpha_state="try_again"), 404
    if current_user.role == "student":
        return redirect(url_for("lessons_hub"))
    grades = canonical_grade_rows_for_stage(stage_key) if stage_key in {"primary", "middle"} else ContentGrade.query.filter_by(stage_key=stage_key).order_by(ContentGrade.grade_order.asc(), ContentGrade.id.asc()).all()
    return render_template("content_stage.html", stage=stage, stage_key=stage_key, grades=grades, **content_admin_context(), alpha_state="guide")


@app.route("/content/grade-key/<grade_id>")
@login_required
def content_canonical_grade(grade_id):
    grade = canonical_grade_view(grade_id)
    access_error = _lesson_content_access_denied(grade_id)
    if access_error:
        return access_error
    canonical_terms = canonical_term_view_rows(grade)
    return render_template("content_grade_terms.html", grade=grade, terms=[], canonical_terms=canonical_terms, has_lesson_content=True, **content_admin_context(), alpha_state="guide")


@app.route("/content/grade-key/<grade_id>/term/<term_id>")
@login_required
def content_canonical_term(grade_id, term_id):
    grade = canonical_grade_view(grade_id)
    access_error = _lesson_content_access_denied(grade_id)
    if access_error:
        return access_error
    term = canonical_curriculum_term(grade.grade_id, term_id)
    if not term:
        return render_template("404.html", message="لم يتم العثور على الفصل.", alpha_state="try_again"), 404
    db_grade = getattr(grade, "db_grade", None)
    db_term = ContentTerm.query.filter_by(grade_id=db_grade.id, term_id=term_id, stream_id=None).first() if db_grade else None
    db_subjects = ContentSubject.query.filter_by(term_id=db_term.id).order_by(ContentSubject.subject_order.asc()).all() if db_term else []
    return render_template("content_canonical_term.html", grade=grade, term=term, db_term=db_term, db_subjects=db_subjects, **content_admin_context(), alpha_state="guide")


@app.route("/content/grade-key/<grade_id>/term/<term_id>/subject/<subject_id>")
@login_required
def content_canonical_subject(grade_id, term_id, subject_id):
    if subject_id != "english":
        return render_template("404.html", message="لم يتم العثور على المادة.", alpha_state="try_again"), 404
    grade = canonical_grade_view(grade_id)
    access_error = _lesson_content_access_denied(grade_id)
    if access_error:
        return access_error
    term = canonical_curriculum_term(grade.grade_id, term_id)
    if not term:
        return render_template("404.html", message="لم يتم العثور على الفصل.", alpha_state="try_again"), 404
    db_grade = getattr(grade, "db_grade", None)
    db_term = ContentTerm.query.filter_by(grade_id=db_grade.id, term_id=term_id, stream_id=None).first() if db_grade else None
    return render_template("content_canonical_subject.html", grade=grade, term=term, db_term=db_term, db_subjects=[], **content_admin_context(), alpha_state="guide")


@app.route("/content/foundation")
@login_required
def content_foundation_levels():
    levels = ContentGrade.query.filter(ContentGrade.grade_id.startswith("english_foundation_")).all()
    levels = sorted(levels, key=foundation_level_sort_key)
    return render_template("foundation/index.html", levels=levels, **content_admin_context(), alpha_state="guide")


def _grade_direct_terms(grade):
    return ContentTerm.query.filter_by(grade_id=grade.id, stream_id=None).order_by(ContentTerm.term_order.asc()).all()


@app.route("/content/grade/<int:grade_db_id>")
@login_required
def content_grade_terms(grade_db_id):
    grade = ContentGrade.query.get_or_404(grade_db_id)
    access_error = require_grade_access(grade)
    if access_error:
        return access_error

    if is_foundation_grade(grade.grade_id):
        lessons = []
        for term in _grade_direct_terms(grade):
            for subject in term.subjects:
                for unit in subject.units:
                    lessons.extend(unit.lessons)
        lessons = sorted(lessons, key=lambda lesson: lesson.lesson_order or 1)
        return render_template("foundation/level_lessons.html", level=grade, lessons=lessons, **content_admin_context(), alpha_state="guide")

    streams = ContentStream.query.filter_by(grade_id=grade.id).order_by(ContentStream.stream_order.asc()).all()
    if streams:
        if current_user.role == "student" and current_user.student_profile and current_user.student_profile.stream_id:
            streams = [stream for stream in streams if stream.stream_id == current_user.student_profile.stream_id]
        return render_template("content_grade_streams.html", grade=grade, streams=streams, **content_admin_context(), alpha_state="guide")

    if lesson_content_available(grade.grade_id):
        canonical_terms = canonical_term_view_rows(grade)
        return render_template(
            "content_grade_terms.html", grade=grade, terms=[], canonical_terms=canonical_terms,
            has_lesson_content=True, **content_admin_context(), alpha_state="guide"
        )

    terms = _grade_direct_terms(grade)
    return render_template(
        "content_grade_terms.html", grade=grade, terms=terms, canonical_terms=[],
        has_lesson_content=False, **content_admin_context(), alpha_state="guide"
    )


@app.route("/content/stream/<int:stream_id>")
@login_required
def content_stream_terms(stream_id):
    stream = ContentStream.query.get_or_404(stream_id)
    access_error = require_grade_access(stream.grade)
    if access_error:
        return access_error
    terms = ContentTerm.query.filter_by(stream_id=stream.id, grade_id=None).order_by(ContentTerm.term_order.asc()).all()
    return render_template("content_stream_terms.html", grade=stream.grade, stream=stream, terms=terms, **content_admin_context(), alpha_state="guide")


EXAM_UNIT_MARKER = "[TEACHERAT_EXAMS]"

def is_exam_unit(unit):
    """Identify the hidden per-subject unit used by the term Exams section.

    The feature reuses ContentUnit/ContentLesson, so no production DB migration is required.
    """
    if not unit:
        return False
    return (
        str(unit.title_en or "").strip().lower() in {"exams", "exams & practice"}
        or str(unit.description_ar or "").startswith(EXAM_UNIT_MARKER)
    )

def term_exam_unit(subject):
    for unit in list(subject.units or []):
        if is_exam_unit(unit):
            return unit
    return None

@app.route("/content/term/<int:term_db_id>")
@login_required
def content_term_subjects_by_id(term_db_id):
    term = ContentTerm.query.get_or_404(term_db_id)
    grade = term.grade_obj
    access_error = require_grade_access(grade)
    if access_error:
        return access_error
    subjects = ContentSubject.query.filter_by(term_id=term.id).order_by(ContentSubject.subject_order.asc()).all()
    return render_template("content_term_subjects.html", grade=grade, stream=term.stream, term=term, subjects=subjects, **content_admin_context(), alpha_state="guide")


@app.route("/content/term/<int:term_db_id>/exams")
@login_required
def content_term_exams(term_db_id):
    term = ContentTerm.query.get_or_404(term_db_id)
    grade = term.grade_obj
    access_error = require_grade_access(grade)
    if access_error:
        return access_error
    subjects = ContentSubject.query.filter_by(term_id=term.id).order_by(ContentSubject.subject_order.asc()).all()
    teacher = current_teacher_profile()
    exam_rows = []
    for subject in subjects:
        unit = term_exam_unit(subject)
        can_manage = can_manage_structure() or bool(
            teacher and teacher_can_manage_subject_grade(teacher, grade.grade_id if grade else "", subject.subject_id)
        )
        exam_rows.append({"subject": subject, "unit": unit, "exam_count": len(unit.lessons) if unit else 0, "can_manage": can_manage})
    return render_template(
        "content_term_exams.html", grade=grade, stream=term.stream, term=term, exam_rows=exam_rows,
        **content_admin_context(), alpha_state="quiz"
    )


@app.route("/content/term/<int:term_db_id>/exams/subject/<int:subject_id>/add", methods=["POST"])
@login_required
def ensure_term_exam_unit(term_db_id, subject_id):
    term = ContentTerm.query.get_or_404(term_db_id)
    subject = ContentSubject.query.get_or_404(subject_id)
    if subject.term_id != term.id:
        return render_template("404.html", message="المادة لا تنتمي إلى هذا الفصل.", alpha_state="try_again"), 404
    grade = term.grade_obj
    access_error = require_grade_access(grade)
    if access_error:
        return access_error
    teacher = current_teacher_profile()
    if not can_manage_structure() and not (teacher and teacher_can_manage_subject_grade(teacher, grade.grade_id if grade else "", subject.subject_id)):
        return render_template("404.html", message="ليست لديك صلاحية لإضافة امتحان لهذه المادة.", alpha_state="try_again"), 403
    unit = term_exam_unit(subject)
    if not unit:
        unit = ContentUnit(subject_id=subject.id, unit_order=999, title_ar="الامتحانات والمقترحات", title_en="Exams & Practice", description_ar=f"{EXAM_UNIT_MARKER} قسم مخصص لامتحانات ومقترحات هذا الفصل.")
        db.session.add(unit)
        db.session.commit()
    return redirect(url_for("admin_add_lesson", unit_id=unit.id, mode="exam"))


# Compatibility with old term URL shape.
@app.route("/content/grade/<int:grade_db_id>/term/<term_id>")
@login_required
def content_grade_term_subjects(grade_db_id, term_id):
    grade = ContentGrade.query.get_or_404(grade_db_id)
    access_error = require_grade_access(grade)
    if access_error:
        return access_error

    canonical_term = canonical_curriculum_term(grade.grade_id, term_id)
    if canonical_term:
        db_term = ContentTerm.query.filter_by(grade_id=grade.id, term_id=term_id, stream_id=None).first()
        db_subjects = []
        if db_term:
            db_subjects = ContentSubject.query.filter_by(term_id=db_term.id).order_by(ContentSubject.subject_order.asc()).all()
        return render_template(
            "content_canonical_term.html", grade=grade, term=canonical_term, db_term=db_term,
            db_subjects=db_subjects, **content_admin_context(), alpha_state="guide"
        )

    term = ContentTerm.query.filter_by(grade_id=grade.id, term_id=term_id, stream_id=None).first()
    if not term:
        return render_template("404.html", message="لم يتم العثور على الفصل.", alpha_state="try_again"), 404
    return redirect(url_for("content_term_subjects_by_id", term_db_id=term.id))


@app.route("/content/subject/<int:subject_id>")
@app.route("/content/subject/<int:subject_id>/term/<term_id>")
@login_required
def content_subject_units(subject_id, term_id=None):
    subject = ContentSubject.query.get_or_404(subject_id)
    grade = subject.grade
    access_error = require_grade_access(grade)
    if access_error:
        return access_error
    units = ContentUnit.query.filter_by(subject_id=subject.id).order_by(ContentUnit.unit_order.asc()).all()
    units = [unit for unit in units if not is_exam_unit(unit)]
    return render_template("content_subject_units.html", grade=grade, stream=subject.term.stream, subject=subject, term=subject.term, units=units, **content_admin_context(), alpha_state="guide")


def _db_english_subject_for_term(db_term):
    if not db_term:
        return None
    subjects = ContentSubject.query.filter_by(term_id=db_term.id).order_by(ContentSubject.subject_order.asc()).all()
    exact = [subject for subject in subjects if str(subject.subject_id or "").strip().lower() == "english"]
    if exact:
        return exact[0]
    named = [subject for subject in subjects if "english" in _norm_title(subject.name_en)]
    return named[0] if named else None


def find_db_lesson_for_canonical(grade_id: str, curriculum: Dict[str, Any], lesson_id: str = ""):
    """Attach legacy DB data only when a safely scoped match exists. Never broad-search other units."""
    try:
        normalized_grade = normalize_student_grade(grade_id)
        grade = ContentGrade.query.filter_by(grade_id=normalized_grade).first()
        if not grade:
            return None
        term_meta = (curriculum or {}).get("term") or {}
        unit_meta = (curriculum or {}).get("sequence_or_unit") or {}
        lesson_meta = (curriculum or {}).get("lesson") or {}
        db_term = ContentTerm.query.filter_by(
            grade_id=grade.id, term_id=str(term_meta.get("id") or ""), stream_id=None
        ).first()
        subject = _db_english_subject_for_term(db_term)
        if not subject:
            return None
        units = [unit for unit in (subject.units or []) if not is_exam_unit(unit)]
        unit_titles = {_norm_title(unit_meta.get("title_en")), _norm_title(unit_meta.get("title_ar"))} - {""}
        by_title = [unit for unit in units if unit_titles & {_norm_title(unit.title_en), _norm_title(unit.title_ar)}]
        unit_order = int(unit_meta.get("order") if unit_meta.get("order") is not None else -999)
        by_order = [unit for unit in units if int(unit.unit_order or -998) == unit_order]
        db_unit = (by_title or by_order or [None])[0]
        if not db_unit:
            return None
        lessons = [lesson for lesson in (db_unit.lessons or []) if str(lesson.publish_status or "").strip().lower() == "published"]
        lesson_titles = {_norm_title(lesson_meta.get("title")), _norm_title(lesson_meta.get("canonical_title")), _norm_title(lesson_meta.get("title_en")), _norm_title(lesson_meta.get("title_ar"))} - {""}
        by_title = [lesson for lesson in lessons if lesson_titles & {_norm_title(lesson.title_en), _norm_title(lesson.title_ar)}]
        lesson_number = lesson_meta.get("number") if lesson_meta.get("number") is not None else lesson_meta.get("number_in_section")
        lesson_order = int(lesson_number if lesson_number is not None else -999)
        by_order = [lesson for lesson in lessons if int(lesson.lesson_order or -998) == lesson_order]
        return (by_title or by_order or [None])[0]
    except (AttributeError, TypeError, ValueError):
        return None


def _lesson_file_access_allowed(lesson_file) -> bool:
    """Supporting files inherit private Lesson/Course authorization; no free/public bypass."""
    if not lesson_file or not lesson_file.lesson:
        return False
    lesson = lesson_file.lesson
    if current_user.is_authenticated and current_user.role == "admin":
        return True
    if current_user.is_authenticated and current_user.role == "teacher":
        teacher = teacher_required()
        return bool(teacher and lesson.teacher_id is not None and lesson.teacher_id == teacher.id)
    if current_user.is_authenticated and current_user.role == "student" and current_user.student_profile:
        grade_id = get_lesson_grade_id(lesson)
        return bool(student_can_access_grade(grade_id) and preserved_lesson_access(current_user.student_profile, lesson))
    return False


def legacy_lesson_resource_access(lesson) -> bool:
    if not lesson or str(lesson.publish_status or "").strip().lower() != "published":
        return False
    return any(_lesson_file_access_allowed(file) for file in (lesson.files or []))


def legacy_allowed_file_ids(lesson):
    if not lesson:
        return set()
    return {file.id for file in (lesson.files or []) if _lesson_file_access_allowed(file)}


def canonical_lesson_rows_for_db_unit(unit):
    """Return canonical Lesson Content rows for one existing DB unit.

    This merges programmed content into the legacy term/unit/lesson navigation
    without creating a second curriculum tree or changing existing lesson/file IDs.
    """
    try:
        grade_id = normalize_student_grade(unit.subject.grade.grade_id)
        index = load_lesson_content_index(grade_id)
        if not index or not unit.subject or not unit.subject.term:
            return {}
        db_term_id = str(unit.subject.term.term_id or "")
        term = next((t for t in (index.get("terms") or []) if str(t.get("term_id")) == db_term_id), None)
        if not term:
            return {}
        unit_titles = {_norm_title(unit.title_en), _norm_title(unit.title_ar)} - {""}
        units = term.get("units") or []
        by_title = [u for u in units if unit_titles & {_norm_title(u.get("title_en")), _norm_title(u.get("title_ar"))}]
        by_order = [u for u in units if int(u.get("unit_order") or -1) == int(unit.unit_order or -2)]
        canonical_unit = (by_title or by_order or [None])[0]
        if not canonical_unit:
            return {}
        rows = canonical_unit.get("lessons") or []
        return {int(row.get("lesson_number") or -1): row for row in rows if row.get("lesson_number") is not None}
    except (AttributeError, TypeError, ValueError):
        return {}


@app.route("/content/unit/<int:unit_id>")
@login_required
def content_unit_lessons(unit_id):
    unit = ContentUnit.query.get_or_404(unit_id)
    grade = unit.subject.grade
    access_error = require_grade_access(grade)
    if access_error:
        return access_error
    lessons = ContentLesson.query.filter_by(unit_id=unit.id).order_by(ContentLesson.lesson_order.asc()).all()
    lesson_groups = []
    by_teacher = {}
    for lesson in lessons:
        teacher_name = lesson.teacher.full_name if lesson.teacher else "TeacherAT"
        teacher_key = lesson.teacher_id or 0
        if teacher_key not in by_teacher:
            by_teacher[teacher_key] = {"teacher_id": lesson.teacher_id, "teacher_name": teacher_name, "lessons": []}
            lesson_groups.append(by_teacher[teacher_key])
        by_teacher[teacher_key]["lessons"].append(lesson)
    canonical_by_order = canonical_lesson_rows_for_db_unit(unit)
    canonical_lesson_rows = {lesson.id: canonical_by_order.get(int(lesson.lesson_order or -1)) for lesson in lessons}
    return render_template("content_unit_lessons.html", grade=grade, stream=unit.subject.term.stream, subject=unit.subject, term=unit.subject.term, unit=unit, lessons=lessons, lesson_groups=lesson_groups, canonical_lesson_rows=canonical_lesson_rows, is_exam_unit=is_exam_unit(unit), **content_admin_context(), alpha_state="guide")


@app.route("/content/exam-grade/<int:grade_db_id>")
@login_required
def content_exam_grade_subjects(grade_db_id):
    return redirect(url_for("content_grade_terms", grade_db_id=grade_db_id))


@app.route("/content/exam-subject/<int:subject_id>")
@login_required
def content_exam_subject_units(subject_id):
    return redirect(url_for("content_subject_units", subject_id=subject_id))


@app.route("/content/secondary/<year_key>")
@login_required
def content_secondary_tracks(year_key):
    grade = ContentGrade.query.filter_by(grade_id=year_key).first()
    if grade:
        return redirect(url_for("content_grade_terms", grade_db_id=grade.id))
    return render_template("404.html", message="لم يتم العثور على السنة الثانوية.", alpha_state="try_again"), 404


def _lesson_content_access_denied(grade_id: str):
    """Unified gate for one grade's English lessons.

    Allowed to: admin, a teacher owner, or any user whose *exact* scope
    subscription (this grade, or the CEFR scope for A0-C2 levels) is active.
    Other grades' subscriptions never leak here.
    """
    grade_id = normalize_student_grade(grade_id)
    is_cefr = is_foundation_grade(grade_id)
    supported = (grade_id in LESSON_CONTENT_GRADES) or (is_cefr and bool(foundation_grade_ids()))
    if not supported or (not is_cefr and not lesson_content_available(grade_id)):
        return render_template("404.html", message="محتوى الدروس غير متاح لهذا المستوى حالياً.", alpha_state="try_again"), 404
    if not current_user.is_authenticated:
        return render_template(
            "page.html",
            title="دروس هذا المستوى بين يديك",
            content=(
                "سجّل الدخول لفتح دورة اللغة الإنجليزية بالمستويات A0–C2 وبدء التعلم."
                if is_cefr
                else f"سجّل الدخول لفتح دروس مستوى {grade_id} والتدرب على أدواته وألعابه."
            ),
            action_url=url_for("login"),
            action_label="تسجيل الدخول",
            alpha_state="locked",
        ), 403
    if current_user.role == "admin":
        return None
    if current_user.role == "teacher":
        teacher = current_user.teacher_profile
        scope_ok = bool(teacher and grade_id in {normalize_student_grade(x) for x in teacher_grade_list(teacher)})
        if not is_cefr and scope_ok:
            return None
    scope = access_scope_for(grade_id)
    if scope and active_educational_access(current_user, scope):
        return None
    if is_cefr:
        content = "مسار الإنجليزية بالمستويات A0-C2 اشتراك مستقل بقيمة 1000 دج لمدة 31 يومًا."
        action = url_for("educational_access_payment", grade_id=FOUNDATION_COURSE_ACCESS_ID)
        label = "الاشتراك في A0-C2 بـ1000 دج"
    else:
        content = (
            f"اشتراك مستوى {grade_id} (1000 دج) يفتح دروس هذا المستوى وأدواته وألعابه فقط، "
            "ولا يفتح مسار A0-C2 ولا أي مستوى آخر."
        )
        action = url_for("educational_access_payment", grade_id=grade_id)
        label = f"الاشتراك في {grade_id} بـ1000 دج"
    return render_template(
        "page.html",
        title="هذا المحتوى يحتاج اشتراك مستواه",
        content=content,
        action_url=action,
        action_label=label,
        alpha_state="locked",
    ), 403

def can_access_canonical_lesson(grade_id: str, lesson_id: str, legacy_lesson=None):
    """Single access rule for canonical lessons (grade scope or CEFR scope)."""
    grade_id = normalize_student_grade(grade_id)
    if current_user.is_authenticated and current_user.role == "admin":
        return True, "admin"
    if current_user.is_authenticated and current_user.role == "teacher":
        teacher = current_user.teacher_profile
        if teacher and legacy_lesson and legacy_lesson.teacher_id == teacher.id:
            return True, "owner"
    scope = access_scope_for(grade_id)
    if scope and active_educational_access(current_user, scope):
        return True, "subscription"
    return False, "subscribe"


def _canonical_lesson_requires_scope(grade_id: str) -> str:
    """Return the scope id needed to open a canonical lesson."""
    return access_scope_for(grade_id) or ""


@app.route("/lesson-content/<grade_id>")
def lesson_content_grade(grade_id: str):
    grade_id = normalize_student_grade(grade_id)
    is_cefr = is_foundation_grade(grade_id)
    supported = (grade_id in LESSON_CONTENT_GRADES) or (is_cefr and bool(foundation_grade_ids()))
    if not supported:
        return render_template(
            "lessons_soon.html",
            grade_id=grade_id,
            alpha_state="guide",
        )
    denied = _lesson_content_access_denied(grade_id)
    if denied:
        return denied
    index = load_lesson_content_index(grade_id)
    if not index:
        return render_template(
            "lessons_soon.html",
            grade_id=grade_id,
            alpha_state="guide",
        )
    return render_template("lesson_content_index.html", index=index, grade_id=grade_id, alpha_state="guide")


@app.route("/lesson-content")
def lesson_content_home():
    # Legacy URL kept working: renders the independent Lessons page directly.
    return render_template("lessons.html", lessons_hub=build_lessons_hub(), alpha_state="guide")


@app.route("/lesson-content/<grade_id>/<term_id>/<unit_id>")
@login_required
def lesson_content_unit(grade_id: str, term_id: str, unit_id: str):
    denied = _lesson_content_access_denied(grade_id)
    if denied:
        return denied
    index = load_lesson_content_index(grade_id)
    term = next((t for t in (index.get("terms") or []) if str(t.get("term_id")) == term_id), None)
    unit = next((u for u in ((term or {}).get("units") or []) if str(u.get("unit_id")) == unit_id), None)
    if not term or not unit:
        return render_template("404.html", message="لم يتم العثور على الوحدة أو الـSequence.", alpha_state="try_again"), 404

    # Optional Section navigation layer; existing lesson URLs stay unchanged.
    section_rows = []
    seen_sections = set()
    for row in (unit.get("lessons") or []):
        section = row.get("section") or {}
        section_id = str(section.get("id") or "").strip()
        if not section_id or section_id in seen_sections:
            continue
        seen_sections.add(section_id)
        section_rows.append({
            "id": section_id,
            "order": section.get("order"),
            "title_ar": section.get("title_ar"),
            "title_en": section.get("title_en"),
            "lesson_count": sum(1 for item in (unit.get("lessons") or []) if str(((item.get("section") or {}).get("id") or "")) == section_id),
        })
    section_rows.sort(key=lambda x: (int(x.get("order") or 999), str(x.get("id") or "")))
    active_section_id = str(request.args.get("section") or "").strip()
    if active_section_id and active_section_id not in {section["id"] for section in section_rows}:
        return render_template("404.html", message="لم يتم العثور على القسم المطلوب.", alpha_state="try_again"), 404

    grade_db = ContentGrade.query.filter_by(grade_id=normalize_student_grade(grade_id)).first()
    return render_template(
        "lesson_content_unit.html", index=index, term=term, unit=unit,
        grade_id=normalize_student_grade(grade_id), grade_db_id=grade_db.id if grade_db else None,
        sections=section_rows, active_section_id=active_section_id, alpha_state="guide"
    )


@app.route("/lesson-content/<grade_id>/<term_id>/<unit_id>/<lesson_id>")
def lesson_content_page(grade_id: str, term_id: str, unit_id: str, lesson_id: str):
    payload = load_lesson_content(grade_id, lesson_id)
    imported_lesson = load_imported_lesson(grade_id, lesson_id)
    imported_location = (
        find_imported_lesson_location(grade_id, lesson_id) if imported_lesson else None
    )
    if imported_lesson and not imported_location:
        return render_template(
            "404.html", message="لم يتم العثور على مسار هذا الدرس.", alpha_state="try_again"
        ), 404
    if imported_lesson:
        term, unit, indexed_lesson = imported_location
        if str(term.get("term_id")) != term_id or str(unit.get("unit_id")) != unit_id:
            return render_template(
                "404.html", message="هوية الدرس لا تطابق مسار المنهج.", alpha_state="try_again"
            ), 404
        if payload:
            cur = payload.get("curriculum") or {}
            payload_term = cur.get("term") or {}
            payload_unit = cur.get("sequence_or_unit") or {}
            if (
                str(payload_term.get("id")) != term_id
                or str(payload_unit.get("id")) != unit_id
                or not lesson_content_matches_imported_index(payload, indexed_lesson)
            ):
                payload = None
        if not payload:
            payload = find_lesson_content_for_imported_lesson(
                grade_id, term, unit, indexed_lesson
            )
        if payload:
            payload = align_lesson_content_with_imported_index(
                payload, term, unit, indexed_lesson
            )
        else:
            legacy_lesson = find_db_lesson_for_canonical(
                normalize_student_grade(grade_id),
                {
                    "term": {
                        "id": term_id,
                        "number": term.get("term_number"),
                        "title_ar": term.get("title_ar"),
                        "title_en": term.get("title_en"),
                    },
                    "sequence_or_unit": {
                        "id": unit_id,
                        "order": unit.get("unit_order"),
                        "title_ar": unit.get("title_ar"),
                        "title_en": unit.get("title_en"),
                    },
                    "lesson": {
                        "id": lesson_id,
                        "number": indexed_lesson.get("lesson_number"),
                        "number_in_section": indexed_lesson.get("number_in_section"),
                        "title": imported_lesson.get("title_en"),
                        "title_ar": imported_lesson.get("title_ar"),
                        "canonical_title": imported_lesson.get("title_en"),
                    },
                },
                lesson_id,
            )
            allowed, access_reason = can_access_canonical_lesson(
                grade_id, lesson_id, legacy_lesson
            )
            if not allowed:
                scope = access_scope_for(grade_id) or FOUNDATION_COURSE_ACCESS_ID
                return render_template(
                    "page.html",
                    title="هذا الدرس يحتاج اشتراك مستواه",
                    content=(
                        "مسار الإنجليزية بالمستويات A0-C2 اشتراك مستقل بقيمة 1000 دج، "
                        "ولا يفتح مستويات 3AP-4MS أو العكس."
                        if is_foundation_grade(normalize_student_grade(grade_id))
                        else f"اشتراك مستوى {normalize_student_grade(grade_id)} (1000 دج) يفتح دروس هذا المستوى وأدواته وألعابه فقط، ولا يفتح مسار A0-C2."
                    ),
                    action_url=url_for("educational_access_payment", grade_id=scope),
                    action_label="الاشتراك بـ1000 دج",
                    alpha_state="locked",
                ), 403
            return render_template(
                "lesson_content_imported.html",
                lesson_data=imported_lesson,
                grade_id=normalize_student_grade(grade_id),
                lesson_tool_url=url_for(
                    "lesson_page",
                    grade_id=catalog_grade_id_for(normalize_student_grade(grade_id)) or normalize_student_grade(grade_id),
                    subject_id="english",
                    term_id=term_id,
                    unit_id=unit_id,
                    lesson_id=lesson_id,
                ) if english_game_lesson_exists(grade_id, lesson_id) else None,
                lesson_games_url=url_for("english_games", grade_id=normalize_student_grade(grade_id), lesson_id=lesson_id) if english_game_lesson_exists(grade_id, lesson_id) else None,
                alpha_state="lesson",
            )
    if not payload:
        return render_template("404.html", message="لم يتم العثور على محتوى هذا الدرس.", alpha_state="try_again"), 404
    cur = payload.get("curriculum") or {}
    term = cur.get("term") or {}; unit = cur.get("sequence_or_unit") or {}
    if str(term.get("id")) != term_id or str(unit.get("id")) != unit_id:
        return render_template("404.html", message="هوية الدرس لا تطابق مسار المنهج.", alpha_state="try_again"), 404
    legacy_lesson = find_db_lesson_for_canonical(normalize_student_grade(grade_id), cur, lesson_id)
    allowed, access_reason = can_access_canonical_lesson(grade_id, lesson_id, legacy_lesson)
    if not allowed:
        scope = access_scope_for(grade_id) or FOUNDATION_COURSE_ACCESS_ID
        return render_template(
            "page.html",
            title="هذا الدرس يحتاج اشتراك مستواه",
            content=(
                "مسار الإنجليزية بالمستويات A0-C2 اشتراك مستقل بقيمة 1000 دج، ولا يفتح مستويات 3AP-4MS أو العكس."
                if is_foundation_grade(normalize_student_grade(grade_id))
                else f"اشتراك مستوى {normalize_student_grade(grade_id)} (1000 دج) يفتح دروس هذا المستوى وأدواته وألعابه فقط، ولا يفتح مسار A0-C2."
            ),
            action_url=url_for("educational_access_payment", grade_id=scope),
            action_label="الاشتراك بـ1000 دج",
            alpha_state="locked",
        ), 403
    normalized_grade_id = normalize_student_grade(grade_id)
    tool_url = lesson_content_tool_url(payload, normalized_grade_id)
    games_url = lesson_content_games_url(payload, normalized_grade_id)
    return render_template(
        "lesson_content.html", lesson_content=payload,
        tool_url=tool_url, games_url=games_url,
        tool_artifact_available=bool(lesson_builder_artifact_path(normalized_grade_id, lesson_id, "tool")),
        games_artifact_available=bool(lesson_builder_artifact_path(normalized_grade_id, lesson_id, "games")),
        legacy_lesson=legacy_lesson,
        can_access_premium=legacy_lesson_resource_access(legacy_lesson) if legacy_lesson else False,
        allowed_legacy_file_ids=legacy_allowed_file_ids(legacy_lesson),
        canonical_navigation=True, alpha_state="lesson"
    )


@app.route("/<grade_id>")
def grade_page(grade_id: str):
    grade = get_grade(grade_id)

    if not grade:
        return render_template(
            "404.html",
            message="لم يتم العثور على السنة.",
            alpha_state="try_again"
        ), 404

    canonical_grade = normalize_student_grade(grade_id)
    return render_template(
        "grade.html",
        grade=grade,
        canonical_grade_id=canonical_grade,
        grade_tool_scope=access_scope_for(canonical_grade),
        alpha_state="guide"
    )


@app.route("/<grade_id>/<subject_id>")
def subject_page(grade_id: str, subject_id: str):
    grade = get_grade(grade_id)
    subject = get_subject(grade_id, subject_id)
    terms = get_terms(grade_id, subject_id)

    if not grade or not subject:
        return render_template(
            "404.html",
            message="لم يتم العثور على المادة.",
            alpha_state="try_again"
        ), 404

    return render_template(
        "subject.html",
        grade=grade,
        subject=subject,
        terms=terms,
        alpha_state="guide"
    )

@app.route("/<grade_id>/<subject_id>/<term_id>")
def term_page(grade_id: str, subject_id: str, term_id: str):
    grade = get_grade(grade_id)
    subject = get_subject(grade_id, subject_id)
    term = get_term(grade_id, subject_id, term_id)
    units = load_units_from_term(grade_id, subject_id, term_id)

    if not grade or not subject or not term:
        return render_template(
            "404.html",
            message="لم يتم العثور على الفصل.",
            alpha_state="try_again"
        ), 404

    return render_template(
        "term.html",
        grade=grade,
        subject=subject,
        term=term,
        units=units,
        alpha_state="guide"
    )


@app.route("/<grade_id>/<subject_id>/<term_id>/<unit_id>")
def unit_page(grade_id: str, subject_id: str, term_id: str, unit_id: str):
    grade = get_grade(grade_id)
    subject = get_subject(grade_id, subject_id)
    term = get_term(grade_id, subject_id, term_id)
    unit = find_unit(grade_id, subject_id, term_id, unit_id)

    if not grade or not subject or not term or not unit:
        return render_template(
            "404.html",
            message="لم يتم العثور على الوحدة.",
            alpha_state="try_again"
        ), 404

    return render_template(
        "unit.html",
        grade=grade,
        subject=subject,
        term=term,
        unit=unit,
        alpha_state="guide"
    )


@app.route("/<grade_id>/<subject_id>/<term_id>/<unit_id>/<lesson_id>")
def lesson_page(grade_id: str, subject_id: str, term_id: str, unit_id: str, lesson_id: str):
    grade_access_id = normalize_student_grade(grade_id)
    allowed, reason = resource_access("tool", grade_access_id, grade_access_id, lesson_id=lesson_id)
    if not allowed:
        return resource_locked_page(reason, grade_access_id)
    grade = get_grade(grade_id)
    subject = get_subject(grade_id, subject_id)
    term = get_term(grade_id, subject_id, term_id)
    unit = find_unit(grade_id, subject_id, term_id, unit_id)
    lesson = find_lesson(unit or {}, lesson_id)

    if not grade or not subject or not term or not unit or not lesson:
        return render_template(
            "404.html",
            message="لم يتم العثور على الدرس.",
            alpha_state="try_again"
        ), 404

    tool_scope = access_scope_for(grade_access_id)
    games_url = None
    if tool_scope and english_game_lesson_exists(tool_scope, lesson_id):
        games_url = url_for("english_games", grade_id=tool_scope, lesson_id=lesson_id)
    # Fallback: some canonical lesson ids differ from the catalog id (e.g. u1_l1).
    # Resolve the canonical lesson by title/order so the end-of-lesson links still work.
    canonical_payload = None
    if tool_scope and (not games_url):
        canonical_payload = resolve_lesson_content_for_db_lesson(lesson)
        if canonical_payload:
            games_url = lesson_content_games_url(canonical_payload, tool_scope)
    return render_template(
        "lesson.html",
        grade=grade,
        subject=subject,
        term=term,
        unit=unit,
        lesson=lesson,
        lesson_games_url=games_url,
        grade_tool_scope=tool_scope,
        alpha_state=lesson.get("alpha_state", "lesson"),
    )
@app.route("/quiz/<grade_id>/<subject_id>/<term_id>/<unit_id>/<lesson_id>", methods=["GET", "POST"])
def quiz_page(grade_id: str, subject_id: str, term_id: str, unit_id: str, lesson_id: str):
    grade_access_id = normalize_student_grade(grade_id)
    allowed, reason = resource_access("tool", grade_access_id, grade_access_id, lesson_id=lesson_id)
    if not allowed:
        return resource_locked_page(reason, grade_access_id)
    grade = get_grade(grade_id)
    subject = get_subject(grade_id, subject_id)
    term = get_term(grade_id, subject_id, term_id)
    unit = find_unit(grade_id, subject_id, term_id, unit_id)
    lesson = find_lesson(unit or {}, lesson_id)

    if not grade or not subject or not term or not unit or not lesson:
        return render_template("404.html", message="لم يتم العثور على التمارين.", alpha_state="try_again"), 404

    # Access has already been authorized by resource_access() above.
    # The same authorization must apply to the lesson exercises.

    questions = collect_questions(lesson)

    if request.method == "POST":
        correction = correct_answers(questions, request.form)
        state = "success" if correction["percentage"] >= 70 else "try_again"
        return render_template(
            "result.html",
            grade=grade,
            subject=subject,
            term=term,
            unit=unit,
            lesson=lesson,
            alpha_state=state,
            **correction,
        )

    return render_template(
        "quiz.html",
        grade=grade,
        subject=subject,
        term=term,
        unit=unit,
        lesson=lesson,
        questions=questions,
        alpha_state="quiz",
    )
@app.route("/admin/delete-lesson/<int:lesson_id>", methods=["POST"])
@login_required
def delete_lesson(lesson_id):

    if not admin_required():
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لحذف الدروس مباشرة.",
            alpha_state="try_again"
        ), 403

    lesson = ContentLesson.query.get_or_404(lesson_id)
    unit_id = lesson.unit_id

    try:
        delete_lesson_assets(lesson)
        db.session.delete(lesson)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Lesson deletion/storage cleanup failed")
        return render_template("page.html", title="تعذر حذف الدرس", content="تعذر تنظيف ملفات الدرس من التخزين. لم يتم اعتماد حذف جزئي.", alpha_state="try_again"), 500

    return redirect(url_for("content_unit_lessons", unit_id=unit_id))


@app.route("/teacher/request-delete-lesson/<int:lesson_id>", methods=["POST"])
@login_required
def request_delete_lesson(lesson_id):
    teacher = current_teacher_profile()
    lesson = ContentLesson.query.get_or_404(lesson_id)

    if not teacher or lesson.teacher_id != teacher.id:
        return render_template(
            "404.html",
            message="لا يمكنك طلب حذف درس لا يخصك.",
            alpha_state="try_again"
        ), 403

    existing = ContentDeletionRequest.query.filter_by(
        requester_id=current_user.id,
        lesson_id=lesson.id,
        status="pending"
    ).first()

    if not existing:
        deletion_request = ContentDeletionRequest(
            requester_id=current_user.id,
            lesson_id=lesson.id,
            reason=request.form.get("reason", "").strip(),
            status="pending"
        )
        db.session.add(deletion_request)
        db.session.commit()

    return redirect(url_for("content_unit_lessons", unit_id=lesson.unit_id))


@app.route("/admin/content-deletion-requests")
@login_required
def admin_content_deletion_requests():
    if not admin_required():
        return render_template(
            "404.html",
            message="هذه الصفحة خاصة بالإدارة.",
            alpha_state="try_again"
        ), 403

    requests = ContentDeletionRequest.query.order_by(
        ContentDeletionRequest.created_at.desc()
    ).all()

    return render_template(
        "admin/content_deletion_requests.html",
        requests=requests,
        alpha_state="guide"
    )


@app.route("/admin/content-deletion-request/<int:request_id>/approve", methods=["POST"])
@login_required
def admin_approve_content_deletion_request(request_id):
    if not admin_required():
        return render_template(
            "404.html",
            message="هذه العملية خاصة بالإدارة.",
            alpha_state="try_again"
        ), 403

    item = ContentDeletionRequest.query.get_or_404(request_id)
    if item.status != "pending":
        return redirect(url_for("admin_content_deletion_requests"))

    lesson = item.lesson
    if not lesson:
        item.status = "approved"
        item.admin_note = "تم اعتماد الطلب، لكن الدرس لم يعد موجوداً."
        db.session.commit()
        return redirect(url_for("admin_content_deletion_requests"))

    lesson_title = lesson.title_ar or lesson.title_en or f"درس رقم {lesson.id}"

    try:
        delete_lesson_assets(lesson)
        # Detach the request before deleting the lesson so the audit row can remain.
        item.lesson_id = None
        item.status = "approved"
        item.admin_note = f"تمت الموافقة وحذف الدرس: {lesson_title}"
        db.session.delete(lesson)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Admin approval of lesson deletion failed")
        return render_template(
            "page.html",
            title="تعذر حذف الدرس",
            content="لم يكتمل حذف الدرس أو ملفاته من التخزين. لم يتم اعتماد حذف جزئي.",
            alpha_state="try_again"
        ), 500

    return redirect(url_for("admin_content_deletion_requests"))


@app.route("/admin/content-deletion-request/<int:request_id>/reject", methods=["POST"])
@login_required
def admin_reject_content_deletion_request(request_id):
    if not admin_required():
        return render_template(
            "404.html",
            message="هذه العملية خاصة بالإدارة.",
            alpha_state="try_again"
        ), 403

    item = ContentDeletionRequest.query.get_or_404(request_id)
    if item.status == "pending":
        item.status = "rejected"
        note = request.form.get("admin_note", "").strip()
        item.admin_note = note or "تم رفض طلب حذف الدرس من طرف الإدارة."
        db.session.commit()

    return redirect(url_for("admin_content_deletion_requests"))


def admin_required():
    if not current_user.is_authenticated:
        return False
    return current_user.role == "admin"



def teacher_required():
    if not current_user.is_authenticated or current_user.role != "teacher":
        return None

    teacher = current_user.teacher_profile
    if not teacher or teacher.approval_status != "active" or not teacher.is_approved:
        return None

    return teacher



# ============================================================
# Unified content management permissions and helpers
# ============================================================

FOUNDATION_LEVEL_ORDER = {
    "english_foundation_a0": 0,
    "english_foundation_a1": 1,
    "english_foundation_a2": 2,
    "english_foundation_b1": 3,
    "english_foundation_b2": 4,
    "english_foundation_c1": 5,
    "english_foundation_c2": 6,
}

def current_teacher_profile():
    if not current_user.is_authenticated or current_user.role != "teacher":
        return None
    teacher = current_user.teacher_profile
    if teacher and teacher.approval_status == "active" and teacher.is_approved:
        return teacher
    return None

def can_manage_structure():
    return current_user.is_authenticated and current_user.role == "admin"

def can_add_unit_or_lesson():
    return can_manage_structure() or current_teacher_profile() is not None

def teacher_can_manage_subject_grade(teacher, grade_id, subject_id):
    if not teacher:
        return False
    return (
        str(grade_id or "") in set(teacher_grade_list(teacher))
        and str(subject_id or "") in set(teacher_subject_list(teacher))
    )


def teacher_can_manage_unit(teacher, unit):
    try:
        return teacher_can_manage_subject_grade(
            teacher,
            unit.subject.grade.grade_id,
            unit.subject.subject_id,
        )
    except Exception:
        return False


def teacher_can_manage_term(teacher, term):
    try:
        return teacher_can_manage_subject_grade(
            teacher,
            term.grade_obj.grade_id,
            next((subject.subject_id for subject in term.subjects), ""),
        )
    except Exception:
        return False


def can_edit_content_lesson(lesson):
    if can_manage_structure():
        return True
    teacher = current_teacher_profile()
    return bool(teacher and lesson.teacher_id == teacher.id and teacher_can_manage_unit(teacher, lesson.unit))

def school_grade_order_key(grade):
    grade_id = str(grade.grade_id or "")
    if grade_id.endswith("AP"):
        return (10, int(re.findall(r"\d+", grade_id)[0]), grade.name_ar)
    if grade_id.endswith("MS"):
        return (20, int(re.findall(r"\d+", grade_id)[0]), grade.name_ar)
    if grade_id.endswith("AS") or grade_id.endswith("Sec"):
        return (30, int(re.findall(r"\d+", grade_id)[0]), grade.name_ar)
    return (90, getattr(grade, "grade_order", 99) or 99, grade.name_ar)


def foundation_level_sort_key(grade):
    return FOUNDATION_LEVEL_ORDER.get(grade.grade_id, 99)

def stage_info(stage_key):
    stages = {
        "primary": {
            "title": "المرحلة الابتدائية",
            "description": "اختر السنة المناسبة من التعليم الابتدائي.",
            "prefix": "primary_",
        },
        "middle": {
            "title": "المرحلة المتوسطة",
            "description": "اختر السنة المناسبة من التعليم المتوسط.",
            "prefix": "middle_",
        },
        "secondary": {
            "title": "المرحلة الثانوية",
            "description": "اختر السنة المناسبة من التعليم الثانوي.",
            "prefix": "secondary_",
        },
    }
    return stages.get(stage_key)

def clean_stage_grades(prefix):
    """Return clean, ordered grades/tracks for the unified content page.

    BEM/BAC are exam sections, not standalone registration/navigation levels.
    Foundation levels are handled in their own CEFR page.
    """
    grades = ContentGrade.query.filter(ContentGrade.grade_id.startswith(prefix)).all()
    hidden = {"bem", "bac", "1AS"}
    grades = [
        grade for grade in grades
        if grade.grade_id not in hidden
        and not grade.grade_id.startswith("bac_")
        and not grade.grade_id.startswith("english_foundation_")
    ]
    return sorted(grades, key=school_grade_order_key)

def content_admin_context():
    return {
        "is_admin": can_manage_structure(),
        "can_add_unit_or_lesson": can_add_unit_or_lesson(),
        "active_teacher": current_teacher_profile(),
    }


def ensure_foundation_default_unit(level):
    """Create a hidden term/subject/unit for direct CEFR-level lessons."""
    term = ContentTerm.query.filter_by(grade_id=level.id, stream_id=None, term_id="foundation").first()
    if not term:
        term = ContentTerm(grade_id=level.id, term_id="foundation", name_ar="دروس المستوى", name_en="Level Lessons", term_order=1)
        db.session.add(term)
        db.session.flush()
    subject = ContentSubject.query.filter_by(term_id=term.id, subject_id="english_foundation").first()
    if not subject:
        subject = ContentSubject(term_id=term.id, subject_id="english_foundation", name_ar="الدورة التأسيسية", name_en="English Foundation", subject_order=1)
        db.session.add(subject)
        db.session.flush()
    unit = ContentUnit.query.filter_by(subject_id=subject.id, unit_order=1, title_ar="دروس المستوى").first()
    if not unit:
        unit = ContentUnit(subject_id=subject.id, unit_order=1, title_ar="دروس المستوى", title_en="Level Lessons", description_ar="وحدة تلقائية لتنظيم دروس مستوى CEFR.")
        db.session.add(unit)
        db.session.flush()
    db.session.commit()
    return unit


def student_matching_courses(student):
    if not student:
        return []

    grade = normalize_student_grade(student.grade)

    return Course.query.filter_by(
        grade=grade
    ).order_by(Course.created_at.desc()).all()



@app.route("/admin/teachers")
@login_required
def admin_teachers():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    teachers = TeacherProfile.query.order_by(TeacherProfile.created_at.desc()).all()

    return render_template(
        "admin/teachers.html",
        teachers=teachers,
        alpha_state="guide"
    )


@app.route("/admin/teacher/approve/<int:teacher_id>", methods=["POST"])
@login_required
def approve_teacher(teacher_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    teacher = TeacherProfile.query.get_or_404(teacher_id)
    teacher.approval_status = "active"
    teacher.is_approved = True

    db.session.commit()

    return redirect(url_for("admin_teachers"))


@app.route("/admin/teacher/reject/<int:teacher_id>", methods=["POST"])
@login_required
def reject_teacher(teacher_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    teacher = TeacherProfile.query.get_or_404(teacher_id)
    teacher.approval_status = "rejected"
    teacher.is_approved = False

    db.session.commit()

    return redirect(url_for("admin_teachers"))
@app.route("/teacher/dashboard")
@login_required
def teacher_dashboard():
    if current_user.role != "teacher":
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح لوحة الأستاذ.",
            alpha_state="try_again"
        ), 403

    teacher = current_user.teacher_profile

    if not teacher or teacher.approval_status != "active" or not teacher.is_approved:
        return render_template(
            "page.html",
            title="حسابك قيد المراجعة",
            content="حساب الأستاذ الخاص بك لم يتم قبوله بعد من طرف الإدارة. يمكنك تصفح المحتوى المجاني إلى أن تتم مراجعة ملفك.",
            alpha_state="locked"
        ), 403

    lessons = ContentLesson.query.filter_by(
        teacher_id=teacher.id
    ).order_by(ContentLesson.created_at.desc()).all()

    courses = Course.query.filter_by(
        teacher_id=teacher.id
    ).order_by(Course.created_at.desc()).all()

    meetings = ZoomMeeting.query.filter_by(
        teacher_id=teacher.id
    ).order_by(ZoomMeeting.created_at.desc()).all()

    # A session is current only while its explicit status is active.
    # Ended sessions remain visible to the teacher as history without active links.
    current_meeting_ids = {item.id for item in meetings if item.status == "active"}

    teacher_subjects = [subject_display_name(subject_id) for subject_id in teacher_subject_list(teacher)]
    teacher_grades = [grade_display_name(grade_id) for grade_id in teacher_grade_list(teacher)]

    return render_template(
        "teacher/dashboard.html",
        teacher=teacher,
        lessons=lessons,
        courses=courses,
        meetings=meetings,
        current_meeting_ids=current_meeting_ids,
        teacher_subjects=teacher_subjects,
        teacher_grades=teacher_grades,
        teacher_grade_ids=teacher_grade_list(teacher),
        grade_display_name=grade_display_name,
        subject_display_name=subject_display_name,
        alpha_state="guide"
    )


@app.route("/teacher/course/create", methods=["GET", "POST"])
@login_required
def teacher_create_course():
    teacher = teacher_required()

    if not teacher:
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لإنشاء دورة.",
            alpha_state="try_again"
        ), 403

    allowed_grade_ids = set(teacher_grade_list(teacher))
    allowed_subject_ids = set(teacher_subject_list(teacher))
    grades = [
        grade for grade in ContentGrade.query.order_by(ContentGrade.grade_id.asc()).all()
        if grade.grade_id in allowed_grade_ids
    ]
    subjects = [
        subject for subject in unique_subjects_for_dropdown()
        if subject.subject_id in allowed_subject_ids
    ]

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        grade = request.form.get("grade", "").strip()
        subject = request.form.get("subject", "").strip()
        access_type = request.form.get("access_type", "paid").strip()

        valid_subject_for_grade = next((
            item for item in ContentSubject.query.filter_by(subject_id=subject).all()
            if item.grade and item.grade.grade_id == grade
        ), None)
        if (
            not all([title, grade, subject])
            or grade not in allowed_grade_ids
            or subject not in allowed_subject_ids
            or valid_subject_for_grade is None
        ):
            return render_template(
                "teacher/create_course.html",
                grades=grades,
                subjects=subjects,
                alpha_state="try_again"
            ), 400

        if access_type not in {"free", "paid"}:
            access_type = "paid"

        course = Course(
            teacher_id=teacher.id,
            title=title,
            grade=grade,
            subject=subject,
            access_type=access_type
        )

        db.session.add(course)
        db.session.commit()

        return redirect(url_for("teacher_dashboard"))

    return render_template(
        "teacher/create_course.html",
        grades=grades,
        subjects=subjects,
        alpha_state="guide"
    )


@app.route("/teacher/course/<int:course_id>/delete", methods=["POST"])
@login_required
def teacher_delete_course(course_id):
    teacher = teacher_required()
    course = Course.query.get_or_404(course_id)
    if not teacher or course.teacher_id != teacher.id:
        return render_template("404.html", message="لا يمكنك حذف دورة لا تخصك.", alpha_state="try_again"), 403
    try:
        delete_course_completely(course)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Teacher course deletion failed")
        return render_template("page.html", title="تعذر حذف الدورة", content="لم يكتمل حذف الدورة.", alpha_state="try_again"), 500
    return redirect(url_for("teacher_dashboard"))


@app.route("/teacher/meeting/<int:meeting_id>/delete", methods=["POST"])
@login_required
def teacher_delete_meeting(meeting_id):
    teacher = teacher_required()
    meeting = ZoomMeeting.query.get_or_404(meeting_id)
    if not teacher or meeting.teacher_id != teacher.id:
        return render_template("404.html", message="لا يمكنك حذف حصة لا تخصك.", alpha_state="try_again"), 403
    db.session.delete(meeting)
    db.session.commit()
    return redirect(url_for("teacher_dashboard"))


@app.route("/teacher/meeting/<int:meeting_id>/end", methods=["POST"])
@login_required
def teacher_end_meeting(meeting_id):
    teacher = teacher_required()
    meeting = ZoomMeeting.query.get_or_404(meeting_id)
    if not teacher or meeting.teacher_id != teacher.id:
        return render_template("404.html", message="لا يمكنك إنهاء حصة لا تخصك.", alpha_state="try_again"), 403

    if meeting.status != "ended":
        meeting.status = "ended"
        meeting.ended_at = datetime.utcnow()
        db.session.commit()

    return redirect(url_for("teacher_dashboard"))


@app.route("/admin/course/<int:course_id>/delete", methods=["POST"])
@login_required
def admin_delete_course(course_id):
    if not admin_required():
        return render_template("404.html", message="هذه العملية للمدير فقط.", alpha_state="try_again"), 403
    course = Course.query.get_or_404(course_id)
    try:
        delete_course_completely(course)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Admin course deletion failed")
        return render_template("page.html", title="تعذر حذف الدورة", content="لم يكتمل حذف الدورة.", alpha_state="try_again"), 500
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/meeting/<int:meeting_id>/delete", methods=["POST"])
@login_required
def admin_delete_meeting(meeting_id):
    if not admin_required():
        return render_template("404.html", message="هذه العملية للمدير فقط.", alpha_state="try_again"), 403
    meeting = ZoomMeeting.query.get_or_404(meeting_id)
    db.session.delete(meeting)
    db.session.commit()
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/teacher/google/connect")
@login_required
def teacher_google_connect():
    teacher = teacher_required()
    if not teacher:
        return render_template("404.html", message="هذه الصفحة خاصة بالأساتذة المقبولين.", alpha_state="try_again"), 403

    if not google_configured():
        return render_template(
            "page.html",
            title="إعداد Google غير مكتمل",
            content="تحقق الإدارة من GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET و GOOGLE_REDIRECT_URI في Vercel.",
            alpha_state="try_again",
        ), 503

    authorization_url, state = build_google_authorization_url()
    session["google_oauth_state"] = state
    session["google_oauth_teacher_id"] = teacher.id
    return redirect(authorization_url)


@app.route("/teacher/google/disconnect", methods=["POST"])
@login_required
def teacher_google_disconnect():
    teacher = teacher_required()
    if not teacher:
        return render_template("404.html", message="هذه الصفحة خاصة بالأساتذة المقبولين.", alpha_state="try_again"), 403

    if teacher.google_refresh_token:
        try:
            raw_token = decrypt_refresh_token(teacher.google_refresh_token, app.config["SECRET_KEY"])
            revoke_google_token(raw_token)
        except GoogleMeetError:
            # Local unlink still proceeds even if Google says the token is
            # already invalid. The teacher can reconnect at any time.
            logger.exception("Google token revocation failed; clearing local link")

    teacher.google_refresh_token = None
    teacher.google_connected_at = None
    db.session.commit()
    return redirect(url_for("teacher_dashboard"))


@app.route("/auth/google/callback")
@login_required
def google_oauth_callback():
    teacher = teacher_required()
    if not teacher:
        return render_template("404.html", message="هذه الصفحة خاصة بالأساتذة المقبولين.", alpha_state="try_again"), 403

    expected_state = session.pop("google_oauth_state", None)
    expected_teacher_id = session.pop("google_oauth_teacher_id", None)
    received_state = request.args.get("state")

    if not expected_state or received_state != expected_state or expected_teacher_id != teacher.id:
        return render_template(
            "page.html",
            title="تعذر ربط Google",
            content="تعذر التحقق من جلسة الربط. أعد المحاولة من لوحة الأستاذ.",
            alpha_state="try_again",
        ), 400

    if request.args.get("error"):
        return render_template(
            "page.html",
            title="لم يتم ربط Google",
            content="لم يتم منح TeacherAT الصلاحية المطلوبة. يمكنك إعادة المحاولة من لوحة الأستاذ.",
            alpha_state="try_again",
        ), 400

    code = request.args.get("code", "").strip()
    if not code:
        return render_template("page.html", title="تعذر ربط Google", content="لم يصل رمز التفويض من Google.", alpha_state="try_again"), 400

    try:
        refresh_token = exchange_code_for_refresh_token(code)
        teacher.google_refresh_token = encrypt_refresh_token(refresh_token, app.config["SECRET_KEY"])
        teacher.google_connected_at = datetime.utcnow()
        db.session.commit()
    except GoogleMeetError as exc:
        logger.exception("Google OAuth callback failed")
        return render_template(
            "page.html",
            title="تعذر ربط Google",
            content=str(exc),
            alpha_state="try_again",
        ), 503

    return render_template(
        "page.html",
        title="تم ربط Google بنجاح",
        content="أصبح بإمكانك الآن إنشاء حصص Google Meet من TeacherAT.",
        action_url=url_for("teacher_dashboard"),
        action_label="العودة إلى لوحة الأستاذ",
        alpha_state="success",
    )


@app.route("/teacher/course/<int:course_id>/google-meet/create", methods=["GET", "POST"])
@login_required
def teacher_create_google_meet(course_id):
    teacher = teacher_required()
    if not teacher:
        return render_template("404.html", message="ليست لديك صلاحية لإنشاء حصة Google Meet.", alpha_state="try_again"), 403

    course = Course.query.get_or_404(course_id)
    if course.teacher_id != teacher.id:
        return render_template("404.html", message="هذه الدورة لا تخص حسابك.", alpha_state="try_again"), 403

    if not teacher.google_refresh_token:
        return render_template(
            "page.html",
            title="اربط حساب Google أولاً",
            content="قبل بدء حصة Google Meet، اربط حساب Google الخاص بك مرة واحدة.",
            action_url=url_for("teacher_google_connect"),
            action_label="ربط حساب Google",
            alpha_state="guide",
        )

    if request.method == "POST":
        topic = request.form.get("topic", "").strip() or course.title

        try:
            refresh_token = decrypt_refresh_token(
                teacher.google_refresh_token,
                app.config["SECRET_KEY"],
            )
            meet_data = create_google_meet_space(refresh_token=refresh_token)
        except GoogleMeetError as exc:
            logger.exception("Google Meet instant creation failed")
            return render_template(
                "page.html",
                title="تعذر بدء Google Meet",
                content=f"{exc} أعد ربط حساب Google إذا كانت الصلاحية قديمة.",
                action_url=url_for("teacher_google_connect"),
                action_label="إعادة ربط Google",
                alpha_state="try_again",
            ), 503

        now = datetime.utcnow()
        ZoomMeeting.query.filter_by(
            course_id=course.id,
            teacher_id=teacher.id,
            status="active",
        ).update(
            {ZoomMeeting.status: "ended", ZoomMeeting.ended_at: now},
            synchronize_session=False,
        )

        started_at = now.strftime("%Y-%m-%d %H:%M UTC")
        meeting = ZoomMeeting(
            course_id=course.id,
            teacher_id=teacher.id,
            topic=topic,
            start_time=started_at,
            zoom_join_url=meet_data.get("meet_url"),
            zoom_start_url=meet_data.get("meet_url"),
            zoom_meeting_id=str(meet_data.get("meeting_code", "")),
            provider="google_meet",
            google_event_id=str(meet_data.get("space_name", "")),
            status="active",
            ended_at=None,
        )
        db.session.add(meeting)
        db.session.commit()

        return render_template(
            "page.html",
            title="تم إنشاء الحصة",
            content="تم إنشاء Google Meet بنجاح. يمكنك دخول الحصة الآن، وسيظهر الرابط للتلاميذ المسموح لهم بحضور الحصص المباشرة.",
            action_url=meet_data.get("meet_url"),
            action_label="بدء الحصة الآن",
            alpha_state="success",
        )

    return render_template(
        "teacher/create_google_meet.html",
        course=course,
        alpha_state="guide",
    )


@app.route("/teacher/course/<int:course_id>/zoom/create", methods=["GET", "POST"])
@login_required
def teacher_create_zoom_meeting(course_id):
    # Legacy URL retained so old bookmarks continue to work.
    return redirect(url_for("teacher_create_google_meet", course_id=course_id))


@app.route("/student/tool-subscription")
@login_required
def student_tool_subscription():
    if current_user.role != "student" or not current_user.student_profile:
        return render_template("404.html", message="هذه الصفحة خاصة بالتلاميذ.", alpha_state="try_again"), 403
    student = current_user.student_profile
    if getattr(student, "enrollment_track", "school_year") == "english_levels":
        return redirect(url_for("english_foundation_curriculum"))
    return redirect(url_for("educational_access_payment", grade_id=normalize_student_grade(student.grade)))


@app.route("/student/dashboard")
@login_required
def student_dashboard():
    if current_user.role != "student":
        return render_template(
            "404.html",
            message="ليست لديك صلاحية لفتح لوحة التلميذ.",
            alpha_state="try_again"
        ), 403

    student = current_user.student_profile
    schedule_slots = schedule_slots_for_student(student) if student else []
    student_access_grade = normalize_student_grade(student.grade) if student else None
    courses = student_matching_courses(student)
    foundation_courses = Course.query.filter(Course.grade.in_(foundation_grade_ids())).order_by(Course.created_at.desc()).all()

    visible_courses = list(courses) + [course for course in foundation_courses if course not in courses]
    course_ids = [course.id for course in visible_courses]

    if course_ids:
        active_meetings = ZoomMeeting.query.filter(
            ZoomMeeting.course_id.in_(course_ids),
            ZoomMeeting.status == "active",
        ).order_by(ZoomMeeting.created_at.desc()).all()

        # Keep at most one active session per course in the student dashboard.
        meetings = []
        seen_course_ids = set()
        for item in active_meetings:
            if item.course_id in seen_course_ids:
                continue
            meetings.append(item)
            seen_course_ids.add(item.course_id)
    else:
        meetings = []

    pending_requests = []
    active_requests = []
    if student:
        expire_due_subscriptions()
        pending_requests = SubscriptionRequest.query.filter_by(
            student_id=student.id,
            status="pending"
        ).order_by(SubscriptionRequest.created_at.desc()).all()
        active_requests = SubscriptionRequest.query.filter_by(
            student_id=student.id,
            status="active"
        ).order_by(SubscriptionRequest.expires_at.asc()).all()

    student_access_scope = None
    if student:
        student_access_scope = access_scope_for(
            student.grade,
            enrollment_track=getattr(student, "enrollment_track", "school_year"),
        )
    return render_template(
        "student/dashboard.html",
        student=student,
        schedule_slots=schedule_slots,
        schedule_day_labels=SCHEDULE_DAY_LABELS,
        courses=courses,
        foundation_courses=foundation_courses,
        meetings=meetings,
        pending_requests=pending_requests,
        active_requests=active_requests,
        active_subscription=active_subscription,
        subscription_days_remaining=subscription_days_remaining,
        has_active_content_subscription=has_active_content_subscription,
        has_active_live_subscription=has_active_live_subscription,
        pending_subscription=pending_subscription,
        grade_display_name=grade_display_name,
        subject_display_name=subject_display_name,
        teacher_at_student_grade_code=teacher_at_grade_code(student.grade) if student else None,
        teacher_at_student_release=teacher_at_release_for_grade(student.grade) if student else None,
        educational_access=active_educational_access(current_user, student_access_scope) if student_access_scope else None,
        educational_pending=pending_educational_access(current_user, student_access_scope) if student_access_scope else None,
        alpha_state="guide"
    )




@app.route("/student/teacher/<int:teacher_id>/content-subscription", methods=["GET", "POST"])
@login_required
def student_teacher_content_payment(teacher_id):
    return render_template(
        "page.html", title="اشتراك الدروس مستقل",
        content="دروس السنة الدراسية تُفتح باشتراك مستقل (1000 دج) لمستواك الدراسي. راجع صفحة الدروس لاختيار مستواك.",
        action_url=url_for("lessons_hub"), action_label="صفحة الدروس", alpha_state="locked"
    ), 403


@app.route("/student/course/<int:course_id>/payment/<subscription_type>", methods=["GET", "POST"])
@login_required
def student_course_payment(course_id, subscription_type):
    if subscription_type == "content":
        return render_template("page.html", title="اشتراك الدروس مستقل", content="دروس المستوى الدراسي تُفتح باشتراك مستقل (1000 دج) من صفحة الدروس.", action_url=url_for("lessons_hub"), action_label="صفحة الدروس", alpha_state="locked"), 403
    if current_user.role != "student" or not current_user.student_profile:
        return render_template("404.html", message="هذه الصفحة خاصة بالتلاميذ.", alpha_state="try_again"), 403

    if subscription_type not in ["content", "live"]:
        return render_template("404.html", message="نوع الاشتراك غير صحيح.", alpha_state="try_again"), 404

    student = current_user.student_profile
    course = Course.query.get_or_404(course_id)

    if not is_foundation_grade(course.grade) and not student_can_access_grade(course.grade):
        return render_template("404.html", message="هذه الدورة لا تناسب مستواك الحالي.", alpha_state="locked"), 403

    if subscription_type == "content":
        price = CONTENT_SUBSCRIPTION_PRICE_DZD
        price_label = CONTENT_PRICE_LABEL
        existing_active = active_subscription(student.id, "content", teacher_id=course.teacher_id)
        existing_pending = pending_subscription(student.id, "content", teacher_id=course.teacher_id)
        title = "اشتراك محتوى الأستاذ"
    else:
        price = LIVE_SUBSCRIPTION_PRICE_DZD
        price_label = LIVE_PRICE_LABEL
        existing_active = active_subscription(student.id, "live", course_id=course.id)
        existing_pending = pending_subscription(student.id, "live", course_id=course.id)
        title = "اشتراك الحصص المباشرة Google Meet"

    if existing_active:
        return redirect(url_for("student_dashboard"))

    if existing_pending and request.method == "GET":
        return render_template("payments/already_pending.html", request_item=existing_pending, alpha_state="guide")

    if request.method == "POST":
        payment_note = request.form.get("payment_note", "").strip()
        payment_reference = request.form.get("payment_reference", "").strip()
        proof_file = request.files.get("payment_proof")

        if not validate_payment_upload(proof_file):
            return render_template(
                "payments/payment_form.html",
                course=course,
                subscription_type=subscription_type,
                title=title,
                price=price,
                price_label=price_label,
                error="يرجى رفع وصل دفع حقيقي بصيغة صورة أو PDF أو مستند نصي فقط.",
                alpha_state="try_again"
            )

        original_name = secure_filename(proof_file.filename) or "payment-proof"
        try:
            proof_reference = save_private_upload(
                proof_file,
                "payment_proofs",
                content_type=trusted_payment_content_type(original_name),
            )
        except StorageError as exc:
            logger.exception("Payment proof upload failed: %s", exc)
            return render_template(
                "payments/payment_form.html",
                course=course,
                subscription_type=subscription_type,
                title=title,
                price=price,
                price_label=price_label,
                error="تعذر حفظ وصل الدفع. تحقق من إعداد التخزين ثم أعد المحاولة.",
                alpha_state="try_again"
            ), 503

        if existing_pending:
            existing_pending.payment_note = payment_note
            existing_pending.payment_reference = payment_reference
            existing_pending.payment_proof_path = proof_reference
            existing_pending.payment_proof_original_name = original_name
            existing_pending.price_dzd = price
            existing_pending.status = "pending"
        else:
            request_item = SubscriptionRequest(
                student_id=student.id,
                teacher_id=course.teacher_id,
                course_id=course.id,
                subscription_type=subscription_type,
                status="pending",
                price_dzd=price,
                payment_note=payment_note,
                payment_reference=payment_reference,
                payment_proof_path=proof_reference,
                payment_proof_original_name=original_name,
                payment_method="rip"
            )
            db.session.add(request_item)

        db.session.commit()
        return redirect(url_for("student_dashboard"))

    return render_template(
        "payments/payment_form.html",
        course=course,
        subscription_type=subscription_type,
        title=title,
        price=price,
        price_label=price_label,
        alpha_state="guide"
    )


@app.route("/educational-access/<grade_id>", methods=["GET", "POST"])
@login_required
def educational_access_payment(grade_id):
    grade_id = normalize_student_grade(grade_id)
    course_access = grade_id == FOUNDATION_COURSE_ACCESS_ID
    if grade_id not in FREE_TRIAL_GRADES and not course_access:
        return render_template("404.html", message="هذا المستوى غير متاح للاشتراك.", alpha_state="try_again"), 404
    if current_user.role == "admin":
        return redirect(
            url_for("english_foundation_curriculum") if course_access else url_for("tool")
        )
    if not user_can_subscribe_grade(current_user, grade_id):
        message = (
            "يمكن للأستاذ أو التلميذ الاشتراك في الدورة التأسيسية."
            if course_access
            else "يمكن للتلميذ الاشتراك في مستواه الدراسي فقط."
        )
        return render_template("404.html", message=message, alpha_state="locked"), 403
    existing_active = active_educational_access(current_user, grade_id)
    if existing_active:
        if course_access:
            return render_template(
                "page.html",
                title="اشتراك A0-C2 مفعل",
                content="مسار الإنجليزية بالمستويات A0-C2 مفتوح في حسابك.",
                action_url=url_for("english_foundation_curriculum"),
                action_label="فتح مسار A0-C2",
                alpha_state="success",
            )
        return render_template(
            "page.html",
            title="اشتراكك مفعل",
            content=f"دروس وأدوات وألعاب مستوى {grade_id} مفتوحة في حسابك.",
            action_url=url_for("lesson_content_grade", grade_id=grade_id),
            action_label="فتح دروس المستوى",
            alpha_state="success",
        )
    existing_pending = pending_educational_access(current_user, grade_id)
    if request.method == "POST":
        payment_note = request.form.get("payment_note", "").strip()
        payment_reference = request.form.get("payment_reference", "").strip()
        proof_file = request.files.get("payment_proof")
        if not validate_payment_upload(proof_file):
            return render_template("payments/educational_access_payment.html", grade_id=grade_id, course_access=course_access, price=CONTENT_SUBSCRIPTION_PRICE_DZD, error="يرجى رفع وصل دفع حقيقي بصيغة صورة أو PDF أو مستند نصي فقط.", alpha_state="try_again")
        original_name = secure_filename(proof_file.filename) or "payment-proof"
        try:
            proof_reference = save_private_upload(proof_file, "payment_proofs", content_type=trusted_payment_content_type(original_name))
        except StorageError as exc:
            logger.exception("Educational access payment proof upload failed: %s", exc)
            return render_template("payments/educational_access_payment.html", grade_id=grade_id, course_access=course_access, price=CONTENT_SUBSCRIPTION_PRICE_DZD, error="تعذر حفظ وصل الدفع. تحقق من إعداد التخزين ثم أعد المحاولة.", alpha_state="try_again"), 503
        req = existing_pending or EducationalAccessRequest(user_id=current_user.id, grade_id=grade_id)
        req.status = "pending"; req.price_dzd = CONTENT_SUBSCRIPTION_PRICE_DZD
        req.payment_note = payment_note; req.payment_reference = payment_reference
        req.payment_proof_path = proof_reference; req.payment_proof_original_name = original_name; req.payment_method = "rip"
        if not existing_pending:
            db.session.add(req)
        db.session.commit()
        content = (
            "ستراجع الإدارة وصل الدفع. بعد الموافقة يُفتح مسار الإنجليزية بالمستويات A0-C2 لمدة 31 يومًا، وهو لا يفتح مستويات 3AP-4MS."
            if course_access
            else f"ستراجع الإدارة وصل الدفع. بعد الموافقة تُفتح دروس وأدوات وألعاب مستوى {grade_id} لمدة 31 يومًا، دون مسار A0-C2."
        )
        return render_template("page.html", title="تم إرسال طلب الاشتراك", content=content, action_url=url_for("home"), action_label="العودة إلى الرئيسية", alpha_state="success")
    return render_template("payments/educational_access_payment.html", grade_id=grade_id, course_access=course_access, price=CONTENT_SUBSCRIPTION_PRICE_DZD, pending=existing_pending, alpha_state="guide")


@app.route("/admin/educational-payment-proof/<int:request_id>")
@login_required
def admin_educational_payment_proof(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذا الملف.", alpha_state="try_again"), 403
    req = EducationalAccessRequest.query.get_or_404(request_id)
    if not req.payment_proof_path:
        return render_template("404.html", message="لا يوجد وصل دفع لهذا الطلب.", alpha_state="try_again"), 404
    try:
        body, content_type, filename = read_private_reference(req.payment_proof_path)
    except FileNotFoundError:
        return render_template("404.html", message="لم يتم العثور على ملف الوصل.", alpha_state="try_again"), 404
    except StorageError:
        logger.exception("Educational payment proof read failed")
        return render_template("404.html", message="تعذر قراءة ملف الوصل من التخزين.", alpha_state="try_again"), 503
    safe_name = req.payment_proof_original_name or filename
    response = send_file(BytesIO(body), mimetype=trusted_payment_content_type(safe_name), download_name=safe_name, as_attachment=True, max_age=0)
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    return response


@app.route("/admin/educational-subscription/<int:request_id>/approve", methods=["POST"])
@login_required
def approve_educational_access(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية.", alpha_state="try_again"), 403
    req = EducationalAccessRequest.query.get_or_404(request_id)
    # Normalize to one canonical scope before activating so an old or malformed
    # scope can never grant a different one (e.g. a school year opening A0-C2).
    scope = access_scope_for(req.grade_id)
    if req.status == "pending" and scope:
        req.grade_id = scope
        req.status = "active"; req.starts_at = datetime.utcnow(); req.expires_at = req.starts_at + timedelta(days=SUBSCRIPTION_DURATION_DAYS); db.session.commit()
    return redirect(url_for("admin_subscriptions"))


@app.route("/admin/educational-subscription/<int:request_id>/reject", methods=["POST"])
@login_required
def reject_educational_access(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية.", alpha_state="try_again"), 403
    req = EducationalAccessRequest.query.get_or_404(request_id)
    if req.status == "pending":
        req.status = "rejected"; db.session.commit()
    return redirect(url_for("admin_subscriptions"))


@app.route("/admin/educational-subscription/<int:request_id>/cancel", methods=["POST"])
@login_required
def cancel_educational_access(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية.", alpha_state="try_again"), 403
    req = EducationalAccessRequest.query.get_or_404(request_id)
    if req.status == "active":
        req.status = "cancelled"; req.expires_at = datetime.utcnow(); db.session.commit()
    return redirect(url_for("admin_subscriptions"))


@app.route("/admin/payment-proof/<int:request_id>")
@login_required
def admin_payment_proof(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذا الملف.", alpha_state="try_again"), 403

    request_item = SubscriptionRequest.query.get_or_404(request_id)

    if not request_item.payment_proof_path:
        return render_template("404.html", message="لا يوجد وصل دفع لهذا الطلب.", alpha_state="try_again"), 404

    try:
        body, content_type, filename = read_private_reference(request_item.payment_proof_path)
    except FileNotFoundError:
        return render_template("404.html", message="لم يتم العثور على ملف الوصل.", alpha_state="try_again"), 404
    except StorageError:
        logger.exception("Payment proof read failed")
        return render_template("404.html", message="تعذر قراءة ملف الوصل من التخزين.", alpha_state="try_again"), 503

    safe_name = request_item.payment_proof_original_name or filename
    safe_mime = trusted_payment_content_type(safe_name)
    response = send_file(
        BytesIO(body),
        mimetype=safe_mime,
        download_name=safe_name,
        as_attachment=True,
        max_age=0,
    )
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/admin/subscriptions")
@login_required
def admin_subscriptions():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    expire_due_subscriptions()
    requests = SubscriptionRequest.query.order_by(SubscriptionRequest.created_at.desc()).all()
    educational_requests = EducationalAccessRequest.query.order_by(EducationalAccessRequest.created_at.desc()).all()

    return render_template(
        "admin/subscriptions.html", requests=requests, educational_requests=educational_requests,
        subscription_days_remaining=subscription_days_remaining, alpha_state="guide"
    )


@app.route("/admin/subscription/<int:request_id>/approve", methods=["POST"])
@login_required
def approve_subscription_request(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    request_item = SubscriptionRequest.query.get_or_404(request_id)
    if request_item.status != "pending":
        return redirect(url_for("admin_subscriptions"))
    request_item.status = "active"
    request_item.starts_at = datetime.utcnow()
    request_item.expires_at = request_item.starts_at + timedelta(days=SUBSCRIPTION_DURATION_DAYS)

    if request_item.subscription_type == "live" and request_item.course_id:
        existing = Enrollment.query.filter_by(
            student_id=request_item.student_id,
            course_id=request_item.course_id
        ).first()

        if not existing:
            db.session.add(Enrollment(
                student_id=request_item.student_id,
                course_id=request_item.course_id
            ))

    db.session.commit()

    return redirect(url_for("admin_subscriptions"))


@app.route("/admin/subscription/<int:request_id>/reject", methods=["POST"])
@login_required
def reject_subscription_request(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    request_item = SubscriptionRequest.query.get_or_404(request_id)
    if request_item.status != "pending":
        return redirect(url_for("admin_subscriptions"))
    request_item.status = "rejected"

    db.session.commit()

    return redirect(url_for("admin_subscriptions"))


@app.route("/admin/subscription/<int:request_id>/cancel", methods=["POST"])
@login_required
def cancel_subscription_request(request_id):
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403

    request_item = SubscriptionRequest.query.get_or_404(request_id)
    if request_item.status == "active":
        request_item.status = "cancelled"
        request_item.expires_at = datetime.utcnow()
        db.session.commit()

    return redirect(url_for("admin_subscriptions"))


@app.route("/english-foundation")
@login_required
def english_foundation():
    return redirect(url_for("content_foundation_levels"))


@app.route("/english-foundation/curriculum")
@login_required
def english_foundation_curriculum():
    if current_user.role != "admin" and not active_educational_access(
        current_user,
        FOUNDATION_COURSE_ACCESS_ID,
    ):
        return render_template(
            "page.html",
            title="الدورة التأسيسية تحتاج اشتراكًا",
            content="افتح دورة اللغة الإنجليزية التفاعلية من A0 إلى C2 باشتراك قيمته 1000 دج لمدة 31 يومًا.",
            action_url=url_for(
                "educational_access_payment",
                grade_id=FOUNDATION_COURSE_ACCESS_ID,
            ),
            action_label="الاشتراك في الدورة بـ1000 دج شهريًا",
            alpha_state="locked",
        ), 403

    curriculum_path = (
        Path(app.root_path) / "data" / "english_foundation" / "teacherat_a0_c2.html"
    )
    if not curriculum_path.is_file():
        abort(404)
    response = send_file(curriculum_path, mimetype="text/html", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/english-foundation/placement-test")
@login_required
def english_placement_test():
    return render_template(
        "foundation/placement_test.html",
        alpha_state="quiz"
    )



@app.route("/admin/payments")
@login_required
def admin_payments():
    if not admin_required():
        return render_template("404.html", message="ليست لديك صلاحية لفتح هذه الصفحة.", alpha_state="try_again"), 403
    expire_due_subscriptions(); expire_due_educational_access()
    legacy = SubscriptionRequest.query.order_by(SubscriptionRequest.created_at.desc()).all()
    educational = EducationalAccessRequest.query.order_by(EducationalAccessRequest.created_at.desc()).all()
    all_rows = list(legacy) + list(educational)
    active_count = sum(1 for r in all_rows if r.status == "active")
    pending_count = sum(1 for r in all_rows if r.status == "pending")
    rejected_count = sum(1 for r in all_rows if r.status == "rejected")
    expired_count = sum(1 for r in all_rows if r.status == "expired")
    cancelled_count = sum(1 for r in all_rows if r.status == "cancelled")
    total_revenue = sum((r.price_dzd or 0) for r in all_rows if r.status in {"active", "expired", "cancelled"})
    return render_template("admin/payments.html", requests=legacy, educational_requests=educational, active_count=active_count, pending_count=pending_count, rejected_count=rejected_count, expired_count=expired_count, cancelled_count=cancelled_count, total_revenue=total_revenue, alpha_state="guide")


@app.route("/privacy-policy")
def privacy_policy():
    return render_template("legal/privacy_policy.html", alpha_state="guide")


@app.route("/terms-of-service")
def terms_of_service():
    return render_template("legal/terms_of_service.html", alpha_state="guide")


@app.route("/payment-terms")
def payment_terms():
    return render_template("legal/payment_terms.html", alpha_state="guide")


@app.errorhandler(400)
def bad_request(error):
    message = getattr(error, "description", None) or "الطلب غير صالح. أعد تحميل الصفحة وحاول مرة أخرى."
    return render_template("404.html", message=message, alpha_state="try_again"), 400


@app.errorhandler(413)
def upload_too_large(_error):
    return render_template(
        "404.html",
        message=payment_upload_limit_message(),
        alpha_state="try_again",
    ), 413


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html", message="الصفحة غير موجودة.", alpha_state="try_again"), 404


if __name__ == "__main__":
    # Local development convenience only. Production database initialization
    # is done explicitly with init_db.py / migrate_sqlite_to_postgres.py.
    with app.app_context():
        db.create_all()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
