import calendar
from datetime import datetime, time, timedelta
from time import time_ns
from zoneinfo import ZoneInfo
from flask import abort, g, request, session

def clock():
    return time_ns() // 1000000

def moment(stamp):
    return datetime.fromtimestamp(stamp/1000, g.zone)

def midnight(day):
    return int(datetime.combine(day,time.min,g.zone).timestamp()*1000)

def label(row):
    if row["cadence"] == "custom":
        return f"Every {row['days']} days"
    return row["cadence"].capitalize()

def following(row, after):
    cadence = row["cadence"]
    if cadence == "never":
        return None
    zone = ZoneInfo(row["zone"])
    first = datetime.fromisoformat(row["anchor"]).replace(tzinfo=zone)
    cursor = datetime.fromtimestamp(after/1000,zone)
    if cadence in ("daily","weekly","custom"):
        days = row["days"]
        elapsed = (cursor.date()-first.date()).days
        candidate = first + timedelta(days=max(0,elapsed//days)*days)
        if candidate.timestamp()*1000 <= after:
            candidate += timedelta(days=days)
    else:
        step = 12 if cadence == "yearly" else 1
        months = (cursor.year-first.year)*12+cursor.month-first.month
        index = first.year*12+first.month-1+max(0,months//step)*step
        while True:
            year,month = divmod(index,12)
            day = min(first.day,calendar.monthrange(year,month+1)[1])
            candidate = first.replace(year=year,month=month+1,day=day)
            if candidate.timestamp()*1000 > after:
                break
            index += step
    return int(candidate.timestamp()*1000)

def save(db):
    name = request.form.get("name","").strip()
    repeat = request.form.get("cadence","never")
    days = {"daily":1,"weekly":7,"monthly":1,"yearly":1,"never":1,
            "custom":request.form.get("days",type=int)}.get(repeat)
    zone = getattr(g.zone,"key","UTC")
    try:
        local = datetime.strptime(request.form.get("when",""),"%Y-%m-%dT%H:%M")
        if not 2000 <= local.year <= 2200:
            raise ValueError
        due = int(local.replace(tzinfo=ZoneInfo(zone)).timestamp()*1000)
        if datetime.fromtimestamp(due/1000,ZoneInfo(zone)).replace(tzinfo=None)!=local or due<=clock():
            raise ValueError
    except ValueError:
        abort(400,"Choose a valid future time.")
    if not 1<=len(name)<=100 or not days or not 1<=days<=3650 or any(ord(c)<32 for c in name):
        abort(400,"Enter a reminder and a valid repeat interval.")
    args = (name,local.isoformat(timespec="minutes"),zone,repeat,days,due,due,g.uid)
    if request.form.get("action")=="create":
        db.execute("""INSERT INTO reminders(name,anchor,zone,cadence,days,scheduled,due,owner)
                      VALUES(?,?,?,?,?,?,?,?)""",args)
    else:
        row = owned(db)
        db.execute("""UPDATE reminders SET name=?,anchor=?,zone=?,cadence=?,days=?,scheduled=?,due=?,
                   state='active',retry=0,notified=0,revision=revision+1 WHERE owner=? AND id=?""",args+(row["id"],))
    session["notice"] = "Saved · "+name

def owned(db):
    row=db.execute("SELECT * FROM reminders WHERE owner=? AND id=?",
                   (g.uid,request.form.get("id",type=int))).fetchone()
    if not row:
        abort(404)
    if row["revision"]!=request.form.get("revision",type=int):
        abort(409,"This reminder changed. Refresh and try again.")
    return row

def finish(db,row,outcome,now):
    db.execute("INSERT INTO events(reminder,occurred,outcome,scheduled) VALUES(?,?,?,?)",
               (row["id"],now,outcome,row["scheduled"]))
    due=following(row,max(row["scheduled"],now))
    state="active" if due else "finished"
    db.execute("""UPDATE reminders SET scheduled=?,due=?,state=?,notified=0,retry=0,
                  revision=revision+1 WHERE id=?""",(due or row["scheduled"],due or row["due"],state,row["id"]))

def act(db,action):
    row=owned(db)
    key=row["id"]
    now=clock()
    if action=="delete" and request.form.get("confirm")=="yes":
        db.execute("DELETE FROM reminders WHERE id=?",(key,))
    elif action=="pause" and row["state"]=="active":
        db.execute("UPDATE reminders SET state='paused',revision=revision+1 WHERE id=?",(key,))
    elif action=="resume" and row["state"]=="paused":
        due=row["due"] if row["due"]>now else following(row,now) or now
        db.execute("""UPDATE reminders SET state='active',due=?,scheduled=?,retry=0,notified=0,
                      revision=revision+1 WHERE id=?""",(due,due,key))
    elif row["state"]=="active" and action in ("done","skip"):
        finish(db,row,"Done" if action=="done" else "Skipped",now)
    elif row["state"]=="active" and action=="snooze" and row["due"]<=now:
        db.execute("UPDATE reminders SET due=?,notified=0,retry=0,revision=revision+1 WHERE id=?",
                   (now+600000,key))
    else:
        abort(400)
    session["notice"]={"done":"Done","skip":"Skipped","snooze":"Snoozed for 10 minutes",
                       "pause":"Paused","resume":"Resumed","delete":"Deleted"}[action]+" · "+row["name"]
