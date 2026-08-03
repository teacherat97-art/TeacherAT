from app import app
from models import db, ContentGrade, ContentSubject, ContentTerm, ContentUnit

with app.app_context():
    grade = ContentGrade.query.filter_by(grade_id="grade3").first()

    if not grade:
        grade = ContentGrade(
            grade_id="grade3",
            name_ar="السنة الثالثة ابتدائي",
            name_en="Grade 3 Primary"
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

    terms_data = [
        ("term1", "الفصل الأول", "Term 1"),
        ("term2", "الفصل الثاني", "Term 2"),
        ("term3", "الفصل الثالث", "Term 3"),
    ]

    for term_id, name_ar, name_en in terms_data:
        term = ContentTerm.query.filter_by(
            subject_id=subject.id,
            term_id=term_id
        ).first()

        if not term:
            term = ContentTerm(
                subject_id=subject.id,
                term_id=term_id,
                name_ar=name_ar,
                name_en=name_en
            )
            db.session.add(term)
            db.session.commit()

    units_data = [
        ("term1", 1, "الوحدة الأولى: أنا وعائلتي وأصدقائي", "Unit 1: Me, My Family and My Friends"),
        ("term1", 2, "الوحدة الثانية", "Unit 2"),
        ("term2", 3, "الوحدة الثالثة", "Unit 3"),
        ("term2", 4, "الوحدة الرابعة", "Unit 4"),
        ("term3", 5, "الوحدة الخامسة", "Unit 5"),
        ("term3", 6, "الوحدة السادسة", "Unit 6"),
    ]

    for term_id, unit_order, title_ar, title_en in units_data:
        term = ContentTerm.query.filter_by(
            subject_id=subject.id,
            term_id=term_id
        ).first()

        exists = ContentUnit.query.filter_by(
            term_id=term.id,
            unit_order=unit_order
        ).first()

        if not exists:
            unit = ContentUnit(
                term_id=term.id,
                unit_order=unit_order,
                title_ar=title_ar,
                title_en=title_en,
                description_ar=""
            )
            db.session.add(unit)

    db.session.commit()

    print("Content seed completed successfully.")