from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), nullable=False, unique=True)
    password_hash = db.Column("password", db.String(128), nullable=False)
    zone = db.Column(db.Text, nullable=False, default="UTC")
    version = db.Column(db.Integer, nullable=False, default=1)
    accepted = db.Column(db.BigInteger, nullable=False, default=0)
    policy = db.Column(db.Text, nullable=False, default="1.0")
    verified = db.Column(db.Boolean, nullable=False, default=False)


class NeonIdentity(db.Model):
    __tablename__ = "neon_identities"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    issuer = db.Column(db.String(512), nullable=False)
    subject = db.Column(db.String(128), nullable=False)
    __table_args__ = (db.UniqueConstraint("issuer", "subject"),)


class PolicyAcceptance(db.Model):
    __tablename__ = "policy_acceptances"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    terms_version = db.Column(db.String(32), primary_key=True)
    privacy_version = db.Column(db.String(32), primary_key=True)
    accepted_at = db.Column(db.DateTime, nullable=False)


class AccountToken(db.Model):
    __tablename__ = "account_tokens"
    digest = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = db.Column(db.String(10), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class LoginSession(db.Model):
    __tablename__ = "login_sessions"
    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    refresh_digest = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class AuthAttempt(db.Model):
    __tablename__ = "auth_attempts"
    key = db.Column(db.String(64), primary_key=True)
    window = db.Column(db.Integer, nullable=False)
    count = db.Column(db.Integer, nullable=False)
