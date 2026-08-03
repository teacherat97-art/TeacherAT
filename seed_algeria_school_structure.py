from app import app
from models import (
    db, ContentGrade, ContentSubject, ContentTerm, ContentUnit,
    ContentLesson, LessonFile, ContentDeletionRequest
)

NORMAL_TERMS = [
    ("term1", "الفصل الأول", "Term 1"),
    ("term2", "الفصل الثاني", "Term 2"),
    ("term3", "الفصل الثالث", "Term 3"),
]

FOUNDATION_LEVELS = [
    ("english_foundation_a0", "A0 - البداية من الصفر", "Foundation A0"),
    ("english_foundation_a1", "A1 - المستوى الأول", "Foundation A1"),
    ("english_foundation_a2", "A2 - المستوى الثاني", "Foundation A2"),
    ("english_foundation_b1", "B1 - المستوى المتوسط", "Foundation B1"),
    ("english_foundation_b2", "B2 - المستوى فوق المتوسط", "Foundation B2"),
    ("english_foundation_c1", "C1 - المستوى المتقدم", "Foundation C1"),
    ("english_foundation_c2", "C2 - الإتقان", "Foundation C2"),
]

PRIMARY_1_2_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("science_technology", "التربية العلمية والتكنولوجية", "Science and Technology"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("civic", "التربية المدنية", "Civic Education"),
]

PRIMARY_3_5_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("english", "اللغة الإنجليزية", "English"),
    ("french", "اللغة الفرنسية", "French"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("civic", "التربية المدنية", "Civic Education"),
    ("science_technology", "العلوم والتكنولوجيا", "Science and Technology"),
]

MIDDLE_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("english", "اللغة الإنجليزية", "English"),
    ("french", "اللغة الفرنسية", "French"),
    ("physics_technology", "العلوم الفيزيائية والتكنولوجية", "Physics and Technology"),
    ("natural_science", "علوم الطبيعة والحياة", "Natural and Life Sciences"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("civic", "التربية المدنية", "Civic Education"),
    ("amazigh", "الأمازيغية", "Amazigh"),
]

SECONDARY_1_SCIENCE_TECH = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("physics", "العلوم الفيزيائية", "Physics"),
    ("natural_science", "علوم الطبيعة والحياة", "Natural and Life Sciences"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("informatics", "الإعلام الآلي", "Computer Science"),
]

SECONDARY_1_LETTERS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("philosophy", "الفلسفة", "Philosophy"),
    ("amazigh", "الأمازيغية", "Amazigh"),
]

SCIENCE_TRACK_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("physics", "العلوم الفيزيائية", "Physics"),
    ("natural_science", "علوم الطبيعة والحياة", "Natural and Life Sciences"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("philosophy", "الفلسفة", "Philosophy"),
]

MATH_TRACK_SUBJECTS = SCIENCE_TRACK_SUBJECTS

TECHNICAL_MATH_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("physics", "العلوم الفيزيائية", "Physics"),
    ("mechanical_engineering", "هندسة ميكانيكية", "Mechanical Engineering"),
    ("electrical_engineering", "هندسة كهربائية", "Electrical Engineering"),
    ("civil_engineering", "هندسة مدنية", "Civil Engineering"),
    ("process_engineering", "هندسة الطرائق", "Process Engineering"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("philosophy", "الفلسفة", "Philosophy"),
]

MANAGEMENT_ECONOMY_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("math", "الرياضيات", "Mathematics"),
    ("economics_management", "الاقتصاد والمناجمنت", "Economics and Management"),
    ("accounting_finance", "التسيير المحاسبي والمالي", "Accounting and Finance"),
    ("law", "القانون", "Law"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
    ("philosophy", "الفلسفة", "Philosophy"),
]

LETTERS_PHILOSOPHY_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("philosophy", "الفلسفة", "Philosophy"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("math", "الرياضيات", "Mathematics"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
]

FOREIGN_LANGUAGES_SUBJECTS = [
    ("arabic", "اللغة العربية", "Arabic"),
    ("philosophy", "الفلسفة", "Philosophy"),
    ("history_geography", "التاريخ والجغرافيا", "History and Geography"),
    ("french", "اللغة الفرنسية", "French"),
    ("english", "اللغة الإنجليزية", "English"),
    ("third_foreign_language", "لغة أجنبية ثالثة", "Third Foreign Language"),
    ("math", "الرياضيات", "Mathematics"),
    ("islamic", "التربية الإسلامية", "Islamic Education"),
]


def wipe_content_structure():
    """Reset only educational content tables to remove duplicate terms/subjects.

    Run this before launch or when rebuilding the official Algerian structure.
    """
    db.session.query(LessonFile).delete()
    db.session.query(ContentDeletionRequest).delete()
    db.session.query(ContentLesson).delete()
    db.session.query(ContentUnit).delete()
    db.session.query(ContentTerm).delete()
    db.session.query(ContentSubject).delete()
    db.session.query(ContentGrade).delete()
    db.session.commit()


def create_grade(grade_id, name_ar, name_en):
    grade = ContentGrade(grade_id=grade_id, name_ar=name_ar, name_en=name_en)
    db.session.add(grade)
    db.session.flush()
    return grade


def create_subject(grade, subject_id, name_ar, name_en):
    subject = ContentSubject(grade_id=grade.id, subject_id=subject_id, name_ar=name_ar, name_en=name_en)
    db.session.add(subject)
    db.session.flush()
    return subject


def create_terms(subject):
    for term_id, name_ar, name_en in NORMAL_TERMS:
        db.session.add(ContentTerm(subject_id=subject.id, term_id=term_id, name_ar=name_ar, name_en=name_en))


def seed_grade_with_subjects(grade_id, name_ar, name_en, subjects):
    grade = create_grade(grade_id, name_ar, name_en)
    for subject_id, subject_ar, subject_en in subjects:
        subject = create_subject(grade, subject_id, subject_ar, subject_en)
        create_terms(subject)
    return grade


def seed_foundation_level(grade_id, name_ar, name_en):
    level = create_grade(grade_id, name_ar, name_en)
    subject = create_subject(level, "english_foundation", "دروس المستوى", "Level Lessons")
    term = ContentTerm(subject_id=subject.id, term_id="foundation", name_ar="دروس المستوى", name_en="Level Lessons")
    db.session.add(term)
    db.session.flush()
    db.session.add(ContentUnit(term_id=term.id, unit_order=1, title_ar="دروس المستوى", title_en="Level Lessons", description_ar="وحدة تلقائية لتنظيم دروس مستوى CEFR."))
    return level


with app.app_context():
    wipe_content_structure()

    for item in FOUNDATION_LEVELS:
        seed_foundation_level(*item)

    seed_grade_with_subjects("primary_1", "السنة الأولى ابتدائي", "Primary Year 1", PRIMARY_1_2_SUBJECTS)
    seed_grade_with_subjects("primary_2", "السنة الثانية ابتدائي", "Primary Year 2", PRIMARY_1_2_SUBJECTS)
    seed_grade_with_subjects("primary_3", "السنة الثالثة ابتدائي", "Primary Year 3", PRIMARY_3_5_SUBJECTS)
    seed_grade_with_subjects("primary_4", "السنة الرابعة ابتدائي", "Primary Year 4", PRIMARY_3_5_SUBJECTS)
    seed_grade_with_subjects("primary_5", "السنة الخامسة ابتدائي", "Primary Year 5", PRIMARY_3_5_SUBJECTS)

    seed_grade_with_subjects("middle_1", "السنة الأولى متوسط", "Middle School Year 1", MIDDLE_SUBJECTS)
    seed_grade_with_subjects("middle_2", "السنة الثانية متوسط", "Middle School Year 2", MIDDLE_SUBJECTS)
    seed_grade_with_subjects("middle_3", "السنة الثالثة متوسط", "Middle School Year 3", MIDDLE_SUBJECTS)
    seed_grade_with_subjects("middle_4", "السنة الرابعة متوسط", "Middle School Year 4", MIDDLE_SUBJECTS)

    seed_grade_with_subjects("secondary_1_science_tech", "السنة الأولى ثانوي - جذع مشترك علوم وتكنولوجيا", "Secondary 1 - Science and Technology Common Core", SECONDARY_1_SCIENCE_TECH)
    seed_grade_with_subjects("secondary_1_letters", "السنة الأولى ثانوي - جذع مشترك آداب", "Secondary 1 - Letters Common Core", SECONDARY_1_LETTERS)
    seed_grade_with_subjects("secondary_2_experimental_science", "السنة الثانية ثانوي - علوم تجريبية", "Secondary 2 - Experimental Sciences", SCIENCE_TRACK_SUBJECTS)
    seed_grade_with_subjects("secondary_2_mathematics", "السنة الثانية ثانوي - رياضيات", "Secondary 2 - Mathematics", MATH_TRACK_SUBJECTS)
    seed_grade_with_subjects("secondary_2_technical_math", "السنة الثانية ثانوي - تقني رياضي", "Secondary 2 - Technical Mathematics", TECHNICAL_MATH_SUBJECTS)
    seed_grade_with_subjects("secondary_2_management_economy", "السنة الثانية ثانوي - تسيير واقتصاد", "Secondary 2 - Management and Economy", MANAGEMENT_ECONOMY_SUBJECTS)
    seed_grade_with_subjects("secondary_2_letters_philosophy", "السنة الثانية ثانوي - آداب وفلسفة", "Secondary 2 - Letters and Philosophy", LETTERS_PHILOSOPHY_SUBJECTS)
    seed_grade_with_subjects("secondary_2_foreign_languages", "السنة الثانية ثانوي - لغات أجنبية", "Secondary 2 - Foreign Languages", FOREIGN_LANGUAGES_SUBJECTS)
    seed_grade_with_subjects("secondary_3_experimental_science", "السنة الثالثة ثانوي - علوم تجريبية", "Secondary 3 - Experimental Sciences", SCIENCE_TRACK_SUBJECTS)
    seed_grade_with_subjects("secondary_3_mathematics", "السنة الثالثة ثانوي - رياضيات", "Secondary 3 - Mathematics", MATH_TRACK_SUBJECTS)
    seed_grade_with_subjects("secondary_3_technical_math", "السنة الثالثة ثانوي - تقني رياضي", "Secondary 3 - Technical Mathematics", TECHNICAL_MATH_SUBJECTS)
    seed_grade_with_subjects("secondary_3_management_economy", "السنة الثالثة ثانوي - تسيير واقتصاد", "Secondary 3 - Management and Economy", MANAGEMENT_ECONOMY_SUBJECTS)
    seed_grade_with_subjects("secondary_3_letters_philosophy", "السنة الثالثة ثانوي - آداب وفلسفة", "Secondary 3 - Letters and Philosophy", LETTERS_PHILOSOPHY_SUBJECTS)
    seed_grade_with_subjects("secondary_3_foreign_languages", "السنة الثالثة ثانوي - لغات أجنبية", "Secondary 3 - Foreign Languages", FOREIGN_LANGUAGES_SUBJECTS)

    db.session.commit()
    print("TeacherAT clean Algerian school structure seeded successfully.")
