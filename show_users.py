from app import app
from models import User

with app.app_context():
    users = User.query.all()

    for u in users:
        print(u.id, u.role, u.email, u.phone)