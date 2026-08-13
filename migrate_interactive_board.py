from app import app
from models import db, BoardItem

with app.app_context():
    BoardItem.__table__.create(bind=db.engine, checkfirst=True)
    print("TeacherAT interactive board table is ready.")
