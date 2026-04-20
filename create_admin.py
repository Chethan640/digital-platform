from werkzeug.security import generate_password_hash
import sqlite3

con = sqlite3.connect("learning_platform.db")
cur = con.cursor()

hashed = generate_password_hash("admin123")

cur.execute("""
INSERT INTO users (username, role, password, approved)
VALUES (?, ?, ?, ?)
""", ("admin", "admin", hashed, 1))

con.commit()
con.close()

print("✅ Admin created successfully")
print("Username: admin")
print("Password: admin123")
