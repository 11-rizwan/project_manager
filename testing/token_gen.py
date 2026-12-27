import uuid

from project_management.auth import create_access_token
from project_management.database import SessionLocal
from project_management.models import User

COUNT = 500
run_id = uuid.uuid4().hex[:10]

db = SessionLocal()
users = []

try:
    for i in range(COUNT):
        email = f"load_{run_id}_{i}@example.com"
        user = User(
            name=f"Load User {i}",
            email=email,
            hashed_password="unused-for-generated-token",
        )
        db.add(user)
        db.flush()
        users.append((user.id, email))

    db.commit()

    for user_id, email in users:
        token = create_access_token({
            "sub": email,
            "uid": user_id,
        })
        print(token)
finally:
    db.close()