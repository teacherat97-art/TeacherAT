from sqlalchemy import create_engine, inspect, text
from db_config import database_uri


def add_column(conn, table, column_name, ddl):
    columns = {col["name"] for col in inspect(conn).get_columns(table)}
    if column_name not in columns:
        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {ddl}'))
        print(f"Created: {table}.{column_name}")
    else:
        print(f"Exists: {table}.{column_name}")


def migrate():
    engine = create_engine(database_uri(), pool_pre_ping=True)
    with engine.begin() as conn:
        add_column(conn, "teacher_profile", "google_refresh_token", "google_refresh_token TEXT")
        add_column(conn, "teacher_profile", "google_connected_at", "google_connected_at TIMESTAMP NULL")
        add_column(conn, "zoom_meeting", "provider", "provider VARCHAR(30) NOT NULL DEFAULT 'zoom'")
        add_column(conn, "zoom_meeting", "google_event_id", "google_event_id VARCHAR(255) NULL")
    print("TeacherAT Google Meet migration completed successfully.")


if __name__ == "__main__":
    migrate()
