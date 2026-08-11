from __future__ import annotations

from sqlalchemy import inspect, text

from app import app
from models import (
    db, ContentGrade, ContentStream, ContentTerm, ContentSubject,
    ContentUnit, ContentLesson, LessonFile,
)

LEGACY_TABLES = [
    "content_subject", "content_term", "content_unit", "content_lesson",
    "lesson_file", "content_deletion_request",
]


def _columns(conn, table):
    return {row[1] for row in conn.execute(text(f"PRAGMA table_info('{table}')"))} if conn.dialect.name == "sqlite" else {
        row[0] for row in conn.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = :table
        """), {"table": table})
    }


def _add_column(conn, table, ddl):
    name = ddl.split()[0]
    if name not in _columns(conn, table):
        conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {ddl}'))


def _rename_legacy_tables(conn):
    tables = set(inspect(conn).get_table_names())
    # Only rename the old hierarchy. New content_subject has term_id rather than grade_id.
    if "content_subject" in tables and "legacy_content_subject" not in tables:
        cols = _columns(conn, "content_subject")
        if "grade_id" in cols and "term_id" not in cols:
            # Rename child-first to avoid collisions while preserving all old data.
            for table in reversed(LEGACY_TABLES):
                if table in tables and f"legacy_{table}" not in tables:
                    conn.execute(text(f'ALTER TABLE "{table}" RENAME TO "legacy_{table}"'))
                    tables.remove(table)
                    tables.add(f"legacy_{table}")


def _canonicalize_grades():
    aliases = {
        "1Sec": "1AS", "2Sec": "2AS", "3Sec": "3AS",
        "primary_1": "1AP", "primary_2": "2AP", "primary_3": "3AP", "primary_4": "4AP", "primary_5": "5AP",
        "middle_1": "1MS", "middle_2": "2MS", "middle_3": "3MS", "middle_4": "4MS",
    }
    stage = {}
    for i in range(1, 6): stage[f"{i}AP"] = ("primary", i)
    for i in range(1, 5): stage[f"{i}MS"] = ("middle", i)
    for i in range(1, 4): stage[f"{i}AS"] = ("secondary", i)

    for grade in ContentGrade.query.all():
        target = aliases.get(grade.grade_id)
        if target and not ContentGrade.query.filter_by(grade_id=target).first():
            grade.grade_id = target
        key = aliases.get(grade.grade_id, grade.grade_id)
        if key in stage:
            grade.stage_key, grade.grade_order = stage[key]
            grade.bem_preparation = key == "4MS"
            grade.bac_preparation = key == "3AS"
        elif str(grade.grade_id).startswith("english_foundation_"):
            grade.stage_key = "foundation"
    db.session.commit()


def _copy_legacy_content():
    engine = db.engine
    tables = set(inspect(engine).get_table_names())
    if "legacy_content_subject" not in tables:
        return
    # If the new hierarchy already has subjects, assume migration already happened.
    if ContentSubject.query.first():
        return

    with engine.connect() as conn:
        old_subjects = conn.execute(text("SELECT * FROM legacy_content_subject ORDER BY id")).mappings().all()
        old_terms = conn.execute(text("SELECT * FROM legacy_content_term ORDER BY id")).mappings().all()
        old_units = conn.execute(text("SELECT * FROM legacy_content_unit ORDER BY id")).mappings().all()
        old_lessons = conn.execute(text("SELECT * FROM legacy_content_lesson ORDER BY id")).mappings().all()
        old_files = conn.execute(text("SELECT * FROM legacy_lesson_file ORDER BY id")).mappings().all() if "legacy_lesson_file" in tables else []

    terms_by_subject = {}
    for row in old_terms: terms_by_subject.setdefault(row["subject_id"], []).append(row)
    units_by_term = {}
    for row in old_units: units_by_term.setdefault(row["term_id"], []).append(row)
    lessons_by_unit = {}
    for row in old_lessons: lessons_by_unit.setdefault(row["unit_id"], []).append(row)
    files_by_lesson = {}
    for row in old_files: files_by_lesson.setdefault(row["lesson_id"], []).append(row)

    for old_subject in old_subjects:
        grade = db.session.get(ContentGrade, old_subject["grade_id"])
        if not grade:
            continue
        for old_term in terms_by_subject.get(old_subject["id"], []):
            term = ContentTerm.query.filter_by(grade_id=grade.id, stream_id=None, term_id=old_term["term_id"]).first()
            if not term:
                order = {"term1": 1, "term2": 2, "term3": 3}.get(old_term["term_id"], 90)
                term = ContentTerm(grade_id=grade.id, term_id=old_term["term_id"], name_ar=old_term["name_ar"], name_en=old_term.get("name_en"), term_order=order)
                db.session.add(term); db.session.flush()
            subject = ContentSubject.query.filter_by(term_id=term.id, subject_id=old_subject["subject_id"]).first()
            if not subject:
                subject = ContentSubject(term_id=term.id, subject_id=old_subject["subject_id"], name_ar=old_subject["name_ar"], name_en=old_subject.get("name_en"), subject_order=1)
                db.session.add(subject); db.session.flush()
            for old_unit in units_by_term.get(old_term["id"], []):
                unit = ContentUnit(subject_id=subject.id, unit_order=old_unit.get("unit_order") or 1, title_ar=old_unit["title_ar"], title_en=old_unit.get("title_en"), description_ar=old_unit.get("description_ar"))
                db.session.add(unit); db.session.flush()
                for old_lesson in lessons_by_unit.get(old_unit["id"], []):
                    lesson = ContentLesson(
                        unit_id=unit.id, teacher_id=old_lesson.get("teacher_id"), lesson_order=old_lesson.get("lesson_order") or 1,
                        title_ar=old_lesson["title_ar"], title_en=old_lesson.get("title_en"), short_description=old_lesson.get("short_description"),
                        lesson_text=old_lesson.get("lesson_text"), access_type=old_lesson.get("access_type") or "premium",
                        publish_status=old_lesson.get("publish_status") or "published",
                    )
                    db.session.add(lesson); db.session.flush()
                    for old_file in files_by_lesson.get(old_lesson["id"], []):
                        db.session.add(LessonFile(lesson_id=lesson.id, file_type=old_file["file_type"], title=old_file["title"], file_path=old_file["file_path"], access_type=old_file.get("access_type") or "premium"))
    db.session.commit()


def migrate():
    with app.app_context():
        with db.engine.begin() as conn:
            # Preserve grade/user tables; only extend them.
            _add_column(conn, "content_grade", "stage_key VARCHAR(30)")
            _add_column(conn, "content_grade", "grade_order INTEGER NOT NULL DEFAULT 1")
            bool_type = "BOOLEAN" if conn.dialect.name != "sqlite" else "BOOLEAN"
            _add_column(conn, "content_grade", f"bem_preparation {bool_type} NOT NULL DEFAULT FALSE")
            _add_column(conn, "content_grade", f"bac_preparation {bool_type} NOT NULL DEFAULT FALSE")
            _add_column(conn, "student_profile", "stream_id VARCHAR(100)")
            _rename_legacy_tables(conn)
        db.create_all()
        _canonicalize_grades()
        _copy_legacy_content()
        print("TeacherAT content hierarchy migration completed successfully.")


if __name__ == "__main__":
    migrate()
