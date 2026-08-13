from app import app
from models import db
from sqlalchemy import inspect, text

with app.app_context():
    inspector = inspect(db.engine)
    columns = {column["name"] for column in inspector.get_columns("zoom_meeting")}
    with db.engine.begin() as connection:
        if "status" not in columns:
            connection.execute(text("ALTER TABLE zoom_meeting ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'ended'"))
        if "ended_at" not in columns:
            connection.execute(text("ALTER TABLE zoom_meeting ADD COLUMN ended_at TIMESTAMP NULL"))
        # Existing rows are historical. The next newly-created Meet becomes the active session.
        connection.execute(text("UPDATE zoom_meeting SET status = 'ended' WHERE status IS NULL OR status NOT IN ('active', 'ended')"))
    print("TeacherAT meeting status columns are ready.")
