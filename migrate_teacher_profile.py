from app import app
from models import db

COLUMNS = {
    "teaching_stage": "VARCHAR(50)",
    "teaching_subjects": "TEXT",
    "teaching_grades": "TEXT",
    "specialization": "VARCHAR(150)",
}

with app.app_context():
    existing_columns = [
        row[1] for row in db.session.execute(db.text("PRAGMA table_info(teacher_profile)")).fetchall()
    ]

    for column_name, column_type in COLUMNS.items():
        if column_name not in existing_columns:
            db.session.execute(db.text(f"ALTER TABLE teacher_profile ADD COLUMN {column_name} {column_type}"))
            print(f"Added column: {column_name}")
        else:
            print(f"Column already exists: {column_name}")

    db.session.commit()
    print("Teacher profile migration completed.")
