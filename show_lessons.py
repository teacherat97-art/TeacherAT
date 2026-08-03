from app import app
from models import ContentLesson

with app.app_context():
    lessons = ContentLesson.query.all()

    for lesson in lessons:
        print(
            lesson.id,
            lesson.title_ar,
            lesson.title_en,
            lesson.access_type
        )