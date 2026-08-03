"""Initialize an empty database using DATABASE_URL (or local SQLite)."""
from app import app
from models import db

with app.app_context():
    db.create_all()
    print("TeacherAT database tables are ready.")
