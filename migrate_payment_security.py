from app import app
from models import db

with app.app_context():
    db.create_all()
    connection = db.engine.connect()
    columns = [row[1] for row in connection.exec_driver_sql("PRAGMA table_info(subscription_request)").fetchall()]
    new_columns = {
        "payment_proof_path": "VARCHAR(500)",
        "payment_proof_original_name": "VARCHAR(255)",
        "payment_method": "VARCHAR(50) DEFAULT 'rip'",
        "payment_reference": "VARCHAR(120)"
    }
    for column, definition in new_columns.items():
        if column not in columns:
            connection.exec_driver_sql(f"ALTER TABLE subscription_request ADD COLUMN {column} {definition}")
    connection.close()
    print("Payment, security, and access update completed.")
