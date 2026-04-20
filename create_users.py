from werkzeug.security import generate_password_hash
import sqlite3

conn = sqlite3.connect("learning_platform.db")
cur = conn.cursor()

teacher_pass = generate_password_hash("123")
student_pass = generate_password_hash("123")

cur.execute(
    "INSERT INTO users (name, username, role, password, approved) VALUES (?,?,?,?,?)",
    ("Teacher", "teacher", "teacher", teacher_pass, 1)
)

cur.execute(
    "INSERT INTO users (name, username, role, password, approved) VALUES (?,?,?,?,?)",
    ("Student", "student", "student", student_pass, 0)
)

conn.commit()
conn.close()

print("Users created with hashed passwords")
