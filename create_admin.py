"""Create or update the TeacherAT admin account safely.

Required environment variable: ADMIN_PASSWORD (minimum 12 characters).
Optional: ADMIN_EMAIL (defaults to teacherat97@gmail.com).
"""
import os
from app import app
from models import db, User

email = (os.getenv("ADMIN_EMAIL") or "teacherat97@gmail.com").strip().lower()
password = os.getenv("ADMIN_PASSWORD") or ""
if len(password) < 12:
    raise SystemExit("ADMIN_PASSWORD must be set and contain at least 12 characters.")

with app.app_context():
    db.create_all()
    admin = User.query.filter_by(email=email).first()
    if not admin:
        admin = User(role="admin", email=email, phone=None, is_active_account=True)
        db.session.add(admin)
    admin.role = "admin"
    admin.is_active_account = True
    admin.set_password(password)
    db.session.commit()
    print(f"Admin account is ready: {email}")
