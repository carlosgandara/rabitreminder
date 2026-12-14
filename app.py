from contextlib import closing
import secrets
import os
from datetime import timedelta
from flask import g
from storage import connect, lock, verify
from accounts import accounts
from auth import install_auth, login
from models import db as orm
from sqlalchemy.pool import NullPool
from manage import moment, save, act, clock, label


from flask import Flask, abort, redirect, render_template, request, session, url_for

from config import load_local, database_uri
from backup import backups
from reports import reports

load_local()
app = Flask(__name__)

production = os.getenv("REQUIRE_EXISTING_DATABASE") == "1"
if production:
    missing = [key for key in ("DATABASE_URL", "SECRET_KEY") if not os.getenv(key, "").strip()]
    if missing:
        raise RuntimeError("Missing service variables: " + ", ".join(missing))
    if len(os.environ["SECRET_KEY"].strip()) < 32:
        raise RuntimeError("SECRET_KEY must contain at least 32 characters")
app.config.update(DATABASE=os.getenv("DATABASE_URL","reminder.db"),
                  SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
                  SESSION_COOKIE_SECURE=production, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_NAME="rabbit_reminder", MAX_CONTENT_LENGTH=8388608,
                  PERMANENT_SESSION_LIFETIME=timedelta(days=7))
pg = app.config["DATABASE"].startswith(("postgres://", "postgresql://"))
options = dict(poolclass=NullPool, hide_parameters=True)
if pg:
    options["execution_options"] = {"schema_translate_map": {None: "rabbit_reminder"}}
else:
    options["creator"] = connect
app.config.update(
    SQLALCHEMY_DATABASE_URI=database_uri(app.config["DATABASE"] if pg else None), SQLALCHEMY_ENGINE_OPTIONS=options,
    COOKIE_SECURE=production, JWT_SECRET_KEY=os.getenv("JWT_SECRET_KEY") or app.secret_key,
    BASE_URL=os.getenv("BASE_URL", "http://127.0.0.1:5181").rstrip("/"),
    EMAIL_FROM=os.getenv("EMAIL_FROM"), BREVO_API_KEY=os.getenv("BREVO_API_KEY"),
    MAIL_ENABLED=os.getenv("ENABLE_EMAIL") == "1" and bool(os.getenv("BREVO_API_KEY") and os.getenv("EMAIL_FROM")),
    NEON_AUTH_LINKING=os.getenv("ENABLE_GOOGLE") == "1" and bool(os.getenv("NEON_AUTH_BASE_URL")),
    NEON_AUTH_BASE_URL=os.getenv("NEON_AUTH_BASE_URL", ""),
    POLICY_OPERATOR=os.getenv("POLICY_OPERATOR","CG Group"), POLICY_CONTACT=os.getenv("EMAIL_FROM",""))
orm.init_app(app)
install_auth(app)
app.add_url_rule("/account/login", "auth.login", login, methods=["GET","POST"])
app.register_blueprint(accounts)
app.register_blueprint(backups)
app.register_blueprint(reports)
if production:
    with app.app_context():
        try:
            verify()
        except Exception as error:
            code = getattr(error, "pgcode", None)
            if code in ("42P01", "3F000"):
                reason = "Rabbit Reminder tables missing. Verify the database name and schema."
            elif code == "42501":
                reason = "The database role lacks required permissions."
            else:
                reason = "Check DATABASE_URL, connectivity and the initialized schema."
            raise RuntimeError(f"Storage check failed ({type(error).__name__}). {reason}") from None


@app.get("/health")
def health():
    verify()
    return {"ok": True}



app.jinja_env.filters["moment"] = moment



app.jinja_env.filters["repeat_label"] = label

@app.route("/",methods=["GET","POST"])
def home():
    return show("dashboard")

@app.route("/reminders",methods=["GET","POST"])
def reminders():
    return show("reminders")

@app.get("/history")
def history():
    return show("history")

def show(view):
    page=max(1,min(100000,request.args.get("page",1,type=int)))
    now=clock()
    selected=None
    with closing(connect()) as db, db:
        if request.method=="POST":
            lock(db)
            action=request.form.get("action")
            if action in ("create","edit"):
                save(db)
                return redirect("/",303)
            act(db,action)
            return redirect(request.path,303)
        if view=="history":
            sql="""SELECT r.name,e.* FROM events e JOIN reminders r ON r.id=e.reminder
                   WHERE r.owner=? ORDER BY e.occurred DESC,e.id DESC"""
        else:
            sql="SELECT * FROM reminders WHERE owner=?"
            if view=="dashboard":
                sql+=" AND state='active'"
            sql+=" ORDER BY state,due,id"
            if view=="reminders" and "edit" in request.args:
                selected=db.execute("SELECT * FROM reminders WHERE owner=? AND id=?",
                                    (g.uid,request.args.get("edit",type=int))).fetchone()
                if not selected:
                    abort(404)
        rows=db.execute(sql+" LIMIT 31 OFFSET ?",(g.uid,(page-1)*30)).fetchall()
    return render_template(view+".html",rows=rows[:30],more=len(rows)>30,page=page,
                           edit=selected,now=now,mode=view.title())

if __name__=="__main__":
    from delivery import start
    start(app)
    app.run(host="127.0.0.1",port=5181)
