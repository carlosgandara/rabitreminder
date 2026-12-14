"""Bounded, account-specific SQLite snapshots with signed restore previews."""
from contextlib import closing
import hashlib
import hmac
import json
import sqlite3
import time
import secrets
from manage import moment

from flask import Blueprint, Response, abort, current_app, g, jsonify, render_template, request, session
from storage import connect, lock

backups = Blueprint("backups", __name__)
LIMIT = 25000


def signature(data):
    key = current_app.secret_key.encode()
    return hmac.new(key, str(g.uid).encode()+b":"+data, "sha256").hexdigest()


def snapshot(db):
    reminders = db.execute("SELECT id,name,anchor,zone,cadence,days,scheduled,due,state FROM reminders WHERE owner=? ORDER BY id LIMIT ?",
                      (g.uid,LIMIT+1)).fetchall()
    logs = db.execute("""SELECT e.reminder,e.occurred,e.outcome,e.scheduled FROM events e JOIN reminders d ON e.reminder=d.id
                      WHERE d.owner=? ORDER BY e.id LIMIT ?""",(g.uid,LIMIT+1)).fetchall()
    if len(reminders)>LIMIT or len(logs)>LIMIT:
        abort(413,"Backup exceeds the online restore limit.")
    return json.dumps([[list(row) for row in records] for records in (reminders,logs)],
                      separators=(",",":"),ensure_ascii=False).encode()


@backups.get("/backup")
def backup():
    with closing(connect()) as db, db:
        lock(db)
        data = snapshot(db)
    return download(data)


def download(data):
    with closing(sqlite3.connect(":memory:")) as target:
        target.execute("CREATE TABLE rabbit_reminder_v1(payload BLOB NOT NULL, signature TEXT NOT NULL)")
        target.execute("INSERT INTO rabbit_reminder_v1 VALUES(?,?)",(data,signature(data)))
        target.commit()
        payload = target.serialize()
    if len(payload)>7500000:
        abort(413,"Backup exceeds the online restore limit.")
    return Response(payload, mimetype="application/vnd.sqlite3", headers={
        "Content-Disposition":"attachment; filename=rabbit-reminder.sqlite"})


def read_snapshot(file):
    try:
        with closing(sqlite3.connect(":memory:")) as source:
            source.deserialize(file.read())
            source.execute("PRAGMA trusted_schema=OFF")
            source.execute("PRAGMA query_only=ON")
            source.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,8000000)
            source.set_progress_handler(lambda: 1,50000)
            if not source.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                                  AND name='rabbit_reminder_v1' AND sql LIKE 'CREATE TABLE %'""").fetchone():
                abort(400)
            data, stamp = source.execute("SELECT payload,signature FROM rabbit_reminder_v1 LIMIT 1").fetchone()
            if not isinstance(data,bytes) or not hmac.compare_digest(signature(data),stamp):
                abort(400,"Use an unmodified backup from this account.")
            return data
    except (TypeError, ValueError,sqlite3.Error):
        abort(400,"Invalid Rabbit Reminder backup.")


def preview_key(data, current):
    return signature(data + b":" + signature(current).encode() + g.user["zone"].encode())


@backups.post("/import/backup")
def before_import():
    preview = session.get("preview")
    if not preview or preview != request.form.get("preview_token"):
        abort(400)
    with closing(connect()) as db, db:
        lock(db)
        current = snapshot(db)
    stamp = signature(current)
    if session.get("preview_current") != stamp:
        return jsonify(error="Your data changed. Preview the file again."), 409
    response = download(current)
    token = signature((preview + stamp + str(time.time_ns())).encode())
    response.headers["X-Import-Backup"] = token
    session["backup"] = [token, int(time.time())]
    return response


def day(stamp):
    return moment(stamp).date().isoformat()


def replace_dates(db, reminders, logs, existing, matching):
    if matching:
        matching = set(matching)
        rows = db.execute("""SELECT e.id,e.occurred FROM events e JOIN reminders d ON e.reminder=d.id
                             WHERE d.owner=? LIMIT ?""",(g.uid,LIMIT+1)).fetchall()
        remove = [row[0] for row in rows if day(row[1]) in matching]
        for i in range(0,len(remove),500):
            batch = remove[i:i+500]
            marks = ",".join("?" for _ in batch)
            db.execute(f"DELETE FROM events WHERE id IN ({marks})",tuple(batch))
    ids = {row[0]:row[0] for row in existing}
    for old,name,anchor,zone,cadence,days,scheduled,due,state in reminders:
        if old in ids:
            continue
        # Recovered schedules stay paused until the owner explicitly resumes them.
        ids[old]=db.execute("""INSERT INTO reminders(owner,name,anchor,zone,cadence,days,scheduled,due,state)
            VALUES(?,?,?,?,?,?,?,?,?) RETURNING id""",
            (g.uid,name,anchor,zone,cadence,days,scheduled,due,"finished" if state=="finished" else "paused")).fetchone()[0]
    for old,stamp,outcome,due in logs:
        db.execute("INSERT INTO events(reminder,occurred,outcome,scheduled) VALUES(?,?,?,?)",
                   (ids[old],stamp,outcome,due))


@backups.route("/import", methods=["GET","POST"])
def restore():
    if request.method == "GET":
        return render_template("profile_import.html", mode="Import Database")
    data = read_snapshot(request.files["snapshot"])
    reminders, logs = json.loads(data)
    incoming = {day(row[1]) for row in logs}
    with closing(connect()) as db, db:
        lock(db)
        current = snapshot(db)
        existing, entries = json.loads(current)
        matching = sorted(incoming.intersection(day(row[1]) for row in entries))
        preview = preview_key(data, current)
        if request.form.get("action") != "import":
            session.pop("backup", None)
            session["preview"] = preview
            session["preview_current"] = signature(current)
            return jsonify(preview_token=preview, reminders=len(reminders), logs=len(logs),
                           dates=matching[:30], date_count=len(matching), zone=g.user["zone"],
                           replaced_logs=sum(day(row[1]) in incoming for row in entries))
        if session.get("preview") != preview or request.form.get("preview_token") != preview:
            return jsonify(error="Your data changed. Preview the file again."), 409
        if matching:
            token, ts = session.get("backup", ["", 0])
            if (not token or time.time()-ts > 900 or request.form.get("backup_token") != token
                    or request.form.get("replace_confirmed") != "1"):
                return jsonify(error="Download a fresh backup and confirm replacement."), 409
        replace_dates(db, reminders, logs, existing, matching)
        snapshot(db)
    for key in ("preview", "preview_current", "backup"):
        session.pop(key, None)
    return jsonify(location="/history")
