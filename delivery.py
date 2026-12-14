"""Poll due schedules in bounded batches. Claim before contacting Brevo."""
from contextlib import closing
import json
from threading import Thread
from time import sleep
from urllib.request import Request, urlopen
from flask import current_app
from storage import connect, Postgres
from manage import clock, finish, following

def send(row):
    cfg=current_app.config
    payload={"sender":{"email":cfg["EMAIL_FROM"],"name":"Rabbit Reminder"},
             "to":[{"email":row["email"]}],"subject":"Reminder: "+row["name"],
             "textContent":row["name"]+"\n\nDone, snooze or skip here:\n"+cfg["BASE_URL"]+"/"}
    req=Request("https://api.brevo.com/v3/smtp/email",data=json.dumps(payload).encode(),
                headers={"api-key":cfg["BREVO_API_KEY"],"Content-Type":"application/json"})
    with urlopen(req,timeout=10) as response:
        if response.status!=201:
            raise RuntimeError("Mail provider did not accept reminder")

def poll():
    now=clock()
    with closing(connect()) as db, db:
        if not isinstance(db,Postgres):
            db.execute("BEGIN IMMEDIATE")
        sql="""SELECT r.*,u.email FROM reminders r JOIN users u ON r.owner=u.id
               WHERE r.state='active' AND u.verified AND r.due<=? AND r.retry<=?
               ORDER BY r.due,r.id LIMIT 25"""
        if isinstance(db,Postgres):
            sql+=" FOR UPDATE OF r SKIP LOCKED"
        rows=db.execute(sql,(now,now)).fetchall()
        pending=[]
        for r in rows:
            tomorrow=following(r,r["scheduled"])
            expiry=min(r["due"]+86400000,tomorrow or r["due"]+86400000)
            if now>=expiry:
                finish(db,r,"Missed",now)
            elif r["notified"]:
                db.execute("UPDATE reminders SET retry=? WHERE id=?",(expiry,r["id"]))
            elif current_app.config["MAIL_ENABLED"]:
                db.execute("UPDATE reminders SET retry=? WHERE id=?",(now+300000,r["id"]))
                pending.append(dict(r))
    for row in pending:
        with closing(connect()) as db, db:
            if not db.execute("SELECT id FROM reminders WHERE id=? AND revision=? AND notified=0",
                              (row["id"],row["revision"])).fetchone():
                continue
            try:
                send(row)
            except Exception as error:
                current_app.logger.warning("Reminder delivery failed (%s, %s)",type(error).__name__,getattr(error,"code","unknown"))
                continue
            db.execute("UPDATE reminders SET notified=1,retry=0 WHERE id=? AND revision=?",
                       (row["id"],row["revision"]))

def start(app):
    def run():
        with app.app_context():
            while True:
                try:
                    poll()
                except Exception as error:
                    app.logger.error("Reminder poll failed (%s)",type(error).__name__)
                sleep(20)
    Thread(target=run,daemon=True,name="reminder-delivery").start()
