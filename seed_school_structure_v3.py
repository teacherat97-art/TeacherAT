from __future__ import annotations

import json
import re
from pathlib import Path

from app import app
from models import db, ContentGrade, ContentStream, ContentTerm, ContentSubject

BASE_DIR = Path(__file__).resolve().parent
STRUCTURE_FILE = BASE_DIR / "teacherat_algeria_school_structure.json"

SUBJECT_IDS = {
    "اللغة العربية": "arabic",
    "اللغة العربية وآدابها": "arabic_literature",
    "الرياضيات": "math",
    "التربية الإسلامية": "islamic",
    "التربية المدنية": "civic",
    "التربية العلمية والتكنولوجية": "science_technology",
    "التربية البدنية والرياضية": "physical_education",
    "التربية الفنية": "arts_education",
    "التربية الفنية/الموسيقية": "arts_music",
    "اللغة الإنجليزية": "english",
    "اللغة الفرنسية": "french",
    "التاريخ والجغرافيا": "history_geography",
    "العلوم الفيزيائية والتكنولوجيا": "physics_technology",
    "العلوم الفيزيائية": "physics",
    "علوم الطبيعة والحياة": "natural_science",
    "الإعلام الآلي": "computer_science",
    "التكنولوجيا": "technology",
    "الفلسفة": "philosophy",
    "التسيير المحاسبي والمالي": "accounting_finance",
    "الاقتصاد والمانجمنت": "economics_management",
    "القانون": "law",
    "اللغة الأجنبية الثالثة": "third_foreign_language",
    "التكنولوجيا - هندسة مدنية": "technology_civil_engineering",
    "التكنولوجيا - هندسة ميكانيكية": "technology_mechanical_engineering",
    "التكنولوجيا - هندسة كهربائية": "technology_electrical_engineering",
    "التكنولوجيا - هندسة الطرائق": "technology_process_engineering",
    "مادة التخصص الفني - سينما وسماعي بصري": "arts_cinema_audiovisual",
    "مادة التخصص الفني - مسرح": "arts_theatre",
    "مادة التخصص الفني - موسيقى": "arts_music_specialty",
    "مادة التخصص الفني - فنون تشكيلية": "arts_visual",
}


def sid(name: str) -> str:
    if name in SUBJECT_IDS:
        return SUBJECT_IDS[name]
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(abs(hash(name))))
    return "subject_" + cleaned


def seed():
    data = json.loads(STRUCTURE_FILE.read_text(encoding="utf-8"))

    with app.app_context():
        print("1/4 Loading grades...")
        grades_by_code = {g.grade_id: g for g in ContentGrade.query.all()}

        for stage in data["stages"]:
            for order, spec in enumerate(stage["grades"], start=1):
                grade = grades_by_code.get(spec["grade_id"])
                if grade is None:
                    grade = ContentGrade(grade_id=spec["grade_id"])
                    db.session.add(grade)
                    grades_by_code[spec["grade_id"]] = grade

                grade.name_ar = spec["name_ar"]
                grade.name_en = spec.get("name_en")
                grade.stage_key = stage["stage_id"]
                grade.grade_order = order
                grade.bem_preparation = bool(spec.get("bem_preparation"))
                grade.bac_preparation = bool(spec.get("bac_preparation"))

        db.session.flush()
        print(f"   Grades ready: {len(grades_by_code)}")

        print("2/4 Loading streams...")
        existing_streams = {
            (s.grade_id, s.stream_id): s
            for s in ContentStream.query.all()
        }

        desired_stream_specs = []
        for stage in data["stages"]:
            for grade_spec in stage["grades"]:
                grade = grades_by_code[grade_spec["grade_id"]]
                for stream_order, stream_spec in enumerate(grade_spec.get("streams", []), start=1):
                    key = (grade.id, stream_spec["stream_id"])
                    stream = existing_streams.get(key)
                    if stream is None:
                        stream = ContentStream(
                            grade_id=grade.id,
                            stream_id=stream_spec["stream_id"],
                        )
                        db.session.add(stream)
                        existing_streams[key] = stream

                    stream.name_ar = stream_spec["name_ar"]
                    stream.name_en = stream_spec.get("name_en")
                    stream.stream_order = stream_order
                    desired_stream_specs.append((grade_spec, stream_spec, stream))

        db.session.flush()
        print(f"   Streams ready: {len(existing_streams)}")

        print("3/4 Loading terms...")
        existing_terms = {}
        for term in ContentTerm.query.all():
            if term.stream_id is not None:
                existing_terms[("stream", term.stream_id, term.term_id)] = term
            else:
                existing_terms[("grade", term.grade_id, term.term_id)] = term

        desired_terms = []

        for stage in data["stages"]:
            for grade_spec in stage["grades"]:
                grade = grades_by_code[grade_spec["grade_id"]]

                if grade_spec.get("streams"):
                    for stream_spec in grade_spec["streams"]:
                        stream = existing_streams[(grade.id, stream_spec["stream_id"])]
                        for term_spec in stream_spec.get("terms", []):
                            key = ("stream", stream.id, term_spec["term_id"])
                            term = existing_terms.get(key)
                            if term is None:
                                term = ContentTerm(
                                    grade_id=None,
                                    stream_id=stream.id,
                                    term_id=term_spec["term_id"],
                                )
                                db.session.add(term)
                                existing_terms[key] = term

                            term.name_ar = term_spec["name_ar"]
                            term.name_en = term_spec.get("name_en")
                            term.term_order = {
                                "term1": 1,
                                "term2": 2,
                                "term3": 3,
                            }.get(term_spec["term_id"], 99)
                            desired_terms.append((term, term_spec))
                else:
                    for term_spec in grade_spec.get("terms", []):
                        key = ("grade", grade.id, term_spec["term_id"])
                        term = existing_terms.get(key)
                        if term is None:
                            term = ContentTerm(
                                grade_id=grade.id,
                                stream_id=None,
                                term_id=term_spec["term_id"],
                            )
                            db.session.add(term)
                            existing_terms[key] = term

                        term.name_ar = term_spec["name_ar"]
                        term.name_en = term_spec.get("name_en")
                        term.term_order = {
                            "term1": 1,
                            "term2": 2,
                            "term3": 3,
                        }.get(term_spec["term_id"], 99)
                        desired_terms.append((term, term_spec))

        db.session.flush()
        print(f"   Terms ready: {len(existing_terms)}")

        print("4/4 Loading subjects...")
        existing_subjects = {
            (s.term_id, s.subject_id): s
            for s in ContentSubject.query.all()
        }

        created_subjects = 0
        updated_subjects = 0

        for term, term_spec in desired_terms:
            for index, sub_spec in enumerate(term_spec.get("subjects", []), start=1):
                name = sub_spec["name_ar"]
                subject_id = sid(name)
                key = (term.id, subject_id)
                subject = existing_subjects.get(key)

                if subject is None:
                    subject = ContentSubject(
                        term_id=term.id,
                        subject_id=subject_id,
                    )
                    db.session.add(subject)
                    existing_subjects[key] = subject
                    created_subjects += 1
                else:
                    updated_subjects += 1

                subject.name_ar = name
                subject.name_en = sub_spec.get("name_en")
                subject.subject_order = index

        db.session.commit()

        print("")
        print("==============================================")
        print("TeacherAT Algerian school structure seeded successfully.")
        print(f"Grades: {len(grades_by_code)}")
        print(f"Streams: {len(existing_streams)}")
        print(f"Terms: {len(existing_terms)}")
        print(f"Subjects created: {created_subjects}")
        print(f"Subjects updated/existing: {updated_subjects}")
        print("==============================================")


if __name__ == "__main__":
    try:
        seed()
    except KeyboardInterrupt:
        with app.app_context():
            db.session.rollback()
        print("\nSeed cancelled safely; transaction rolled back.")
        raise
    except Exception:
        with app.app_context():
            db.session.rollback()
        raise
