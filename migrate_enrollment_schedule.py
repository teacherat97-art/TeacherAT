"""Apply the enrollment-track columns, schedule slots and student bindings.

Usage:
    python migrate_enrollment_schedule.py

Runs the same idempotent upgrade the application performs at startup, so it is
safe to execute repeatedly against SQLite or PostgreSQL (Supabase / Vercel).
"""

import app as teacherat
from models import db, ScheduleSlot

with teacherat.app.app_context():
    db.create_all()
    teacherat.ensure_enrollment_schedule_schema(db.engine)
    teacherat.ensure_schedule_slot_schema(db.engine)
    teacherat.seed_default_schedule_slots(db.engine)

    linked = teacherat.link_individual_slots_to_students()

    total = ScheduleSlot.query.count()
    group_count = ScheduleSlot.query.filter_by(lesson_type="group").count()
    individual_count = ScheduleSlot.query.filter_by(lesson_type="individual").count()
    bound_count = ScheduleSlot.query.filter(
        ScheduleSlot.student_profile_id.isnot(None)
    ).count()
    print(
        "TeacherAT schedule is ready: "
        f"{total} slots ({group_count} group / {individual_count} individual), "
        f"{bound_count} bound to a student record (linked in this run: {linked})."
    )
