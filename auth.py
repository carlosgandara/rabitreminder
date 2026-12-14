"""Adapted from carlosgandara/python-flask-jwt-auth (76cc638)."""

from datetime import datetime, timedelta, UTC
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest
import json
import re
from secrets import token_urlsafe
from time import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4
from dashboard_time import dashboard_zone
import bcrypt
import jwt
from flask import (
    Blueprint, abort, current_app, g, jsonify, redirect, render_template,
    request, session, url_for,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from models import AccountToken, AuthAttempt, LoginSession, NeonIdentity, PolicyAcceptance, User, db


auth = Blueprint("auth", __name__)
ACCESS_AGE = timedelta(minutes=5)
REFRESH_AGE = timedelta(days=30)
VERIFICATION_AGE = timedelta(hours=1)
AUTH_WINDOW_SECONDS = 15 * 60
ACCOUNT_FAILURE_LIMIT = 5
TERMS_VERSION = "1.0"
PRIVACY_VERSION = "1.0"
def utcnow():
    return datetime.now(UTC).replace(tzinfo=None)


def digest(value):
    return sha256(value.encode()).hexdigest()


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = token_urlsafe(32)
    return session["csrf_token"]


def policy_error(fields=None):
    fields = request.form if fields is None else fields
    if (fields.get("terms_version"), fields.get("privacy_version")) != (TERMS_VERSION, PRIVACY_VERSION):
        return "Review the current Terms of Service and Privacy Policy and try again."
    if fields.get("age_confirmed") != "1" or fields.get("policy_agreed") != "1":
        return "Confirm that you are 18 or older and agree to the terms before continuing."
    return None


def record_policy_acceptance(user_id):
    insert = postgres_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
    acceptance = insert(PolicyAcceptance).values(
        user_id=user_id, terms_version=TERMS_VERSION, privacy_version=PRIVACY_VERSION, accepted_at=utcnow(),
    )
    db.session.execute(acceptance.on_conflict_do_nothing())


def sign_access(login):
    return jwt.encode(
        {"sub": str(login.user_id), "sid": login.id, "exp": utcnow() + ACCESS_AGE},
        current_app.config["JWT_SECRET_KEY"], algorithm="HS256",
    )


def set_auth_cookies(response, tokens):
    secure = current_app.config["COOKIE_SECURE"]
    for name, value, age in zip(("access_token", "refresh_token"), tokens, (ACCESS_AGE, REFRESH_AGE)):
        response.set_cookie(
            name, value, max_age=int(age.total_seconds()), httponly=True,
            secure=secure, samesite="Lax", path="/",
        )
    return response


def get_login():
    token = request.cookies.get("access_token", "")
    try:
        payload = jwt.decode(
            token, current_app.config["JWT_SECRET_KEY"], algorithms=["HS256"],
            options={"require": ["sub", "sid", "exp"]},
        )
    except jwt.InvalidTokenError:
        payload = None
    now = utcnow()
    if payload:
        login = db.session.get(LoginSession, payload["sid"])
        if login and str(login.user_id) == payload["sub"] and login.expires_at > now:
            return login

    refresh = request.cookies.get("refresh_token", "")
    session_id, separator, secret = refresh.partition(".")
    if not separator or len(session_id) != 32 or len(secret) > 64:
        return None
    new_secret = token_urlsafe(32)
    updated = LoginSession.query.filter(
        LoginSession.id == session_id, LoginSession.refresh_digest == digest(secret),
        LoginSession.expires_at > now,
    ).update({"refresh_digest": digest(new_secret)})
    if not updated:
        db.session.rollback()
        return None
    login = db.session.get(LoginSession, session_id)
    g.rotated_tokens = (sign_access(login), f"{login.id}.{new_secret}")
    db.session.commit()
    return login


def install_auth(app):
    app.register_blueprint(auth)
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def authenticate_request():
        if request.method == "POST":
            supplied = request.headers.get("X-CSRF-Token", "") or request.form.get("csrf_token", "") or request.form.get("token", "")
            expected = session.get("csrf_token", "")
            if not expected or not compare_digest(supplied.encode(), expected.encode()):
                abort(400, "Invalid form token. Reload the page and try again.")
        if not request.endpoint or request.endpoint in ("static", "health") or request.endpoint.startswith("auth."):
            return None
        login = get_login()
        if login:
            g.uid = g.user_id = login.user_id
            owner = db.session.get(User, g.uid)
            if not owner or not owner.verified:
                return signed_out_response()
            if "tz" in request.args or "offset" in request.args:
                g.zone, label, session["browser_zone"] = dashboard_zone(
                    request.args.get("tz"), request.args.get("offset", 0, type=int))
            else:
                saved = session.get("browser_zone", {"tz": owner.zone})
                g.zone, label, _ = dashboard_zone(saved.get("tz"), saved.get("offset", 0))
            g.user = dict(email=owner.email, zone=label, version=owner.version)
            g.login_id = login.id
            if not db.session.get(PolicyAcceptance, (login.user_id, TERMS_VERSION, PRIVACY_VERSION)):
                if request.is_json:
                    return jsonify(error="Review the account terms to continue.",
                                   policy_url=url_for("auth.accept_policies")), 403
                return redirect(url_for("auth.accept_policies"), code=303)
            db.session.remove()
            return None
        if request.is_json:
            return jsonify(error="Sign in to continue."), 401
        return redirect(url_for("auth.login"), code=303)

    @app.after_request
    def apply_auth_headers(response):
        if g.get("rotated_tokens") and not g.get("signed_out"):
            set_auth_cookies(response, g.rotated_tokens)
        if request.endpoint and request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response


def record_auth_attempt(key, window):
    insert = postgres_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
    attempt = insert(AuthAttempt).values(key=key, window=window, count=1)
    count = db.session.execute(attempt.on_conflict_do_update(
        index_elements=["key"],
        set_={
            "window": window,
            "count": db.case((AuthAttempt.window == window, AuthAttempt.count + 1), else_=1),
        },
    ).returning(AuthAttempt.count)).scalar_one()
    return count


def throttle():
    key = digest(f"{request.endpoint}:{request.remote_addr}")
    window = int(time() // AUTH_WINDOW_SECONDS)
    count = record_auth_attempt(key, window)
    AuthAttempt.query.filter(AuthAttempt.window < window - 1).delete()
    db.session.commit()
    if count > 20:
        abort(429, "Too many attempts. Try again in 15 minutes.")


def send_email(email, subject, message, endpoint, token):
    if not current_app.config["BREVO_API_KEY"] or not current_app.config["EMAIL_FROM"]:
        raise ValueError("Email delivery is not configured.")
    link = current_app.config["BASE_URL"] + url_for(endpoint) + "?" + urlencode({"token": token})
    email_body = {
        "sender": {"email": current_app.config["EMAIL_FROM"], "name": "Rabbit Reminder"},
        "to": [{"email": email}], "subject": subject, "textContent": f"{message}\n\n{link}",
    }
    if endpoint == "auth.verify_email":
        email_body["htmlContent"] = render_template("verify_email_message.html", link=link)
    payload = json.dumps(email_body).encode()
    req = Request(
        "https://api.brevo.com/v3/smtp/email", data=payload,
        headers={"api-key": current_app.config["BREVO_API_KEY"], "Content-Type": "application/json"},
    )
    with urlopen(req, timeout=10):
        pass


def email_token(user, purpose, age, subject, message, endpoint):
    AccountToken.query.filter_by(user_id=user.id, purpose=purpose).delete()
    raw = token_urlsafe(32)
    db.session.add(AccountToken(digest=digest(raw), user_id=user.id, purpose=purpose, expires_at=utcnow() + age))
    email = user.email
    db.session.commit()
    try:
        send_email(email, subject, message, endpoint, raw)
    except HTTPError as error:
        try:
            details = json.loads(error.read(8192))
            code = details.get("code", "")
            message = str(details.get("message", "")).lower()
        except (OSError, ValueError, AttributeError):
            code, message = "", ""
        category = "api_rejection"
        if "ip address" in message or "unrecognised ip" in message or "unrecognized ip" in message:
            category = "ip_restriction"
        elif code == "permission_denied":
            category = "permission_denied"
        elif "sender" in message:
            category = "sender_rejected"
        current_app.logger.warning("Brevo rejected account email (HTTP %s, %s).", error.code, category)
        return False
    except OSError as error:
        current_app.logger.warning("Brevo account email connection failed (%s).", type(error).__name__)
        return False
    except ValueError:
        current_app.logger.warning("Brevo account email settings are incomplete or invalid.")
        return False
    return True


def render_form(mode, message=None, status=200, *, check_email=False):
    return render_template("account.html", mode=mode, message=message,
                           form_status=status, check_email=check_email,
                           terms_version=TERMS_VERSION, privacy_version=PRIVACY_VERSION), status


@auth.get("/terms")
def terms():
    return render_template("terms.html", version=TERMS_VERSION)


@auth.get("/privacy")
def privacy():
    return render_template("privacy.html", version=PRIVACY_VERSION)


@auth.route("/accept-policies", methods=["GET", "POST"])
def accept_policies():
    login_session = get_login()
    if not login_session:
        return redirect(url_for("auth.login"), code=303)
    if db.session.get(PolicyAcceptance, (login_session.user_id, TERMS_VERSION, PRIVACY_VERSION)):
        return redirect(url_for("home"), code=303)
    if request.method == "POST":
        if error := policy_error():
            return render_form("Review account terms", error, 400)
        record_policy_acceptance(login_session.user_id)
        db.session.commit()
        return redirect(url_for("home"), code=303)
    return render_form("Review account terms")


def password_error(password):
    if len(password) < 8:
        return "Your password is too short. Use at least 8 letters, numbers, or symbols."
    if len(password.encode()) > 72:
        return "Your password is too long. Try a shorter one."
    if not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
        return "Add a big letter like A and a number like 2."
    if not any(c in "!@#$%^&*()_-+=<>?/" for c in password):
        return "Add a symbol like ! or #."
    return None


def password_matches(user, password):
    encoded = password.encode()
    return user is not None and len(encoded) <= 72 and bcrypt.checkpw(encoded, user.password_hash.encode())


def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


@auth.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_form("Register")
    if not current_app.config["MAIL_ENABLED"]:
        return render_form("Register", "Email registration is unavailable. Use Google or try later.", 503)
    throttle()
    if error := policy_error():
        return render_form("Register", error, 400)
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    error = password_error(password)
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        error = "Enter a valid email address."
    if error:
        return render_form("Register", error, 400)
    password_hash = hash_password(password)
    insert = postgres_insert if db.engine.dialect.name == "postgresql" else sqlite_insert
    record = insert(User).values(email=email, password_hash=password_hash, verified=False, accepted=int(time()))
    user_id = db.session.execute(record.on_conflict_do_update(
        index_elements=["email"], set_={"password": password_hash},
        where=User.verified.is_(False),
    ).returning(User.id)).scalar_one_or_none()
    if user_id is not None:
        record_policy_acceptance(user_id)
        user = db.session.get(User, user_id)
        if not email_token(user, "verify", VERIFICATION_AGE, "Verify your email for Rabbit Reminder",
                           "Welcome to Rabbit Reminder! Open the link below to verify your email. "
                           "The link works for 1 hour. If it expires, register again to get a new one. "
                           "If you didn’t sign up, you can ignore this email.", "auth.verify_email"):
            return render_form("Register", "Email delivery failed. Submit the form again to retry.", 503)
    return render_form("Sign in", "Check your email and tap Verify my email. The link works for 1 hour. Then sign in.", check_email=True)


def consume_token(raw, purpose):
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    token_digest = digest(raw)
    if db.engine.dialect.name == "postgresql":
        user_id = db.session.execute(db.select(AccountToken.user_id).where(
            AccountToken.digest == token_digest, AccountToken.purpose == purpose,
        )).scalar_one_or_none()
        if user_id is None:
            return None
        db.session.execute(db.select(User.id).where(User.id == user_id).with_for_update()).scalar_one()
    return db.session.execute(db.delete(AccountToken).where(
        AccountToken.digest == token_digest, AccountToken.purpose == purpose,
        AccountToken.expires_at > utcnow(),
    ).returning(AccountToken.user_id)).scalar_one_or_none()


@auth.route("/verify-email", methods=["GET", "POST"])
def verify_email():
    if request.method == "GET":
        return render_form("Verify email")
    user_id = consume_token(request.args.get("token", ""), "verify")
    if user_id is None:
        return render_form("Register", "This verification link is invalid or expired. Register again to request a new one.", 400)
    user = db.session.get(User, user_id)
    user.verified = True
    db.session.commit()
    return render_form("Sign in", "Email verified. You can sign in.")


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_form("Sign in")
    throttle()
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    email = request.form.get("email", "").strip().lower()
    user = User.query.filter_by(email=email).with_for_update().first()
    window = int(time() // AUTH_WINDOW_SECONDS)
    key = digest(f"login-account:{email}")
    failures = db.session.get(AuthAttempt, key)
    if failures and failures.window == window and failures.count >= ACCOUNT_FAILURE_LIMIT:
        return render_form("Sign in", "Too many sign-in attempts. Try again in up to 15 minutes.", 429)
    if not password_matches(user, request.form.get("password", "")) or not user.verified:
        record_auth_attempt(key, window)
        db.session.commit()
        return render_form("Sign in", "Check your email and password, and verify your email before signing in.", 401)
    if failures:
        db.session.delete(failures)
    return start_tracker_session(user, redirect(url_for("home"), code=303))


def start_tracker_session(user, response):
    secret = token_urlsafe(32)
    login_session = LoginSession(
        id=uuid4().hex, user_id=user.id, refresh_digest=digest(secret), expires_at=utcnow() + REFRESH_AGE,
    )
    db.session.add(login_session)
    db.session.commit()
    session.clear()
    return set_auth_cookies(response, (sign_access(login_session), f"{login_session.id}.{secret}"))


@auth.post("/logout")
def logout():
    login = get_login()
    if login:
        db.session.delete(login)
        db.session.commit()
    return signed_out_response()


def signed_out_response():
    session.clear()
    g.signed_out = True
    response = redirect(url_for("auth.login"), code=303)
    for name in ("access_token", "refresh_token"):
        response.delete_cookie(name, secure=current_app.config["COOKIE_SECURE"], httponly=True, samesite="Lax")
    return response


@auth.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if not current_app.config["MAIL_ENABLED"]:
        return render_form("Forgot password", "Email recovery is unavailable. Try again later.", 503)
    if request.method == "POST":
        throttle()
        if db.engine.dialect.name == "sqlite":
            db.session.execute(text("BEGIN IMMEDIATE"))
        user = User.query.filter_by(
            email=request.form.get("email", "").strip().lower(), verified=True,
        ).with_for_update().first()
        if user:
            email_token(user, "reset", timedelta(minutes=15), "Reset your password",
                        "Open this link to choose a new password:", "auth.reset_password")
        return render_form("Sign in", "If the account exists, check your email for a reset link.")
    return render_form("Forgot password")


@auth.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if request.method == "GET":
        return render_form("Reset password")
    throttle()
    password = request.form.get("password", "")
    if error := password_error(password):
        return render_form("Reset password", error, 400)
    user_id = consume_token(request.args.get("token", ""), "reset")
    if user_id is None:
        return render_form("Forgot password", "This reset link is invalid or expired. Request another one.", 400)
    user = db.session.get(User, user_id)
    user.version += 1
    user.password_hash = hash_password(password)
    LoginSession.query.filter_by(user_id=user_id).delete()
    db.session.commit()
    return render_form("Sign in", "Password updated. Sign in with your new password.")


def neon_endpoint():
    url = current_app.config["NEON_AUTH_BASE_URL"].rstrip("/")
    endpoint = urlsplit(url)
    if (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.password
            or endpoint.query or endpoint.fragment):
        abort(503, "Configure the Neon Auth URL first.")
    return url


@lru_cache(maxsize=4)
def neon_public_keys(url):
    return jwt.PyJWKClient(url + "/.well-known/jwks.json", timeout=5)


def verified_neon_identity(url, token):
    if not isinstance(token, str) or len(token) > 8192:
        raise jwt.InvalidTokenError("Invalid identity token")
    endpoint = urlsplit(url)
    issuer = f"{endpoint.scheme}://{endpoint.netloc}"
    key = neon_public_keys(url).get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["EdDSA"], issuer=issuer, audience=issuer,
                        options={"require": ["sub", "exp", "iat", "iss", "aud", "email", "emailVerified"]})
    subject, email = claims["sub"], claims["email"]
    if (not isinstance(subject, str) or not 0 < len(subject) <= 128 or not isinstance(email, str)
            or claims["emailVerified"] is not True or claims.get("role") != "authenticated" or claims.get("banned")):
        raise jwt.InvalidTokenError("Use a verified Neon account")
    return issuer, subject, email.strip().lower()


@auth.route("/neon-account/<mode>", methods=["GET", "POST"])
def neon_account(mode):
    if not current_app.config["NEON_AUTH_LINKING"] or mode not in {"signin", "signup"}:
        abort(404)
    url = neon_endpoint()
    if request.method == "GET":
        return render_template("neon_signup_preview.html", neon_auth_url=url, neon_mode=mode,
                               terms_version=TERMS_VERSION, privacy_version=PRIVACY_VERSION)

    throttle()
    body = request.get_json(silent=True)
    if mode == "signup" and (error := policy_error(body if isinstance(body, dict) else {})):
        return jsonify(error=error), 400
    token = body.get("token") if isinstance(body, dict) else None
    try:
        issuer, subject, email = verified_neon_identity(url, token)
    except (jwt.PyJWTError, OSError, ValueError):
        return jsonify(error="Sign in with a verified Google email and try again."), 401

    identity = NeonIdentity.query.filter_by(issuer=issuer, subject=subject).first()
    user = db.session.get(User, identity.user_id) if identity else None
    if mode == "signup" and not identity:
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return jsonify(error="Choose a Google account with a valid email address."), 400
        if User.query.filter_by(email=email).first():
            return jsonify(error="This email already has a Rabbit Reminder account. Sign in on the main sign-in page."), 409
        password = body.get("password")
        if not isinstance(password, str):
            return jsonify(error="Choose a Rabbit Reminder password."), 400
        if error := password_error(password):
            return jsonify(error=error), 400
        try:
            user = User(email=email, password_hash=hash_password(password), verified=True, accepted=int(time()))
            db.session.add(user)
            db.session.flush()
            db.session.add(NeonIdentity(user_id=user.id, issuer=issuer, subject=subject))
            record_policy_acceptance(user.id)
            return start_tracker_session(user, jsonify(location=url_for("home")))
        except IntegrityError:
            db.session.rollback()
            return jsonify(error="An account was just created with this email. Try signing in instead."), 409
    if not user or not user.verified or user.email != email:
        if mode == "signin" and not identity and not User.query.filter_by(email=email).first():
            return jsonify(error="You can create a Rabbit Reminder account with this Google email.",
                           code="google_signup_available"), 403
        return jsonify(error="This Google account is not connected to a Rabbit Reminder profile. Use the main sign-in page or create a new account."), 403
    return start_tracker_session(user, jsonify(location=url_for("home")))
