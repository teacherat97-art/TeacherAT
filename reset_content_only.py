from app import app
from models import db, LessonFile, ContentLesson, ContentUnit, ContentTerm, ContentSubject, ContentGrade

with app.app_context():
    LessonFile.query.delete()
    ContentLesson.query.delete()
    ContentUnit.query.delete()
    ContentTerm.query.delete()
    ContentSubject.query.delete()
    ContentGrade.query.delete()
    db.session.commit()
    print("Only educational content was deleted. Users, students, teachers, and subscriptions were kept.")
