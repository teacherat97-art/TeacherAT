from app import app
from models import db, ContentGrade, ContentSubject, ContentTerm, ContentUnit

LEVELS = [
    ("english_foundation_a0", "الدورة التأسيسية الإنجليزية - A0", "English Foundation - A0"),
    ("english_foundation_a1", "الدورة التأسيسية الإنجليزية - A1", "English Foundation - A1"),
    ("english_foundation_a2", "الدورة التأسيسية الإنجليزية - A2", "English Foundation - A2"),
    ("english_foundation_b1", "الدورة التأسيسية الإنجليزية - B1", "English Foundation - B1"),
    ("english_foundation_b2", "الدورة التأسيسية الإنجليزية - B2", "English Foundation - B2"),
    ("english_foundation_c1", "الدورة التأسيسية الإنجليزية - C1", "English Foundation - C1"),
    ("english_foundation_c2", "الدورة التأسيسية الإنجليزية - C2", "English Foundation - C2"),
]

with app.app_context():
    db.create_all()

    for grade_id, name_ar, name_en in LEVELS:
        grade = ContentGrade.query.filter_by(grade_id=grade_id).first()
        if not grade:
            grade = ContentGrade(
                grade_id=grade_id,
                name_ar=name_ar,
                name_en=name_en
            )
            db.session.add(grade)
            db.session.commit()

        subject = ContentSubject.query.filter_by(
            grade_id=grade.id,
            subject_id="english"
        ).first()

        if not subject:
            subject = ContentSubject(
                grade_id=grade.id,
                subject_id="english",
                name_ar="اللغة الإنجليزية",
                name_en="English"
            )
            db.session.add(subject)
            db.session.commit()

        term = ContentTerm.query.filter_by(
            subject_id=subject.id,
            term_id="foundation"
        ).first()

        if not term:
            term = ContentTerm(
                subject_id=subject.id,
                term_id="foundation",
                name_ar="المستوى الكامل",
                name_en="Full Level"
            )
            db.session.add(term)
            db.session.commit()

        unit = ContentUnit.query.filter_by(
            term_id=term.id,
            title_en="Foundation Course"
        ).first()

        if not unit:
            unit = ContentUnit(
                term_id=term.id,
                unit_order=1,
                title_ar="برنامج المستوى",
                title_en="Foundation Course",
                description_ar="وحدات ودروس هذا المستوى ستضاف لاحقاً."
            )
            db.session.add(unit)
            db.session.commit()

    print("Subscription tables and English Foundation levels are ready.")
