import os
import re
import secrets
import sqlite3
import personal_credentials
import access_groups
import medical_supplies
import ztl
import control_center
import ztl_control
import financial_model
from clinical_presentations import rights_management as clinical_rights
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.exceptions import HTTPException

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("AZBAZE_DB", "/var/lib/az-baze/auth.db"))
SITE_ROOT = Path(os.environ.get("AZBAZE_SITE_ROOT", "/var/www/az-baze.ru"))
SURVEY_PERMISSION_OPTIONS = [
    ("surveys_create", "Опросы — создание и управление"),
    ("surveys_view", "Опросы — просмотр опросов и результатов"),
]
SURVEY_PERMISSION_KEYS = {key for key, _ in SURVEY_PERMISSION_OPTIONS}

NN_PERMISSION_OPTIONS = [
    ("nn_reports", "Варикоза нет - KZ — отчёты"),
    ("nn_upload", "Варикоза нет - KZ — загрузка данных"),
]
NN_PERMISSION_KEYS = {key for key, _ in NN_PERMISSION_OPTIONS}
OWNER_EMAIL = os.environ.get("AZBAZE_OWNER_EMAIL", "").strip().lower()

SECTIONS = [
    ("reports", "Отчёты"),
    ("knowledge", "База знаний"),
    ("accounting", "УЧЕТ"),
    ("medical_supplies_edit", "Медрасходка — все изменения (совместимость с прежним доступом)"),
    ("medical_supplies_catalog", "Медрасходка — справочник материалов"),
    ("medical_supplies_in", "Медрасходка — приход"),
    ("medical_supplies_out", "Медрасходка — расход"),
    ("medical_supplies_purchase", "Медрасходка — параметры закупки"),
    ("financial_model_edit", "Финмодель — изменение параметров"),
    ("ztl_orders", "ЗТЛ — заказы"),
    ("ztl_catalog", "ЗТЛ — справочники"),
    ("ztl_payments", "ЗТЛ — оплаты и авансы"),
    ("ztl_payroll", "ЗТЛ — ФОТ сотрудников"),
    ("ztl_lab_costs", "ЗТЛ — затраты лаборатории"),
    ("ztl_clinic_costs", "ЗТЛ — общеклинические затраты"),
    ("ztl_receipts_view", "ЗТЛ — просмотр прихода"),
    ("ztl_receipts_edit", "ЗТЛ — ввод и проведение прихода"),
    ("ztl_inventory_count", "ЗТЛ — фактические остатки и объяснительные"),
    ("ztl_inventory_manage", "ЗТЛ — контроль инвентаризации и списания"),
    ("section3", "Раздел 3"),
    ("section4", "Раздел 4"),
    ("section5", "Раздел 5"),
]
ACCOUNTING_SECTIONS = {
    "ztl": "ЗТЛ",
    "medical-supplies": "Медрасходка",
    "bookkeeping": "Бухгалтерия",
}

SECTION_KEYS = ({key for key, _ in SECTIONS} | SURVEY_PERMISSION_KEYS | NN_PERMISSION_KEYS
                | clinical_rights.CLINICAL_PERMISSION_KEYS)
EXPLICIT_PERMISSION_KEYS = (set(SURVEY_PERMISSION_KEYS) | set(NN_PERMISSION_KEYS)
                            | clinical_rights.CLINICAL_PERMISSION_KEYS)

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS permissions (
    user_id INTEGER NOT NULL,
    section TEXT NOT NULL,
    PRIMARY KEY (user_id, section),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER,
    action TEXT NOT NULL,
    target_user_id INTEGER,
    details TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (target_user_id) REFERENCES users(id) ON DELETE SET NULL
);
"""


def utc_now():
    return datetime.now(timezone.utc)


def iso_now():
    return utc_now().isoformat()


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def create_app():
    app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))
    secret = os.environ.get("AZBAZE_SECRET_KEY")
    if not secret:
        raise RuntimeError("AZBAZE_SECRET_KEY is not set")

    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("user_id")
        if uid:
            row = db().execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
            if row:
                g.user = row
            else:
                session.clear()

        if g.user and g.user["must_change_password"]:
            allowed = {"change_password", "logout", "static", "health", "survey_public"}
            if request.endpoint not in allowed:
                return redirect(url_for("change_password"))

    @app.after_request
    def secure_headers(response):
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.get("/health")
    def health():
        return "ok", 200

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("home"))

        error = None
        if request.method == "POST":
            require_csrf()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = db().execute("SELECT * FROM users WHERE email=? COLLATE NOCASE", (email,)).fetchone()

            if user and user["active"]:
                locked_until = parse_dt(user["locked_until"])
                if locked_until and locked_until > utc_now():
                    error = "Слишком много неудачных попыток. Попробуйте позже."
                elif check_password_hash(user["password_hash"], password):
                    db().execute(
                        "UPDATE users SET failed_attempts=0, locked_until=NULL, updated_at=? WHERE id=?",
                        (iso_now(), user["id"]),
                    )
                    db().commit()
                    session.clear()
                    session.permanent = True
                    session["user_id"] = user["id"]
                    session["csrf"] = secrets.token_urlsafe(24)
                    audit("login", target_user_id=user["id"])
                    if user["must_change_password"]:
                        return redirect(url_for("change_password"))
                    next_url = safe_next(request.args.get("next"))
                    return redirect(next_url or url_for("home"))
                else:
                    attempts = int(user["failed_attempts"] or 0) + 1
                    locked = None
                    if attempts >= 5:
                        locked = (utc_now() + timedelta(minutes=15)).isoformat()
                        attempts = 0
                    db().execute(
                        "UPDATE users SET failed_attempts=?, locked_until=?, updated_at=? WHERE id=?",
                        (attempts, locked, iso_now(), user["id"]),
                    )
                    db().commit()
                    error = "Неверный e-mail или пароль."
            else:
                error = "Неверный e-mail или пароль."

        return render_template("login.html", error=error, csrf=csrf_token())

    @app.post("/logout")
    @login_required
    def logout():
        require_csrf()
        audit("logout", target_user_id=g.user["id"])
        session.clear()
        return redirect(url_for("login"))

    @app.route("/change-password", methods=["GET", "POST"])
    @login_required
    def change_password():
        error = None
        if request.method == "POST":
            require_csrf()
            password = request.form.get("password", "")
            password2 = request.form.get("password2", "")
            if len(password) < 10:
                error = "Пароль должен содержать не менее 10 символов."
            elif password != password2:
                error = "Пароли не совпадают."
            else:
                db().execute(
                    "UPDATE users SET password_hash=?, must_change_password=0, updated_at=? WHERE id=?",
                    (generate_password_hash(password), iso_now(), g.user["id"]),
                )
                db().commit()
                audit("password_changed", target_user_id=g.user["id"])
                return redirect(url_for("home"))
        return render_template("change_password.html", error=error, csrf=csrf_token())

    @app.get("/")
    @login_required
    def home():
        if is_nn_only_user(g.user):
            return render_template(
                "nn_home.html",
                can_reports=has_nn_permission(g.user, "nn_reports"),
                can_upload=has_nn_permission(g.user, "nn_upload"),
                csrf=csrf_token(),
            )
        return render_home_for_user()

    @app.get("/nn/")
    @login_required
    def nn_home():
        if not has_any_nn_access(g.user):
            abort(403)
        return render_template(
            "nn_home.html",
            can_reports=has_nn_permission(g.user, "nn_reports"),
            can_upload=has_nn_permission(g.user, "nn_upload"),
            csrf=csrf_token(),
        )

    @app.get("/nn/reports/")
    @login_required
    def nn_reports():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_reports as nn_reports_module
        return nn_reports_module.reports_page()

    @app.get("/api/nn/reports/<report_key>")
    @login_required
    def nn_reports_api(report_key):
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_reports as nn_reports_module
        return nn_reports_module.api_report(report_key)

    @app.get("/nn/reports/export/<report_key>.xlsx")
    @login_required
    def nn_reports_export(report_key):
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_reports as nn_reports_module
        return nn_reports_module.export_report(report_key)

    @app.get("/nn/management/")
    @login_required
    def nn_management():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_management as nn_management_module
        return nn_management_module.management_page()

    @app.get("/nn/forecast/")
    @login_required
    def nn_forecast():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_forecast as nn_forecast_module
        return nn_forecast_module.forecast_page()

    @app.get("/api/nn/forecast/base")
    @login_required
    def nn_forecast_base():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_forecast as nn_forecast_module
        return nn_forecast_module.api_base()

    @app.get("/api/nn/management/compare")
    @login_required
    def nn_management_compare():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_management as nn_management_module
        return nn_management_module.api_compare()

    @app.get("/nn/graphics/")
    @login_required
    def nn_graphics():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_upload
        return render_template(
            "nn_graphics.html",
            clinics=nn_upload._clinic_rows(db()),
        )

    @app.get("/nn/bi/")
    @login_required
    def nn_bi():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_bi as nn_bi_module
        return nn_bi_module.bi_page()

    @app.get("/api/nn/bi/summary")
    @login_required
    def nn_bi_summary():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_bi as nn_bi_module
        return nn_bi_module.api_summary()

    @app.get("/api/nn/bi/relations")
    @login_required
    def nn_bi_relations():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_bi as nn_bi_module
        return nn_bi_module.api_relations()

    @app.get("/nn/bi/export.xlsx")
    @login_required
    def nn_bi_export():
        if not has_nn_permission(g.user, "nn_reports"):
            abort(403)
        import nn_bi as nn_bi_module
        return nn_bi_module.export_xlsx()

    @app.route("/nn/uploads/", methods=["GET", "POST"])
    @login_required
    def nn_uploads():
        if not has_nn_permission(g.user, "nn_upload"):
            abort(403)
        import nn_upload
        return nn_upload.handle_uploads_page()

    @app.route("/nn/uploads/plan/", methods=["GET", "POST"])
    @login_required
    def nn_upload_plan():
        if not has_nn_permission(g.user, "nn_upload"):
            abort(403)
        import nn_management as nn_management_module
        return nn_management_module.plan_page()

    @app.get("/api/me")
    @login_required
    def api_me():
        return jsonify(
            email=g.user["email"],
            full_name=g.user["full_name"],
            is_admin=bool(g.user["is_admin"]),
            permissions=sorted(user_permissions(g.user)),
        )

    @app.get("/assets/<path:filename>")
    @login_required
    def assets(filename):
        return send_from_directory(SITE_ROOT / "assets", filename)

    @app.get("/reports/")
    @permission_required("reports")
    def reports_index():
        return send_from_directory(SITE_ROOT / "reports", "index.html")

    @app.get("/reports/<path:filename>")
    @permission_required("reports")
    def reports_file(filename):
        return send_from_directory(SITE_ROOT / "reports", filename)

    @app.get("/knowledge/")
    @permission_required("knowledge")
    def knowledge_index():
        root = SITE_ROOT / "knowledge"
        if not (root / "index.html").exists():
            return "Раздел «База знаний» пока готовится.", 200
        return send_from_directory(root, "index.html")

    @app.get("/knowledge/<path:filename>")
    @permission_required("knowledge")
    def knowledge_file(filename):
        return send_from_directory(SITE_ROOT / "knowledge", filename)

    @app.get("/accounting/")
    @permission_required("accounting")
    def accounting_index():
        return render_template("accounting.html", title="УЧЕТ — AZ-BAZE",
                               sections=ACCOUNTING_SECTIONS, section_title=None)

    @app.get("/accounting/<section>/")
    @permission_required("accounting")
    def accounting_section(section):
        if section not in ACCOUNTING_SECTIONS:
            abort(404)
        title = ACCOUNTING_SECTIONS[section]
        return render_template("accounting.html", title=title + " — УЧЕТ — AZ-BAZE",
                               sections=ACCOUNTING_SECTIONS, section_title=title)

    @app.get("/section3/")
    @permission_required("section3")
    def section3():
        return "Раздел пока не создан.", 200

    @app.get("/section4/")
    @permission_required("section4")
    def section4():
        return "Раздел пока не создан.", 200

    @app.get("/section5/")
    @permission_required("section5")
    def section5():
        return "Раздел пока не создан.", 200

    @app.get("/admin")
    @admin_required
    def admin():
        users = db().execute("SELECT * FROM users ORDER BY full_name COLLATE NOCASE").fetchall()
        can_manage_nn = is_owner(g.user)
        perms = {
            row["id"]: sorted(
                user_permissions(row)
                if can_manage_nn
                else (user_permissions(row) - NN_PERMISSION_KEYS)
            )
            for row in users
        }
        if can_manage_nn:
            logs = db().execute(
                """
                SELECT a.*, au.full_name AS actor_name, tu.full_name AS target_name
                FROM audit_log a
                LEFT JOIN users au ON au.id=a.actor_user_id
                LEFT JOIN users tu ON tu.id=a.target_user_id
                ORDER BY a.id DESC LIMIT 30
                """
            ).fetchall()
        else:
            logs = db().execute(
                """
                SELECT a.*, au.full_name AS actor_name, tu.full_name AS target_name
                FROM audit_log a
                LEFT JOIN users au ON au.id=a.actor_user_id
                LEFT JOIN users tu ON tu.id=a.target_user_id
                WHERE COALESCE(a.action,'') NOT LIKE 'nn_%'
                  AND COALESCE(a.action,'') NOT LIKE '%Варикоза нет - KZ%'
                  AND COALESCE(a.details,'') NOT LIKE '%nn_reports%'
                  AND COALESCE(a.details,'') NOT LIKE '%nn_upload%'
                  AND COALESCE(a.details,'') NOT LIKE '%Варикоза нет - KZ%'
                ORDER BY a.id DESC LIMIT 30
                """
            ).fetchall()
        return render_template(
            "admin.html",
            users=users,
            perms=perms,
            sections=SECTIONS,
            survey_permission_options=SURVEY_PERMISSION_OPTIONS,
            nn_permission_options=NN_PERMISSION_OPTIONS if can_manage_nn else [],
            can_manage_nn=can_manage_nn,
            logs=logs,
            csrf=csrf_token(),
        )

    @app.route("/admin/users/new", methods=["GET", "POST"])
    @admin_required
    def admin_new_user():
        error = None
        if request.method == "POST":
            require_csrf()
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            if OWNER_EMAIL and email == OWNER_EMAIL and not is_owner(g.user):
                abort(403)
            is_admin = 1 if request.form.get("is_admin") == "1" else 0
            permissions = selected_permissions(
                include_nn=is_owner(g.user), include_clinical=is_owner(g.user))
            if not full_name or not valid_email(email):
                error = "Укажите ФИО и корректный e-mail."
            elif db().execute("SELECT 1 FROM users WHERE email=? COLLATE NOCASE", (email,)).fetchone():
                error = "Пользователь с таким e-mail уже существует."
            else:
                temp_password = secrets.token_urlsafe(10)
                now = iso_now()
                cur = db().execute(
                    """
                    INSERT INTO users(email, full_name, password_hash, is_admin, active, must_change_password, created_at, updated_at)
                    VALUES(?,?,?,?,1,1,?,?)
                    """,
                    (email, full_name, generate_password_hash(temp_password), is_admin, now, now),
                )
                user_id = cur.lastrowid
                set_permissions(user_id, permissions, allow_clinical=is_owner(g.user))
                db().commit()
                audit("user_created", target_user_id=user_id, details=f"admin={is_admin}; permissions={','.join(sorted(permissions))}")
                return render_template(
                    "temp_password.html",
                    full_name=full_name,
                    email=email,
                    temp_password=temp_password,
                    login_url=request.url_root.rstrip("/") + url_for("login"),
                )
        return render_template(
            "user_form.html",
            title="Новый пользователь",
            user=None,
            current_permissions=set(),
            sections=SECTIONS,
            survey_permission_options=SURVEY_PERMISSION_OPTIONS,
            nn_permission_options=NN_PERMISSION_OPTIONS if is_owner(g.user) else [],
            can_manage_nn=is_owner(g.user),
            can_manage_clinical=is_owner(g.user),
            error=error,
            csrf=csrf_token(),
        )

    @app.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
    @admin_required
    def admin_edit_user(user_id):
        user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            abort(404)
        if not is_owner(g.user) and protected_admin_target(user):
            abort(403)
        error = None
        if request.method == "POST":
            require_csrf()
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            if OWNER_EMAIL and email == OWNER_EMAIL and not is_owner(g.user):
                abort(403)
            is_admin = 1 if request.form.get("is_admin") == "1" else 0
            active = 1 if request.form.get("active") == "1" else 0
            permissions = selected_permissions(
                include_nn=is_owner(g.user), include_clinical=is_owner(g.user))
            if not is_owner(g.user):
                permissions |= explicit_permissions(user_id) & (NN_PERMISSION_KEYS | {'admins_reopen'} |
                                                                      clinical_rights.CLINICAL_PERMISSION_KEYS)

            if user_id == g.user["id"] and (not is_admin or not active):
                error = "Нельзя снять права администратора или отключить собственную учётную запись."
            elif not full_name or not valid_email(email):
                error = "Укажите ФИО и корректный e-mail."
            elif db().execute(
                "SELECT 1 FROM users WHERE email=? COLLATE NOCASE AND id<>?",
                (email, user_id),
            ).fetchone():
                error = "Пользователь с таким e-mail уже существует."
            else:
                db().execute(
                    "UPDATE users SET email=?, full_name=?, is_admin=?, active=?, updated_at=? WHERE id=?",
                    (email, full_name, is_admin, active, iso_now(), user_id),
                )
                set_permissions(user_id, permissions, allow_clinical=is_owner(g.user))
                db().commit()
                audit("user_updated", target_user_id=user_id, details=f"admin={is_admin}; active={active}; permissions={','.join(sorted(permissions))}")
                return redirect(url_for("admin"))

        return render_template(
            "user_form.html",
            title="Права пользователя",
            user=user,
            current_permissions=user_permissions(user),
            sections=SECTIONS,
            survey_permission_options=SURVEY_PERMISSION_OPTIONS,
            nn_permission_options=NN_PERMISSION_OPTIONS if is_owner(g.user) else [],
            can_manage_nn=is_owner(g.user),
            can_manage_clinical=is_owner(g.user),
            error=error,
            csrf=csrf_token(),
        )

    @app.post("/admin/users/<int:user_id>/reset-password")
    @admin_required
    def admin_reset_password(user_id):
        require_csrf()
        user = db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            abort(404)
        if not is_owner(g.user) and protected_admin_target(user):
            abort(403)
        temp_password = secrets.token_urlsafe(10)
        db().execute(
            "UPDATE users SET password_hash=?, must_change_password=1, failed_attempts=0, locked_until=NULL, updated_at=? WHERE id=?",
            (generate_password_hash(temp_password), iso_now(), user_id),
        )
        db().commit()
        audit("password_reset", target_user_id=user_id)
        return render_template(
            "temp_password.html",
            full_name=user["full_name"],
            email=user["email"],
            temp_password=temp_password,
            login_url=request.url_root.rstrip("/") + url_for("login"),
        )

    control_center.register(app, db, is_owner, login_required, require_csrf, csrf_token)
    personal_credentials.register(app)
    medical_supplies.register(app, db, permission_required, require_csrf, csrf_token, user_permissions)
    ztl.register(app, db, permission_required, require_csrf, csrf_token, user_permissions)
    ztl_control.register(app, db, permission_required, require_csrf, csrf_token, user_permissions)
    financial_model.register(app, db, permission_required, require_csrf, csrf_token, user_permissions)
    return app


def db():
    if "db" not in g:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        g.db = conn
    return g.db


def init_db_file(path=None):
    target = Path(path or DB_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.executescript(SCHEMA)
    personal_credentials.init_schema(conn)
    access_groups.init_schema(conn)
    medical_supplies.init_schema(conn)
    ztl.init_schema(conn)
    financial_model.init_schema(conn)
    conn.commit()
    conn.close()


def csrf_token():
    token = session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(24)
        session["csrf"] = token
    return token


def require_csrf():
    sent = request.form.get("csrf", "")
    expected = session.get("csrf", "")
    if not expected or not secrets.compare_digest(sent, expected):
        abort(400)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login", next=request.path))
        if not g.user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def permission_required(section):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login", next=request.path))
            if section not in user_permissions(g.user):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def explicit_permissions(user_id):
    rows = db().execute("SELECT section FROM permissions WHERE user_id=?", (user_id,)).fetchall()
    return {row["section"] for row in rows if row["section"] in SECTION_KEYS}


def is_owner(user):
    return bool(user and OWNER_EMAIL and str(user["email"]).strip().lower() == OWNER_EMAIL)


def _schema_has_active_enum_check(ddl, column, permitted):
    """Match the canonical CHECK expression as SQL tokens, never as raw text.

    SQL comments, quoted identifiers and string literals are indivisible
    tokens. They cannot masquerade as an executable CHECK declaration.
    Runtime SQLite enforcement is independently verified below.
    """
    token_pattern = re.compile(
        r"(?P<space>\s+)"
        r"|(?P<comment>--[^\n]*|/\*[\s\S]*?\*/)"
        r"|(?P<string>'(?:''|[^'])*')"
        r'|(?P<quoted>"(?:""|[^"])*"|\[(?:[^\]])*\]|\x60(?:\x60\x60|[^\x60])*\x60)'
        r"|(?P<word>[A-Za-z_][A-Za-z_0-9]*)"
        r"|(?P<punct>[(),])"
        r"|(?P<other>.)"
    )
    tokens = []
    for match in token_pattern.finditer(ddl):
        kind, token = match.lastgroup, match.group()
        if kind in ("space", "comment"):
            continue
        if kind == "string":
            tokens.append(("string", token[1:-1].replace("''", "'").lower()))
        elif kind == "word":
            tokens.append(token.upper())
        elif kind == "punct":
            tokens.append(token)
        else:
            tokens.append(("quoted_or_other", token))

    required = ["CHECK", "(", column.upper(), "IN", "("]
    for index, value in enumerate(permitted):
        if index:
            required.append(",")
        required.append(("string", value))
    required.extend((")", ")"))
    return any(
        tokens[position:position + len(required)] == required
        for position in range(len(tokens) - len(required) + 1)
    )


def _verify_clinical_acl_schema(source):
    """Require the actual AZ-CP-001 identity/ACL schema before accepting no grants.

    Merely being able to SELECT actor_id is insufficient: a truncated or
    constraint-free database can otherwise make an account falsely unprotected.
    Validate both full table shapes and the identity/ACL integrity constraints.
    This is strictly READ-ONLY, including all PRAGMA calls.
    """
    expected = {
        "cp_cases": (
            ("id", "TEXT", 0, None, 1),
            ("scope_key", "TEXT", 1, None, 0),
            ("case_code", "TEXT", 1, None, 0),
            ("doctor_label", "TEXT", 1, None, 0),
            ("exam_type", "TEXT", 1, None, 0),
            ("description", "TEXT", 1, "''", 0),
            ("created_by", "INTEGER", 1, None, 0),
            ("created_at", "TEXT", 1, None, 0),
        ),
        "cp_access": (
            ("case_id", "TEXT", 1, None, 1),
            ("actor_id", "INTEGER", 1, None, 2),
            ("capability", "TEXT", 1, None, 3),
        ),
    }
    schema = {}
    for table, definition in expected.items():
        rows = source.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchall()
        if len(rows) != 1 or not isinstance(rows[0][0], str):
            abort(403)
        schema[table] = rows[0][0]
        columns = source.execute(f'PRAGMA table_info("{table}")').fetchall()
        observed = tuple(
            (row[1], str(row[2]).upper(), row[3], row[4], row[5])
            for row in columns
        )
        if observed != definition:
            abort(403)

    # Canonical active CHECK tokens must exist outside SQL comments and
    # quoted literals. A semantic probe below separately confirms enforcement.
    if not _schema_has_active_enum_check(
        schema["cp_cases"], "exam_type",
        ("functional", "before_after", "timeline"),
    ):
        abort(403)
    if not _schema_has_active_enum_check(
        schema["cp_access"], "capability",
        ("view", "edit", "export", "manage"),
    ):
        abort(403)
    foreign = source.execute('PRAGMA foreign_key_list("cp_access")').fetchall()
    if len(foreign) != 1 or (
        foreign[0][2], foreign[0][3], foreign[0][4]
    ) != ("cp_cases", "case_id", "id"):
        abort(403)

    def has_unique_columns(table, names):
        for index in source.execute(f'PRAGMA index_list("{table}")').fetchall():
            if index[2] != 1 or index[4] != 0:
                continue
            index_name = index[1].replace('"', '""')
            columns = source.execute(
                f'PRAGMA index_info("{index_name}")'
            ).fetchall()
            if tuple(column[2] for column in columns) == names:
                return True
        return False

    if not has_unique_columns("cp_cases", ("scope_key", "case_code")):
        abort(403)
    if not has_unique_columns("cp_access", ("case_id", "actor_id", "capability")):
        abort(403)

    # Recreate only the two observed CREATE TABLE statements in a disposable
    # IN-MEMORY SQLite database. Never insert into the read-only clinical DB.
    # SQLite must enforce each enum on a real INSERT, not merely display a
    # CHECK-looking comment, quoted literal, or always-true expression.
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("PRAGMA foreign_keys=ON")
        probe.execute("PRAGMA ignore_check_constraints=OFF")
        for table in ("cp_cases", "cp_access"):
            # sqlite3.execute accepts exactly one statement, not a script.
            probe.execute(schema[table])

        case_insert = (
            "INSERT INTO cp_cases("
            "id,scope_key,case_code,doctor_label,exam_type,created_by,created_at"
            ") VALUES(?,?,?,?,?,?,?)"
        )
        for index, exam in enumerate(("functional", "before_after", "timeline")):
            probe.execute(case_insert, (
                f"schema-check-case-{index}", "test-scope",
                f"schema-check-code-{index}", "Synthetic doctor",
                exam, 1, "2026-01-01",
            ))

        acl_insert = (
            "INSERT INTO cp_access(case_id,actor_id,capability) VALUES(?,?,?)"
        )
        for index, capability in enumerate(("view", "edit", "export", "manage")):
            probe.execute(acl_insert, ("schema-check-case-0", index + 10, capability))

        def rejects_invalid_with_check(query, parameters):
            try:
                probe.execute(query, parameters)
            except sqlite3.IntegrityError as error:
                return "check constraint failed" in str(error).lower()
            return False

        if not rejects_invalid_with_check(case_insert, (
            "schema-check-invalid", "test-scope", "schema-check-invalid",
            "Synthetic doctor", "__invalid_exam_type__", 1, "2026-01-01",
        )):
            abort(403)
        if not rejects_invalid_with_check(acl_insert, (
            "schema-check-case-0", 99, "__invalid_capability__",
        )):
            abort(403)
    except sqlite3.Error:
        # Cannot prove mandatory CHECK semantics: protected account.
        abort(403)
    finally:
        probe.close()


def has_protected_clinical_case_access(user_id):
    """Read the real case ACL through an isolated, read-only clinical database.

    The private database path comes exclusively from trusted server settings.
    Missing/unreadable/invalid configuration MUST deny ordinary administrator
    identity edits and password resets; a missing source cannot mean 'no ACL'.
    The database is never created, attached to auth.db, or written here.
    """
    if type(user_id) is not int or user_id <= 0:
        abort(403)
    configured = os.environ.get("AZBAZE_CLINICAL_CASE_DB", "").strip()
    if not configured:
        abort(403)
    source = None
    try:
        private_file = Path(configured)
        if not private_file.is_absolute() or private_file.is_symlink():
            abort(403)
        private_file = private_file.resolve(strict=True)
        if not private_file.is_file():
            abort(403)
        auth_file = DB_PATH.resolve(strict=True)
        private_stat, auth_stat = private_file.stat(), auth_file.stat()
        if (private_stat.st_dev, private_stat.st_ino) == (auth_stat.st_dev, auth_stat.st_ino):
            abort(403)
        source = sqlite3.connect(private_file.as_uri() + "?mode=ro",
                                 uri=True, timeout=1.0)
        source.execute("PRAGMA query_only=ON")
        if source.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name IN ('users','permissions') LIMIT 1"
        ).fetchone():
            abort(403)
        _verify_clinical_acl_schema(source)
        # Each capability is a genuine cp_access row tied to a real case.
        # ALL case grants count as sensitive, including view-only grants.
        row = source.execute(
            "SELECT 1 FROM cp_access AS a "
            "JOIN cp_cases AS c ON c.id=a.case_id "
            "WHERE a.actor_id=? AND a.capability IN ('view','edit','export','manage') "
            "LIMIT 1", (user_id,),
        ).fetchone()
        return row is not None
    except (OSError, sqlite3.Error, ValueError) as exc:
        # Never turn a clinical ACL backend outage into an account-takeover path.
        abort(403)
    finally:
        if source is not None:
            source.close()


def protected_admin_target(user):
    """Protect account identity and passwords based on ALL clinical grants."""
    return bool(
        user and (
            is_owner(user)
            or control_center.protected_user(db(), user["id"])
            or bool(
                explicit_permissions(user["id"])
                & ({"admins_reopen"} | clinical_rights.CLINICAL_PERMISSION_KEYS)
            )
            or has_protected_clinical_case_access(user["id"])
        )
    )


def user_permissions(user):
    explicit = explicit_permissions(user["id"])
    if bool(user["is_admin"]):
        # Sensitive survey capabilities are never granted merely by is_admin.
        permissions = (set(SECTION_KEYS) - EXPLICIT_PERMISSION_KEYS) | (explicit & EXPLICIT_PERMISSION_KEYS)
    else:
        permissions = explicit
    # «surveys» is a virtual section-access permission derived from either granular capability.
    if permissions & SURVEY_PERMISSION_KEYS:
        permissions.add("surveys")
    return permissions


def has_nn_permission(user, permission):
    return permission in NN_PERMISSION_KEYS and (is_owner(user) or permission in user_permissions(user))


def has_any_nn_access(user):
    return is_owner(user) or bool(user_permissions(user) & NN_PERMISSION_KEYS)


def is_nn_only_user(user):
    if not user or is_owner(user):
        return False
    permissions = user_permissions(user)
    return bool(permissions & NN_PERMISSION_KEYS) and not bool(permissions - NN_PERMISSION_KEYS)


def set_permissions(user_id, permissions, *, allow_clinical=False):
    """Ordinary admins cannot give or silently erase sensitive clinical rights."""
    clean = set(permissions) & SECTION_KEYS
    previous_clinical = explicit_permissions(user_id) & clinical_rights.CLINICAL_PERMISSION_KEYS
    if allow_clinical:
        actor = getattr(g, "user", None)
        if not is_owner(actor) or actor["active"] != 1 or actor["must_change_password"] != 0:
            abort(403)
        if (clean & clinical_rights.CLINICAL_PERMISSION_KEYS) - previous_clinical:
            target = db().execute("SELECT active FROM users WHERE id=?", (user_id,)).fetchone()
            if target is None or target["active"] != 1:
                abort(403)
    else:
        clean = clinical_rights.ordinary_permissions_with_preserved_clinical(
            clean, previous_clinical)

    db().execute("DELETE FROM permissions WHERE user_id=?", (user_id,))
    db().executemany(
        "INSERT INTO permissions(user_id, section) VALUES(?,?)",
        [(user_id, section) for section in sorted(clean)],
    )
    changed = (clean & clinical_rights.CLINICAL_PERMISSION_KEYS) != previous_clinical
    if changed:
        # Atomic with the right itself; no secret values or patient data in logs.
        db().execute(
            "INSERT INTO audit_log(actor_user_id,action,target_user_id,details,created_at) "
            "VALUES(?,?,?,?,?)",
            (g.user["id"],
             "clinical_create_granted" if clinical_rights.CLINICAL_CREATE_PERMISSION in clean
             else "clinical_create_revoked", user_id, "explicit=1", iso_now()),
        )


def selected_permissions(include_nn=False, include_clinical=False):
    allowed = set(SECTION_KEYS)
    if not include_nn:
        allowed -= NN_PERMISSION_KEYS
    if include_clinical:
        if not is_owner(getattr(g, "user", None)):
            abort(403)
    else:
        allowed -= clinical_rights.CLINICAL_PERMISSION_KEYS
    if not is_owner(getattr(g, "user", None)):
        allowed.discard("admins_reopen")
    return {key for key in allowed if request.form.get(f"perm_{key}") == "1"}


def audit(action, target_user_id=None, details=None):
    actor = g.user["id"] if getattr(g, "user", None) else None
    db().execute(
        "INSERT INTO audit_log(actor_user_id, action, target_user_id, details, created_at) VALUES(?,?,?,?,?)",
        (actor, action, target_user_id, details, iso_now()),
    )
    db().commit()


def valid_email(email):
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email or ""))


def safe_next(value):
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return None


def render_home_for_user():
    index_path = SITE_ROOT / "index.html"
    if not index_path.exists():
        abort(404)
    html = index_path.read_text(encoding="utf-8")
    # Normalize the static AZ-BAZE navigation before permission filtering/injection.
    html = html.replace('href="../reports/"', 'href="/reports/"')
    html = html.replace('href="#knowledge"', 'href="/knowledge/"')
    html = html.replace('src="../assets/', 'src="/assets/')
    perms = user_permissions(g.user)

    # Protected clinical site navigation is available only after the actual
    # secure server Blueprint has been mounted. No owner/admin bypass.
    if app.extensions.get("az_cp_protected_mounted"):
        from clinical_presentations.site_mount import inject_home_clinical_link
        creator = (clinical_rights.CLINICAL_CREATE_PERMISSION
                   in explicit_permissions(g.user["id"]))
        case_grant = False
        if not creator:
            try:
                case_grant = has_protected_clinical_case_access(g.user["id"])
            except HTTPException:
                # A missing/invalid protected case DB may never grant access.
                case_grant = False
        html = inject_home_clinical_link(
            html, mounted=True, can_access=creator or case_grant,
        )

    mapping = {
        "reports": r'<a class="menu-btn active" href="/reports/">Отчёты</a>',
        "knowledge": r'<a class="menu-btn active" href="/knowledge/" id="knowledge">База знаний</a>',
        "section3": r'<div class="menu-btn placeholder" aria-disabled="true">Раздел в разработке</div>',
        "section4": r'<div class="menu-btn placeholder" aria-disabled="true">Раздел в разработке</div>',
        "section5": r'<div class="menu-btn placeholder" aria-disabled="true">Раздел в разработке</div>',
    }

    accounting_link = '<a class="menu-btn active" href="/accounting/" id="accounting">УЧЕТ</a>'
    if "accounting" in perms and accounting_link not in html:
        html = html.replace("</nav>", accounting_link + "\n</nav>", 1)

    survey_link = r'<a class="menu-btn active" href="/surveys/" id="surveys">Опросы</a>'
    knowledge_link = mapping["knowledge"]
    if "surveys" in perms and survey_link not in html:
        html = html.replace(knowledge_link, knowledge_link + "\n" + survey_link, 1)

    for key, fragment in mapping.items():
        if key not in perms:
            html = html.replace(fragment, "")

    if has_any_nn_access(g.user):
        nn_link = '<a class="menu-btn active" href="/nn/" id="nn-private">Варикоза нет - KZ</a>'
        if nn_link not in html:
            html = html.replace("</nav>", nn_link + "\n</nav>", 1)

    if control_center.has_access(db(),g.user,is_owner):
        html = html.replace("</nav>", '<a class="menu-btn active" href="/control/" id="control">Контроль</a>\n</nav>', 1)

    admin_link = ""
    if g.user["is_admin"]:
        admin_link = '<a href="/admin" style="position:fixed;right:18px;bottom:18px;z-index:50;padding:9px 13px;border:1px solid rgba(181,150,98,.42);border-radius:9px;background:#faf7f1;color:#354039;text-decoration:none;font:600 12px Montserrat,Arial,sans-serif">Управление доступом</a>'
    mobile_logout_style = '<style id="az-home-mobile-controls">@media(max-width:700px){.az-home-logout{display:none!important}}</style>'
    logout_form = f'<form class="az-home-logout" method="post" action="/logout" style="position:fixed;left:18px;bottom:18px;z-index:50"><input type="hidden" name="csrf" value="{csrf_token()}"><button type="submit" style="padding:9px 13px;border:1px solid rgba(181,150,98,.42);border-radius:9px;background:#faf7f1;color:#354039;font:600 12px Montserrat,Arial,sans-serif;cursor:pointer">Выйти</button></form>'
    html = html.replace("</head>", mobile_logout_style + "</head>", 1)
    html = html.replace("</body>", admin_link + logout_form + "</body>")
    return html


app = create_app()
