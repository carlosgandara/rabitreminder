from contextlib import closing
from pathlib import Path
import tempfile
import secrets
import unittest
from unittest.mock import patch
from datetime import date, timedelta
import app
import storage


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        config = patch.dict(app.app.config, TESTING=True, MAIL_ENABLED=True, NEON_AUTH_LINKING=True, NEON_AUTH_BASE_URL="https://auth.example.invalid", DATABASE=Path(self.temp.name)/"isolated.db")
        config.start()
        self.addCleanup(config.stop)
        with app.app.app_context():
            storage.setup()
        self.client = app.app.test_client()
        from datetime import datetime, UTC
        self.today = datetime.now(UTC).date().isoformat()

    def post(self, path, **fields):
        with self.client.session_transaction() as session:
            fields["token"] = session["csrf_token"]
        if fields.get("action") in ("log","add"):
            fields.setdefault("entry_id",secrets.token_hex(16))
        return self.client.post(path,data=fields)

    def register(self, email="test@example.invalid"):
        self.client.get("/register")
        data=dict(email=email,password="Example123!",terms_version="1.0",privacy_version="1.0",age_confirmed="1")
        self.assertEqual(self.post("/register",**data).status_code,400)
        with patch("auth.send_email") as send:
            self.assertEqual(self.post("/register",policy_agreed="1",**data).status_code,200)
            path="/verify-email?token="+send.call_args.args[-1]
        self.assertEqual(self.post(path).status_code,200)
        self.assertEqual(self.post(path).status_code,400)
        self.assertEqual(self.post("/login",email=email,password="Example123!").status_code,303)
        self.client.get("/")

    def test_sign_in_mascot(self):
        for path in ("/login", "/account/login"):
            page = self.client.get(path).data
            self.assertIn(b"/static/weekly-team.png", page)
            self.assertIn(b"Forget less. Live more.", page)
            self.assertNotIn(b"Weekly goals,", page)
            self.assertNotIn(b"one step at a time", page)
            self.assertNotIn(b"A rabbit riding", page)
            self.assertIn(b"Continue with Google", page)
            self.assertIn(b'name="password"', page)
        for path in ("/register", "/forgot-password", "/reset-password", "/verify-email"):
            self.assertNotIn(b"weekly-team.png", self.client.get(path).data)
        with self.client.get("/static/weekly-team.png") as image:
            self.assertEqual(image.mimetype, "image/png")

    def create(self,name="Call Mom",repeat="daily"):
        from datetime import datetime,UTC
        when=(datetime.now(UTC)+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.assertEqual(self.post("/reminders",action="create",name=name,when=when,cadence=repeat).status_code,303)

    def test_ownership(self):
        self.register()
        self.create('Family check-in')
        self.assertIn(b"Family check-in",self.client.get("/").data)
        self.assertEqual(self.post("/",action="done",id=1,revision=1).status_code,303)
        self.assertIn(b"Family check-in",self.client.get("/history").data)
        self.post("/logout")
        self.assertEqual(self.client.get("/history").status_code,303)
        self.register("other@example.invalid")
        for path in ("/","/reminders","/history","/you","/report?format=csv"):
            response=self.client.get(path)
            self.assertEqual(response.status_code,200)
            self.assertNotIn(b"Family check-in",response.data)
        self.assertEqual(self.post("/reminders",action="delete",id=1,confirm="yes",revision=2).status_code,404)
        self.post("/logout")
        self.client.get("/login")
        self.post("/login",email="test@example.invalid",password="Example123!")
        self.assertIn(b"Family check-in",self.client.get("/history").data)

    def test_reminder_actions(self):
        self.register()
        self.create()
        self.assertEqual(self.post("/",action="skip",id=1,revision=1).status_code,303)
        self.assertEqual(self.post("/",action="skip",id=1,revision=1).status_code,409)
        self.post("/reminders",action="pause",id=1,revision=2)
        self.assertNotIn(b"<h2>Call Mom</h2>",self.client.get("/").data)
        self.post("/reminders",action="resume",id=1,revision=3)
        self.assertIn(b"Call Mom",self.client.get("/").data)
        self.assertEqual(self.post("/reminders",action="delete",id=1,revision=4).status_code,400)
        self.post("/reminders",action="delete",id=1,revision=4,confirm="yes")
        self.assertNotIn(b"Call Mom",self.client.get("/history").data)

    def test_delivery(self):
        from delivery import poll
        from manage import clock
        self.register()
        self.create(repeat="never")
        now=clock()
        with app.app.app_context(),patch("delivery.send") as send:
            with closing(storage.connect()) as db,db:
                db.execute("UPDATE reminders SET due=?,scheduled=?",(now-10,now-10))
            poll()
            poll()
            self.assertEqual(send.call_count,1)
            self.assertEqual(self.post("/",action="snooze",id=1,revision=1).status_code,303)
            poll()
            self.assertEqual(send.call_count,1)
            with patch("delivery.clock",return_value=now+601000):
                poll()
            self.assertEqual(send.call_count,2)
            with patch("delivery.clock",return_value=now+90000000):
                poll()
        self.assertIn(b"Missed",self.client.get("/history").data)

    def test_repeat(self):
        from manage import following
        from zoneinfo import ZoneInfo
        from datetime import datetime
        z=ZoneInfo("America/Los_Angeles")
        for first,repeat,days,result in [
             ("2026-03-07","daily",1,"2026-03-08"),("2026-03-07","weekly",7,"2026-03-14"),
             ("2024-02-29","yearly",1,"2025-02-28"),("2026-01-31","monthly",1,"2026-02-28"),
             ("2026-03-07","custom",3,"2026-03-10")]:
            anchor=first+"T09:00"
            row=dict(zone=z.key,anchor=anchor,cadence=repeat,days=days)
            after=datetime.fromisoformat(anchor).replace(tzinfo=z).timestamp()*1000
            value=datetime.fromtimestamp(following(row,after)/1000,z)
            self.assertEqual(value.strftime("%Y-%m-%dT%H:%M"),result+"T09:00")

    def test_backup_preview_and_csv(self):
        import io
        self.register()
        self.create()
        self.post("/",action="done",id=1,revision=1)
        saved=self.client.get("/backup").data
        self.assertTrue(saved.startswith(b"SQLite format"))
        self.assertNotIn(b"example.invalid",saved)
        self.post("/",action="skip",id=1,revision=2)
        def upload(**fields):
            return self.post("/import",snapshot=(io.BytesIO(saved),"backup.sqlite"),**fields)
        preview=upload().json
        self.assertEqual(preview["date_count"],1)
        token=preview["preview_token"]
        self.assertEqual(upload(action="import",preview_token=token).status_code,409)
        backup=self.post("/import/backup",preview_token=token)
        self.assertEqual(upload(action="import",preview_token=token,replace_confirmed="1",
                         backup_token=backup.headers["X-Import-Backup"]).status_code,200)
        csv=self.client.get("/report?format=csv").data
        self.assertEqual(csv.count(b"Call Mom"),1)
        self.assertIn(b"Done",csv)
        self.post("/logout")
        self.register("other@example.invalid")
        self.assertEqual(upload().status_code,400)

    def test_profile_and_password(self):
        self.register()
        page=self.client.get("/you").data
        self.assertNotIn(b'Time zone',page)
        self.assertNotIn(b'name="zone"',page)
        self.assertEqual(self.post("/you",action="zone",zone="UTC").status_code,405)
        for link in ("/profile/password","/profile/delete","/report","/backup","/import","/logout"):
            self.assertIn(link.encode(),page)
        other=app.app.test_client()
        other.get("/login")
        with other.session_transaction() as session:
            token=session["csrf_token"]
        other.post("/login",data=dict(email="test@example.invalid",password="Example123!",csrf_token=token))
        self.assertEqual(other.get("/you").status_code,200)
        form=dict(current_password="wrong",new_password="NewPassword1!",confirm_password="NewPassword1!")
        self.assertEqual(self.post("/profile/password",**form).status_code,400)
        form["current_password"]="Example123!"
        self.assertEqual(self.post("/profile/password",**form).status_code,303)
        self.assertEqual(other.get("/you").status_code,303)
        self.assertIn(b"Password changed",self.client.get("/you").data)

    def test_google_identity(self):
        self.register()
        self.post("/logout")
        self.client.get("/neon-account/signup")
        with self.client.session_transaction() as session:
            headers={"X-CSRF-Token":session["csrf_token"]}
        with patch("auth.verified_neon_identity") as identity:
            def call(mode):
                return self.client.post("/neon-account/"+mode,headers=headers,json=dict(
                    token="mock",policy_agreed="1",terms_version="1.0",privacy_version="1.0",
                    age_confirmed="1",password="Example123!"))
            identity.return_value=("issuer","123","test@example.invalid")
            self.assertEqual(call("signup").status_code,409)
            self.assertEqual(call("signin").status_code,403)
            identity.return_value=("issuer","124","other@example.invalid")
            self.assertEqual(call("signin").json["code"],"google_signup_available")
            self.assertEqual(call("signup").status_code,200)
            self.assertIn(b"other@example.invalid",self.client.get("/you").data)
            self.post("/logout")
            self.client.get("/login")
            with self.client.session_transaction() as session:
                headers["X-CSRF-Token"]=session["csrf_token"]
            self.assertEqual(call("signin").status_code,200)

    def test_reset(self):
        self.register()
        with patch("auth.send_email") as send:
            self.post("/forgot-password",email="test@example.invalid")
            path="/reset-password?token="+send.call_args.args[-1]
        self.assertEqual(self.post(path,password="NewPassword1!").status_code,200)
        self.assertEqual(self.post(path,password="NewPassword1!").status_code,400)
        self.assertEqual(self.client.get("/").status_code,303)
        self.assertEqual(self.post("/login",email="test@example.invalid",password="NewPassword1!").status_code,303)
