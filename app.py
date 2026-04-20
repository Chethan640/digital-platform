from flask import Flask, render_template, request, redirect, jsonify, session, Response, send_file
import sqlite3, os, re
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from chatbot.advanced_chatbot import generate_answer
from pdf_trainer import extract_text_per_page
from flask import Response

app = Flask(__name__)
app.secret_key = "offline_secure_key"

# ================= PATHS =================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "learning_platform.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
STUDENT_PHOTO_DIR = os.path.join(BASE_DIR, "static", "student_photos")
TEACHER_PHOTO_DIR = os.path.join(BASE_DIR, "static", "teacher_photos")
os.makedirs(TEACHER_PHOTO_DIR, exist_ok=True)

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(STUDENT_PHOTO_DIR, exist_ok=True)

# ================= DB =================
def connect_db():
    con = sqlite3.connect(DB, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row

    # 🔥 IMPORTANT SETTINGS
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode=WAL")   # ✅ FIX LOCK
    con.execute("PRAGMA synchronous=NORMAL")

    return con


# ================= HOME =================
@app.route("/")
def welcome():
    return render_template("welcome.html")


# ================= STUDENT REGISTER =================
@app.route('/register', methods=['GET', 'POST'])
def register_student():
    if request.method == 'GET':
        return render_template("register.html")

    form = request.form
    photo = request.files.get("photo")
    errors = {}

    # ---------- REQUIRED FIELDS ----------
    required_fields = [
        "first_name", "last_name", "phone",
        "password", "dob", "email", "address"
    ]

    for field in required_fields:
        if not form.get(field):
            errors[field] = "This field is required"

    if not photo or photo.filename == "":
        errors["photo"] = "Photo is required"

    # ---------- PHONE VALIDATION ----------
    phone = form.get("phone", "").strip()
    if phone:
        if not phone.isdigit():
            errors["phone"] = "Phone must contain only digits"
        elif len(phone) != 10:
            errors["phone"] = "Phone must be exactly 10 digits"
        elif phone[0] not in "6789":
            errors["phone"] = "Invalid phone number"

    # ---------- PASSWORD VALIDATION ----------
    password_raw = form.get("password", "")
    if password_raw:
        if len(password_raw) < 8:
            errors["password"] = "Minimum 8 characters required"
        elif not any(c.isupper() for c in password_raw):
            errors["password"] = "Add at least one uppercase letter"
        elif not any(c.islower() for c in password_raw):
            errors["password"] = "Add at least one lowercase letter"
        elif not any(c.isdigit() for c in password_raw):
            errors["password"] = "Add at least one number"
        elif not any(c in "!@#$%^&*()_+-=" for c in password_raw):
            errors["password"] = "Add one special character"

    # ---------- EMAIL VALIDATION ----------
    email = form.get("email", "").strip()
    email_regex = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
    if email and not re.match(email_regex, email):
        errors["email"] = "Invalid email format"

    # ---------- PHOTO VALIDATION ----------
    if photo and photo.filename:
        ext = photo.filename.rsplit(".", 1)[-1].lower()
        if ext not in {"png", "jpg", "jpeg"}:
            errors["photo"] = "Only PNG or JPEG images allowed"

    # ❌ If errors → return same page with errors
    if errors:
        return render_template(
            "register.html",
            errors=errors,
            old=form
        )

    # ---------- SAVE PHOTO ----------
    photo_name = secure_filename(photo.filename)
    photo.save(os.path.join(STUDENT_PHOTO_DIR, photo_name))

    # ---------- DATABASE ----------
    con = connect_db()
    cur = con.cursor()

    password_hash = generate_password_hash(password_raw)

    cur.execute("""
        INSERT INTO users (username, password, role, approved)
        VALUES (?, ?, 'student', 0)
    """, (phone, password_hash))

    user_id = cur.lastrowid

    cur.execute("""
        INSERT INTO students
        (user_id, first_name, last_name, phone, dob, email, address, photo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        form["first_name"],
        form["last_name"],
        phone,
        form["dob"],
        email,
        form["address"],
        photo_name
    ))

    con.commit()
    con.close()

    return render_template("register.html", success=True)


# ================= LOGIN =================
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()

        con = connect_db()
        cur = con.cursor()
        cur.execute(
            "SELECT id, role, password, approved FROM users WHERE username=?",
            (username,)
        )
        user = cur.fetchone()
        con.close()

        if not user:
            error = "❌ User not found"
        elif not check_password_hash(user["password"], password):
            error = "❌ Incorrect password"
        elif user["approved"] == 0:
            error = "⏳ Waiting for admin approval"
        else:
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]

            return redirect(
                "/admin" if user["role"] == "admin"
                else "/teacher" if user["role"] == "teacher"
                else "/student"
            )

    return render_template("login.html", error=error)

# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ================= PDF VIEW =================
@app.route("/pdf/<int:mid>")
def pdf_view(mid):
    if "role" not in session:
        return "Unauthorized", 401

    con = connect_db()
    cur = con.cursor()
    cur.execute("SELECT file_path FROM materials WHERE id=?", (mid,))
    row = cur.fetchone()
    con.close()

    if not row:
        return "PDF not found", 404

    file_path = row["file_path"]

    if not os.path.exists(file_path):
        return f"File missing: {file_path}", 404

    return send_file(
        file_path,
        mimetype="application/pdf",
        as_attachment=False
    )


# ================= ADMIN DASHBOARD =================
@app.route("/admin")
def admin():
    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    # ✅ FIXED: JOIN users + teachers
    cur.execute("""
        SELECT users.id,
               users.username,
               users.role,
               users.approved,
               teachers.subject,
               teachers.photo
        FROM users
        LEFT JOIN teachers ON users.id = teachers.user_id
    LEFT JOIN students ON users.id = students.user_id
    """)
    users = cur.fetchall()

    # Pending students
    cur.execute("""
        SELECT users.id,
               students.first_name,
               students.last_name,
               students.phone,
               students.photo
        FROM users
        JOIN students ON users.id = students.user_id
        WHERE users.role='student' AND users.approved=0
    """)
    pending_students = cur.fetchall()

    # Stats
    cur.execute("SELECT COUNT(*) FROM users WHERE role='student'")
    total_students = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM users WHERE role='teacher'")
    total_teachers = cur.fetchone()[0]

    con.close()

    return render_template(
        "admin.html",
        users=users,
        pending_students=pending_students,
        students=total_students,
        teachers=total_teachers
    )

# ================= ADMIN : TOGGLE POOKIE =================
@app.route('/admin/toggle_pookie_global')
def toggle_pookie_global():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    # Use ONLY one table → settings
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    row = cur.execute(
        "SELECT value FROM settings WHERE key='pookie'"
    ).fetchone()

    if row:
        new_val = 'off' if row["value"] == 'on' else 'on'
        cur.execute(
            "UPDATE settings SET value=? WHERE key='pookie'",
            (new_val,)
        )
    else:
        cur.execute(
            "INSERT INTO settings (key, value) VALUES ('pookie','on')"
        )

    con.commit()
    con.close()

    return redirect('/admin/pookie_control')
  
# ================= ADMIN APPROVE / REJECT STUDENT =================
@app.route("/admin/approve_student/<int:sid>")
def approve_student(sid):
    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()
    cur.execute("UPDATE users SET approved=1 WHERE id=?", (sid,))
    con.commit()
    con.close()
    return redirect("/admin")

@app.route("/admin/reject_student/<int:sid>")
def reject_student(sid):
    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()
    cur.execute("DELETE FROM users WHERE id=?", (sid,))
    con.commit()
    con.close()
    return redirect("/admin")
@app.route('/admin/pookie_control')
def admin_pookie_control():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    # Total questions
    total_questions = cur.execute(
        "SELECT COUNT(*) FROM pookie_logs"
    ).fetchone()[0]

    # Today questions (FIXED COLUMN)
    today_questions = cur.execute("""
        SELECT COUNT(*) FROM pookie_logs 
        WHERE date(created_at)=date('now')
    """).fetchone()[0]

    # Pookie status
    row = cur.execute(
        "SELECT value FROM settings WHERE key='pookie'"
    ).fetchone()

    pookie_enabled = True if row and row["value"] == 'on' else False

    con.close()

    return render_template(
        'pookie_control.html',
        total_questions=total_questions,
        today_questions=today_questions,
        pookie_enabled=pookie_enabled
    )
#================= ADMIN DELETE=================
@app.route("/admin/delete/<int:uid>")
def admin_delete(uid):
    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    # 🚫 Prevent deleting admin
    cur.execute("SELECT role FROM users WHERE id=?", (uid,))
    user = cur.fetchone()
    if not user or user["role"] == "admin":
        con.close()
        return redirect("/admin")

    # 🧹 DELETE DEPENDENCIES FIRST
    cur.execute("DELETE FROM progress WHERE user_id=?", (uid,))
    cur.execute("""
        DELETE FROM chatbot_docs
        WHERE chapter_id IN (
            SELECT chapters.id
            FROM chapters
            JOIN subjects ON chapters.subject_id = subjects.id
            JOIN classes ON subjects.class_id = classes.id
        )
    """)

    # 👤 DELETE USER
    cur.execute("DELETE FROM users WHERE id=?", (uid,))
    con.commit()
    con.close()

    return redirect("/admin")


# ================= ADMIN ADD TEACHER WITH PHOTO =================
@app.route("/admin/add_teacher", methods=["GET", "POST"])
def admin_add_teacher():

    if session.get("role") != "admin":
        return redirect("/login")

    if request.method == "POST":

        username = request.form["username"]
        password = request.form["password"]
        subject = request.form["subject"]

        photo = request.files.get("photo")
        photo_name = None

        if photo and photo.filename != "":
            photo_name = secure_filename(photo.filename)
            photo.save(os.path.join(TEACHER_PHOTO_DIR, photo_name))

        con = connect_db()
        cur = con.cursor()

        cur.execute("""
            INSERT INTO users (username, password, role, approved)
            VALUES (?, ?, 'teacher', 1)
        """, (username, generate_password_hash(password)))

        teacher_id = cur.lastrowid

        # Optional teacher info table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS teachers (
                user_id INTEGER PRIMARY KEY,
                subject TEXT,
                photo TEXT
            )
        """)

        cur.execute("""
            INSERT INTO teachers (user_id, subject, photo)
            VALUES (?, ?, ?)
        """, (teacher_id, subject, photo_name))

        con.commit()
        con.close()

        return redirect("/admin")

    return render_template("admin_add_teacher.html")
# ================= TEACHER DASHBOARD =================
@app.route("/teacher")
def teacher():
    if session.get("role") != "teacher":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    cur.execute("SELECT * FROM classes")
    classes = cur.fetchall()

    cur.execute("""
        SELECT subjects.id, subjects.subject_name, classes.class_name
        FROM subjects JOIN classes ON subjects.class_id = classes.id
    """)
    subjects = cur.fetchall()

    cur.execute("""
        SELECT chapters.id, chapters.chapter_name, subjects.subject_name
        FROM chapters JOIN subjects ON chapters.subject_id = subjects.id
    """)
    chapters = cur.fetchall()

    cur.execute("""
        SELECT materials.id, chapters.chapter_name, materials.type
        FROM materials JOIN chapters ON materials.chapter_id = chapters.id
    """)
    materials = cur.fetchall()

    con.close()

    return render_template(
        "teacher.html",
        classes=classes,
        subjects=subjects,
        chapters=chapters,
        materials=materials
    )

# ================= ADD / DELETE CLASS =================
@app.route("/add_class", methods=["POST"])
def add_class():
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute("INSERT INTO classes (class_name) VALUES (?)", (request.form["class_name"],))
    con.commit()
    con.close()
    return redirect("/teacher")

@app.route("/delete_class/<int:cid>")
def delete_class(cid):
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute("DELETE FROM classes WHERE id=?", (cid,))
    con.commit()
    con.close()
    return redirect("/teacher")

# ================= ADD / DELETE SUBJECT =================
@app.route("/add_subject", methods=["POST"])
def add_subject():
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO subjects (subject_name, class_id) VALUES (?, ?)",
        (request.form["subject_name"], request.form["class_id"])
    )
    con.commit()
    con.close()
    return redirect("/teacher")

@app.route("/delete_subject/<int:sid>")
def delete_subject(sid):
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute("DELETE FROM subjects WHERE id=?", (sid,))
    con.commit()
    con.close()
    return redirect("/teacher")

# ================= ADD / DELETE CHAPTER =================
@app.route("/add_chapter", methods=["POST"])
def add_chapter():
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO chapters (chapter_name, subject_id) VALUES (?, ?)",
        (request.form["chapter_name"], request.form["subject_id"])
    )
    con.commit()
    con.close()
    return redirect("/teacher")

@app.route("/delete_chapter/<int:chid>")
def delete_chapter(chid):
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute("DELETE FROM chapters WHERE id=?", (chid,))
    con.commit()
    con.close()
    return redirect("/teacher")

# ================= UPLOAD MATERIAL =================
@app.route("/upload_material", methods=["POST"])
def upload_material():
    if session.get("role") != "teacher":
        return redirect("/login")

    chapter_id = request.form["chapter_id"]
    file = request.files["file"]

    filename = secure_filename(file.filename)
    folder = os.path.join(UPLOAD_DIR, f"chapter_{chapter_id}")
    os.makedirs(folder, exist_ok=True)

    path = os.path.join(folder, filename)
    file.save(path)

    ftype = "pdf" if filename.lower().endswith(".pdf") else "video"
    db_path = path.replace("\\", "/")

    con = connect_db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO materials (chapter_id, type, file_path) VALUES (?, ?, ?)",
        (chapter_id, ftype, db_path)
    )

    if ftype == "pdf":
        cur.execute(
            "INSERT INTO chatbot_docs (chapter_id, content, language) VALUES (?, ?, 'en')",
            (chapter_id, extract_text(path))
        )

    con.commit()
    con.close()
    return redirect("/teacher")

# ================= DELETE MATERIAL =================
@app.route("/delete_material/<int:mid>")
def delete_material(mid):
    if session.get("role") != "teacher":
        return redirect("/login")
    con = connect_db()
    cur = con.cursor()
    cur.execute("SELECT file_path FROM materials WHERE id=?", (mid,))
    row = cur.fetchone()
    if row:
        os.remove(os.path.join(BASE_DIR, row["file_path"]))
        cur.execute("DELETE FROM materials WHERE id=?", (mid,))
        con.commit()
    con.close()
    return redirect("/teacher")

# ================= STUDENT DASHBOARD =================
@app.route("/student")
def student():
    if session.get("role") != "student":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    cur.execute("""
        SELECT
            materials.id,
            classes.class_name,
            subjects.subject_name,
            chapters.chapter_name,
            materials.type,
            materials.file_path
        FROM materials
        JOIN chapters ON materials.chapter_id = chapters.id
        JOIN subjects ON chapters.subject_id = subjects.id
        JOIN classes ON subjects.class_id = classes.id
        ORDER BY classes.class_name, subjects.subject_name, chapters.chapter_name
    """)

    rows = cur.fetchall()
    con.close()

    # ✅ CRITICAL FIX
    materials = []
    for r in rows:
        materials.append({
            "id": r["id"],
            "class_name": r["class_name"],
            "subject_name": r["subject_name"],
            "chapter_name": r["chapter_name"],
            "type": r["type"],
            "file_path": r["file_path"]
        })

    return render_template("student.html", materials=materials)


# ================= ADMIN ADD STUDENT =================
@app.route("/admin/add_student", methods=["GET", "POST"])
def admin_add_student():

    if session.get("role") != "admin":
        return redirect("/login")

    if request.method == "POST":

        username = request.form["username"]
        password = request.form["password"]
        first_name = request.form["first_name"]
        last_name = request.form["last_name"]
        phone = request.form["phone"]
        email = request.form["email"]
        address = request.form["address"]
        dob = request.form["dob"]

        photo = request.files.get("photo")
        photo_name = None

        if photo and photo.filename != "":
            photo_name = secure_filename(photo.filename)
            photo.save(os.path.join(STUDENT_PHOTO_DIR, photo_name))

        con = connect_db()
        cur = con.cursor()

        # Insert into users
        cur.execute("""
            INSERT INTO users (username, password, role, approved)
            VALUES (?, ?, 'student', 1)
        """, (username, generate_password_hash(password)))

        user_id = cur.lastrowid

        # Insert into students table
        cur.execute("""
            INSERT INTO students
            (user_id, first_name, last_name, phone, dob, email, address, photo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            first_name,
            last_name,
            phone,
            dob,
            email,
            address,
            photo_name
        ))

        con.commit()
        con.close()

        return redirect("/admin")

    return render_template("admin_add_student.html")
@app.route("/admin/edit_student/<int:id>", methods=["GET", "POST"])
def edit_student(id):

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    if request.method == "POST":

        username = request.form["username"]
        first_name = request.form["first_name"]
        last_name = request.form["last_name"]
        phone = request.form["phone"]
        email = request.form["email"]
        address = request.form["address"]

        photo = request.files.get("photo")

        # update users table
        cur.execute("UPDATE users SET username=? WHERE id=?", (username, id))

        # update students table
        cur.execute("""
            UPDATE students
            SET first_name=?, last_name=?, phone=?, email=?, address=?
            WHERE user_id=?
        """, (first_name, last_name, phone, email, address, id))

        # photo update
        if photo and photo.filename != "":
            photo_name = secure_filename(photo.filename)
            photo.save(os.path.join(STUDENT_PHOTO_DIR, photo_name))

            cur.execute("""
                UPDATE students SET photo=? WHERE user_id=?
            """, (photo_name, id))

        con.commit()
        con.close()

        return redirect("/admin")

    # GET data
    cur.execute("""
        SELECT users.username, students.*
        FROM users
        JOIN students ON users.id = students.user_id
        WHERE users.id=?
    """, (id,))

    student = cur.fetchone()
    con.close()

    return render_template("edit_student.html", student=student)
# ================= CHATBOT =================
@app.route("/explain/<int:chapter_id>")
def explain(chapter_id):
    con = connect_db()
    cur = con.cursor()
    cur.execute(
        "SELECT content FROM chatbot_docs WHERE chapter_id=?",
        (chapter_id,)
    )
    row = cur.fetchone()
    con.close()

    if not row:
        return jsonify({"answer": "No explanation available"})

    text = row["content"][:1200]  # limit for speed

    # SIMPLE OFFLINE AI (rule-based)
    explanation = "📘 Simple Explanation:\n\n" + text[:600]

    return jsonify({"answer": explanation})


@app.route("/ai_explain/<int:material_id>", methods=["POST"])
def ai_explain(material_id):

    if session.get("role") != "student":
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()
    question = data.get("question", "").strip()

    if not question:
        return jsonify({"answer": "❌ Please ask a question."})

    con = connect_db()
    cur = con.cursor()

    cur.execute(
        "SELECT chapter_id FROM materials WHERE id=?",
        (material_id,)
    )
    row = cur.fetchone()

    if not row:
        con.close()
        return jsonify({"answer": "No content found."})

    chapter_id = row["chapter_id"]

    cur.execute(
        "SELECT content FROM chatbot_docs WHERE chapter_id=? LIMIT 1",
        (chapter_id,)
    )
    doc = cur.fetchone()
    con.close()

    if not doc:
        return jsonify({"answer": "AI content not trained yet."})

    text = doc["content"]

    # 🔥 ADVANCED CHATBOT
    answer = generate_answer(text, question)

    return jsonify({"answer": answer})

# ================= ROLE MANAGER =================
@app.route('/admin/roles')
def admin_roles():
    conn = sqlite3.connect('learning_platform.db')
    c = conn.cursor()

    users = c.execute("SELECT id, username, role FROM users").fetchall()
    conn.close()

    return render_template('roles.html', users=users)


@app.route('/admin/change_role/<int:user_id>/<role>')
def change_role(user_id, role):
    conn = sqlite3.connect('learning_platform.db')
    c = conn.cursor()

    c.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
    conn.commit()
    conn.close()

    return redirect('/admin/roles')

# ================= ADMIN ANALYTICS =================
from datetime import datetime, timedelta

@app.route('/admin/analytics')
def admin_analytics():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()
    
    # Basic stats
    students = cur.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]
    teachers = cur.execute("SELECT COUNT(*) FROM users WHERE role='teacher'").fetchone()[0]
    admins = cur.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]

    # 📊 FILTER TYPE (default daily)
    filter_type = request.args.get("filter", "daily")

    labels = []
    counts = []

    if filter_type == "weekly":
        for i in range(6, -1, -1):
            day = datetime.now() - timedelta(days=i)
            date_str = day.strftime('%Y-%m-%d')

            count = cur.execute("""
                SELECT COUNT(*) FROM users
                WHERE DATE(created_at)=?
            """, (date_str,)).fetchone()[0]

            labels.append(day.strftime('%a'))
            counts.append(count)

    elif filter_type == "monthly":
        for i in range(11, -1, -1):
            month = datetime.now().month - i
            year = datetime.now().year

            if month <= 0:
                month += 12
                year -= 1

            month_str = f"{year}-{month:02d}"

            count = cur.execute("""
                SELECT COUNT(*) FROM users
                WHERE strftime('%Y-%m', created_at)=?
            """, (month_str,)).fetchone()[0]

            labels.append(datetime(year, month, 1).strftime('%b'))
            counts.append(count)

    else:  # daily (last 7 days)
        for i in range(6, -1, -1):
            day = datetime.now() - timedelta(days=i)
            date_str = day.strftime('%Y-%m-%d')

            count = cur.execute("""
                SELECT COUNT(*) FROM users
                WHERE DATE(created_at)=?
            """, (date_str,)).fetchone()[0]

            labels.append(day.strftime('%d %b'))
            counts.append(count)
        
    con.close()

    return render_template(
        'analytics.html',
        students=students,
        teachers=teachers,
        admins=admins,
        labels=labels,
        counts=counts,
        filter_type=filter_type
    )

# ================= ADMIN TEACHER LIST =================
@app.route("/admin/teachers")
def admin_teachers():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    cur.execute("""
        SELECT users.id,
               users.username,
               teachers.subject,
               teachers.photo
        FROM users
        LEFT JOIN teachers
        ON users.id = teachers.user_id
        WHERE users.role='teacher'
    """)

    teachers = cur.fetchall()
    con.close()

    return render_template("admin_teachers.html", teachers=teachers)

@app.route('/admin/delete_teacher/<int:id>', methods=['POST'])
def delete_teacher(id):

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    # ✅ delete from teachers table first
    cur.execute("DELETE FROM teachers WHERE user_id=?", (id,))

    # ✅ then delete from users
    cur.execute("DELETE FROM users WHERE id=? AND role='teacher'", (id,))

    con.commit()
    con.close()

    return redirect('/admin')
# ================= ADMIN STUDENT LIST =================
@app.route("/admin/students")
def admin_students():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    cur.execute("""
        SELECT users.id,
               students.first_name,
               students.last_name,
               students.phone,
               students.photo
        FROM users
        JOIN students
        ON users.id = students.user_id
        WHERE users.role='student'
    """)

    students = cur.fetchall()
    con.close()

    return render_template("admin_students.html", students=students)


# ================= ADMIN USER DELETE =================
@app.route("/admin/delete_student/<int:uid>", methods=["POST"])
def delete_student(uid):

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    try:
        # delete from students table first
        cur.execute("DELETE FROM students WHERE user_id=?", (uid,))

        # delete from users table
        cur.execute("DELETE FROM users WHERE id=?", (uid,))

        con.commit()

    except Exception as e:
        print("DELETE ERROR:", e)

    con.close()

    return redirect("/admin")

# ================= ACTIVITY LOG FUNCTION =================
def log_activity(user_id, action):

    con = connect_db()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute(
        "INSERT INTO activity_logs (user_id, action) VALUES (?, ?)",
        (user_id, action)
    )

    con.commit()
    con.close()


# ================= ADMIN VIEW LOGS =================
@app.route("/admin/logs")
def admin_logs():

    if session.get("role") != "admin":
        return redirect("/login")

    con = connect_db()
    cur = con.cursor()

    cur.execute("""
        SELECT activity_logs.id,
               activity_logs.action,
               activity_logs.timestamp,
               users.username
        FROM activity_logs
        JOIN users
        ON users.id = activity_logs.user_id
        ORDER BY activity_logs.timestamp DESC
        LIMIT 100
    """)

    logs = cur.fetchall()
    con.close()

    return render_template("admin_logs.html", logs=logs)

# ================= RUN =================
if __name__ == "__main__":
    app.run(debug=True)
