import os
import secrets
from functools import wraps
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect, url_for, session,
    flash, abort, send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_wtf.csrf import CSRFProtect

from config import Config
from database import get_db, init_db, DEPARTMENTS

app = Flask(__name__)
app.config.from_object(Config)
csrf = CSRFProtect(app)
Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
init_db()

CATEGORIES = list(DEPARTMENTS.keys())
STATUSES = ["Pending", "In Progress", "Resolved"]
ROLES = {
    "student": "Student",
    "faculty": "Faculty / Staff",
    "department": "Department Employee",
    "admin": "Administrator",
}

def current_user():
    if "user_id" not in session:
        return None
    with get_db() as db:
        return db.execute(
            """SELECT users.*, departments.name AS department_name,
                      departments.code AS department_code
               FROM users LEFT JOIN departments ON users.department_id=departments.id
               WHERE users.id=? AND users.active=1""",
            (session["user_id"],)
        ).fetchone()

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            user = current_user()
            if user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in app.config["ALLOWED_EXTENSIONS"]

def complaint_query(db, user):
    base = """SELECT c.*, u.full_name AS reporter_name,
                      d.name AS department_name
               FROM complaints c
               JOIN users u ON c.reporter_id=u.id
               JOIN departments d ON c.department_id=d.id"""
    if user["role"] == "admin":
        return db.execute(base + " ORDER BY c.created_at DESC").fetchall()
    if user["role"] == "department":
        return db.execute(base + " WHERE c.department_id=? ORDER BY c.created_at DESC",
                          (user["department_id"],)).fetchall()
    return db.execute(base + " WHERE c.reporter_id=? ORDER BY c.created_at DESC",
                      (user["id"],)).fetchall()

@app.context_processor
def inject_globals():
    return {"logged_user": current_user(), "role_names": ROLES}

@app.route("/")
def home():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    if user["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    if user["role"] == "department":
        return redirect(url_for("department_dashboard"))
    return redirect(url_for("user_dashboard"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        if not name or not username or len(username) < 3 or len(password) < 8:
            flash("Enter your name, a username (at least 3 characters), and password (at least 8 characters).", "danger")
            return render_template("register.html")
        if role not in ("student", "faculty"):
            abort(400)
        try:
            with get_db() as db:
                db.execute(
                    "INSERT INTO users(full_name, username, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, username, generate_password_hash(password), role)
                )
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except Exception:
            flash("That username may already be taken. Please choose another.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE AND active=1",
                              (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session.permanent = True
            flash(f"Welcome, {user['full_name']}!", "success")
            return redirect(url_for("home"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))

@app.route("/dashboard")
@roles_required("student", "faculty")
def user_dashboard():
    user = current_user()
    with get_db() as db:
        complaints = complaint_query(db, user)
    counts = {s: sum(1 for c in complaints if c["status"] == s) for s in STATUSES}
    return render_template("user_dashboard.html", complaints=complaints, counts=counts)

@app.route("/complaints/new", methods=["GET", "POST"])
@roles_required("student", "faculty")
def new_complaint():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        location = request.form.get("location", "").strip()
        priority = request.form.get("priority", "Normal")
        photo = request.files.get("photo")
        if not all([title, description, category, location]) or category not in CATEGORIES:
            flash("Please complete all required fields and choose a valid category.", "danger")
            return render_template("new_complaint.html", categories=CATEGORIES)
        if priority not in ("Low", "Normal", "High"):
            priority = "Normal"
        filename = None
        if photo and photo.filename:
            if not allowed_file(photo.filename):
                flash("Photo must be PNG, JPG, JPEG, GIF or WEBP.", "danger")
                return render_template("new_complaint.html", categories=CATEGORIES)
            filename = secrets.token_hex(12) + "_" + secure_filename(photo.filename)
            photo.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
        with get_db() as db:
            dept = db.execute("SELECT id FROM departments WHERE code=?", (category,)).fetchone()
            cur = db.execute(
                """INSERT INTO complaints
                   (title, description, category, location, priority, photo_filename,
                    reporter_id, department_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (title, description, category, location, priority, filename,
                 current_user()["id"], dept["id"])
            )
            db.execute(
                "INSERT INTO complaint_updates(complaint_id,user_id,status,note) VALUES (?,?,?,?)",
                (cur.lastrowid, current_user()["id"], "Pending", "Complaint submitted")
            )
        flash("Complaint submitted and routed to the relevant department.", "success")
        return redirect(url_for("user_dashboard"))
    return render_template("new_complaint.html", categories=CATEGORIES)

@app.route("/department")
@roles_required("department")
def department_dashboard():
    user = current_user()
    with get_db() as db:
        complaints = complaint_query(db, user)
    counts = {s: sum(1 for c in complaints if c["status"] == s) for s in STATUSES}
    return render_template("department_dashboard.html", complaints=complaints, counts=counts)

@app.route("/complaint/<int:complaint_id>/update", methods=["POST"])
@roles_required("department", "admin")
def update_complaint(complaint_id):
    user = current_user()
    status = request.form.get("status", "")
    note = request.form.get("note", "").strip()
    if status not in STATUSES:
        abort(400)
    with get_db() as db:
        complaint = db.execute("SELECT * FROM complaints WHERE id=?", (complaint_id,)).fetchone()
        if not complaint:
            abort(404)
        if user["role"] == "department" and complaint["department_id"] != user["department_id"]:
            abort(403)
        db.execute("UPDATE complaints SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                   (status, complaint_id))
        db.execute(
            "INSERT INTO complaint_updates(complaint_id,user_id,status,note) VALUES (?,?,?,?)",
            (complaint_id, user["id"], status, note or f"Status changed to {status}")
        )
    flash("Complaint status updated.", "success")
    return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "department_dashboard"))

@app.route("/admin")
@roles_required("admin")
def admin_dashboard():
    with get_db() as db:
        totals = db.execute("SELECT COUNT(*) AS n FROM complaints").fetchone()["n"]
        users = db.execute("SELECT COUNT(*) AS n FROM users WHERE active=1").fetchone()["n"]
        departments = db.execute("SELECT COUNT(*) AS n FROM departments").fetchone()["n"]
        complaints = complaint_query(db, current_user())
    counts = {s: sum(1 for c in complaints if c["status"] == s) for s in STATUSES}
    return render_template("admin_dashboard.html", totals=totals, users=users,
                           departments=departments, complaints=complaints, counts=counts)

@app.route("/admin/users", methods=["GET", "POST"])
@roles_required("admin")
def manage_users():
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        department_code = request.form.get("department", "")
        if not name or len(username) < 3 or len(password) < 8 or role not in ("department", "admin"):
            flash("Check the details. Password must be at least 8 characters.", "danger")
        else:
            dept_id = None
            if role == "department":
                with get_db() as db:
                    dept = db.execute("SELECT id FROM departments WHERE code=?", (department_code,)).fetchone()
                    if not dept:
                        flash("Select a valid department.", "danger")
                        return redirect(url_for("manage_users"))
                    dept_id = dept["id"]
            try:
                with get_db() as db:
                    db.execute(
                        "INSERT INTO users(full_name,username,password_hash,role,department_id) VALUES (?,?,?,?,?)",
                        (name, username, generate_password_hash(password), role, dept_id)
                    )
                flash("Account created successfully.", "success")
            except Exception:
                flash("Username already exists or account could not be created.", "danger")
        return redirect(url_for("manage_users"))
    with get_db() as db:
        users = db.execute(
            """SELECT u.*, d.name AS department_name FROM users u
               LEFT JOIN departments d ON u.department_id=d.id ORDER BY u.created_at DESC"""
        ).fetchall()
        departments = db.execute("SELECT * FROM departments ORDER BY name").fetchall()
    return render_template("manage_users.html", users=users, departments=departments)

@app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@roles_required("admin")
def toggle_user(user_id):
    if user_id == current_user()["id"]:
        flash("You cannot deactivate your own account.", "warning")
    else:
        with get_db() as db:
            db.execute("UPDATE users SET active=1-active WHERE id=?", (user_id,))
        flash("User account status changed.", "success")
    return redirect(url_for("manage_users"))

@app.route("/complaint/<int:complaint_id>")
@login_required
def complaint_detail(complaint_id):
    user = current_user()
    with get_db() as db:
        complaint = db.execute(
            """SELECT c.*, u.full_name AS reporter_name, d.name AS department_name
               FROM complaints c JOIN users u ON c.reporter_id=u.id
               JOIN departments d ON c.department_id=d.id WHERE c.id=?""",
            (complaint_id,)
        ).fetchone()
        if not complaint:
            abort(404)
        if user["role"] == "student" or user["role"] == "faculty":
            if complaint["reporter_id"] != user["id"]:
                abort(403)
        elif user["role"] == "department":
            if complaint["department_id"] != user["department_id"]:
                abort(403)
        updates = db.execute(
            """SELECT cu.*, u.full_name FROM complaint_updates cu
               JOIN users u ON cu.user_id=u.id
               WHERE cu.complaint_id=? ORDER BY cu.created_at DESC""",
            (complaint_id,)
        ).fetchall()
    return render_template("complaint_detail.html", complaint=complaint, updates=updates)

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="You do not have permission to access this page."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page or complaint was not found."), 404

@app.route("/complaint-photo/<int:complaint_id>")
@login_required
def complaint_photo(complaint_id):
    user = current_user()
    with get_db() as db:
        complaint = db.execute("SELECT * FROM complaints WHERE id=?", (complaint_id,)).fetchone()
    if not complaint or not complaint["photo_filename"]:
        abort(404)
    if user["role"] in ("student", "faculty") and complaint["reporter_id"] != user["id"]:
        abort(403)
    if user["role"] == "department" and complaint["department_id"] != user["department_id"]:
        abort(403)
    return send_from_directory(app.config["UPLOAD_FOLDER"], complaint["photo_filename"])

@app.route("/health")
@app.route("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(debug=True)