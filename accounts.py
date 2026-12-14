from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import text
from auth import hash_password, password_matches, password_error, signed_out_response, throttle
from models import db, User, LoginSession, AccountToken

accounts = Blueprint("accounts", __name__)


@accounts.get("/profile")
@accounts.get("/you")
def profile():
    return render_template("profile.html", email=g.user["email"], mode="You")


@accounts.route("/profile/password", methods=["GET", "POST"])
def change_password():
    if request.method == "GET":
        return render_template("profile_security.html", deleting=False)
    throttle()
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    user = User.query.filter_by(id=g.user_id).with_for_update().first()
    if not password_matches(user, request.form.get("current_password", "")):
        return render_template("profile_security.html", deleting=False, error="The current password is incorrect."), 400
    password = request.form.get("new_password", "")
    error = password_error(password)
    if password != request.form.get("confirm_password", ""):
        error = "The new passwords do not match."
    if error:
        return render_template("profile_security.html", deleting=False, error=error), 400
    user.version += 1
    user.password_hash = hash_password(password)
    LoginSession.query.filter(LoginSession.user_id == user.id, LoginSession.id != g.login_id).delete()
    AccountToken.query.filter_by(user_id=user.id, purpose="reset").delete()
    db.session.commit()
    flash("Password changed. Other devices have been signed out.")
    return redirect(url_for("accounts.profile"), code=303)


@accounts.route("/profile/delete", methods=["GET", "POST"])
def delete_profile():
    if request.method == "GET":
        return render_template("profile_security.html", deleting=True)
    throttle()
    if request.form.get("confirm_delete") != "1":
        return render_template("profile_security.html", deleting=True, error="Confirm that you want to permanently delete your account."), 400
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("BEGIN IMMEDIATE"))
    user = User.query.filter_by(id=g.user_id).with_for_update().first()
    if not password_matches(user, request.form.get("current_password", "")):
        return render_template("profile_security.html", deleting=True, error="The current password is incorrect."), 400
    db.session.delete(user)
    db.session.commit()
    return signed_out_response()
