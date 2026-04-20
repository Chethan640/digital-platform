import sqlite3
from werkzeug.security import generate_password_hash

DB = "learning_platform.db"

con = sqlite3.connect(DB)
cur = con.cursor()

username = "teacher1"
password = generate_password_hash("teacher123")

cur.execute("""
INSERT INTO users (username, role, password, approved)
VALUES (?, ?, ?, ?)
""", (username, "teacher", password, 1))

con.commit()
con.close()

print("✅ Teacher created successfully")
