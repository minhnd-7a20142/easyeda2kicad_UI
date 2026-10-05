from __future__ import annotations

import re
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from altium_lcsc_importer import LibraryImporter

from .config import Settings
from .git_sync import LibraryGitSync
from .jobs import ImportRequest, JobRunner, JobStore
from .security import LoginLimiter, csrf_token, login_required, verify_csrf


LCSC_PATTERN = re.compile(r"^C\d{1,20}$", re.IGNORECASE)


def create_app(settings: Settings | None = None, *, importer=None, start_worker: bool = True) -> Flask:
    settings = settings or Settings.from_environment()
    settings.validate()

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=settings.cookie_secure,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
        TRUSTED_HOSTS=list(settings.trusted_hosts),
    )
    app.jinja_env.globals["csrf_token"] = csrf_token

    importer = importer or LibraryImporter()
    store = JobStore(settings.data_dir / "jobs.sqlite3")
    sync = LibraryGitSync(settings, importer)
    runner = JobRunner(store, sync.import_and_push)
    if start_worker:
        runner.start()
    limiter = LoginLimiter()
    app.extensions.update(job_store=store, job_runner=runner, settings=settings)

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = ""
        if request.method == "POST":
            verify_csrf()
            key = request.remote_addr or "unknown"
            if not limiter.allow(key):
                return render_template("login.html", error="Thử lại sau 5 phút."), 429
            valid_user = request.form.get("username", "") == settings.username
            valid_password = check_password_hash(
                settings.password_hash, request.form.get("password", "")
            )
            if valid_user and valid_password:
                limiter.clear(key)
                session.clear()
                session["authenticated"] = True
                session["username"] = settings.username
                csrf_token()
                return redirect(url_for("index"))
            limiter.failure(key)
            error = "Tên đăng nhập hoặc mật khẩu không đúng."
        return render_template("login.html", error=error)

    @app.post("/logout")
    @login_required
    def logout():
        verify_csrf()
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @login_required
    def index():
        return render_template(
            "index.html",
            username=session.get("username"),
            source_code_url=settings.source_code_url,
        )

    @app.post("/api/search")
    @login_required
    def search():
        verify_csrf()
        payload = request.get_json(silent=True) or {}
        query = str(payload.get("query", "")).strip()
        if not query or len(query) > 100:
            abort(400, "LCSC Part # hoặc MPN không hợp lệ")
        results = importer.search(query)
        return jsonify(
            results=[
                {
                    "lcsc": item.lcsc,
                    "mpn": item.mpn,
                    "manufacturer": item.manufacturer,
                    "package": item.package,
                    "description": item.description,
                    "stock": item.stock,
                }
                for item in results[:50]
            ]
        )

    @app.post("/api/import")
    @login_required
    def import_component():
        verify_csrf()
        payload = request.get_json(silent=True) or {}
        lcsc = str(payload.get("lcsc", "")).strip().upper()
        duplicate_mode = str(payload.get("duplicate_mode", "skip"))
        if not LCSC_PATTERN.fullmatch(lcsc):
            abort(400, "LCSC Part # không hợp lệ")
        if duplicate_mode not in {"skip", "rename"}:
            abort(400, "Chế độ trùng không hợp lệ")
        job_id = runner.submit(
            ImportRequest(
                lcsc=lcsc,
                duplicate_mode=duplicate_mode,
                include_3d=bool(payload.get("include_3d", True)),
            )
        )
        return jsonify(job_id=job_id, status="queued"), 202

    @app.get("/api/jobs")
    @login_required
    def jobs():
        return jsonify(jobs=store.recent())

    return app
