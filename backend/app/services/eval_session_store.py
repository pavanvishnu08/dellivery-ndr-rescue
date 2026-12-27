"""Restart-safe encrypted evaluator session store backed by SQLAlchemy (PostgreSQL/SQLite).

Security:
- Encrypts evaluator-supplied `tms_api_key` and known customer identifiers at rest using
  Fernet symmetric encryption derived from `EVAL_SESSION_SECRET` (fallback: `PII_HASH_SALT`).
- Zero plaintext API keys or customer phone/name/address values are stored in the database.
- Survives application restarts and works across multiple backend workers sharing the same DB.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import EvalSessionRecord

_DEV_FALLBACK_SEED = "dellivery-ndr-dev-only-ephemeral-eval-key-set-EVAL_SESSION_SECRET-in-prod"


def _derive_fernet(secret: str) -> Fernet:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _resolve_fernet(settings: Settings | None) -> Fernet:
    if settings is not None:
        if settings.eval_session_secret and settings.eval_session_secret.get_secret_value().strip():
            return _derive_fernet(settings.eval_session_secret.get_secret_value().strip())
        if settings.pii_hash_salt and settings.pii_hash_salt.get_secret_value().strip():
            return _derive_fernet(settings.pii_hash_salt.get_secret_value().strip())
    return _derive_fernet(_DEV_FALLBACK_SEED)


@dataclass(frozen=True)
class EvalSession:
    awb: str
    tms_api_key: str
    ndr_event_id: str | None = None
    known_phone: str | None = None
    known_name: str | None = None
    known_address_line1: str | None = None


class EvalSessionStore:
    """Persists encrypted EvalSession records in `eval_sessions` table."""

    def __init__(self, *, ttl_hours: int = 24) -> None:
        self._ttl_hours = ttl_hours

    def _enc(self, fernet: Fernet, value: str | None) -> str | None:
        if value is None:
            return None
        return fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def _dec(self, fernet: Fernet, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return fernet.decrypt(value.encode("ascii")).decode("utf-8")
        except InvalidToken:
            return None

    def put_db(
        self,
        db: Session,
        conversation_id: str,
        session: EvalSession,
        *,
        settings: Settings | None = None,
    ) -> None:
        fernet = _resolve_fernet(settings)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=self._ttl_hours)
        existing = db.execute(
            select(EvalSessionRecord).where(EvalSessionRecord.conversation_id == conversation_id)
        ).scalar_one_or_none()

        key_enc = self._enc(fernet, session.tms_api_key)
        assert key_enc is not None
        if existing is None:
            row = EvalSessionRecord(
                conversation_id=conversation_id,
                awb=session.awb,
                ndr_event_id=session.ndr_event_id,
                tms_api_key_enc=key_enc,
                known_phone_enc=self._enc(fernet, session.known_phone),
                known_name_enc=self._enc(fernet, session.known_name),
                known_address_enc=self._enc(fernet, session.known_address_line1),
                expires_at=expires_at,
            )
            db.add(row)
        else:
            existing.awb = session.awb
            existing.ndr_event_id = session.ndr_event_id
            existing.tms_api_key_enc = key_enc
            existing.known_phone_enc = self._enc(fernet, session.known_phone)
            existing.known_name_enc = self._enc(fernet, session.known_name)
            existing.known_address_enc = self._enc(fernet, session.known_address_line1)
            existing.expires_at = expires_at
        db.commit()

    def get_db(
        self,
        db: Session,
        conversation_id: str,
        *,
        settings: Settings | None = None,
    ) -> EvalSession | None:
        row = db.execute(
            select(EvalSessionRecord).where(EvalSessionRecord.conversation_id == conversation_id)
        ).scalar_one_or_none()
        if row is None:
            return None
        if row.expires_at is not None:
            exp = row.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < datetime.now(timezone.utc):
                return None

        fernet = _resolve_fernet(settings)
        api_key = self._dec(fernet, row.tms_api_key_enc)
        if not api_key:
            return None
        return EvalSession(
            awb=row.awb,
            tms_api_key=api_key,
            ndr_event_id=row.ndr_event_id,
            known_phone=self._dec(fernet, row.known_phone_enc),
            known_name=self._dec(fernet, row.known_name_enc),
            known_address_line1=self._dec(fernet, row.known_address_enc),
        )

    def clear(self) -> None:
        """No-op kept for test compatibility; DB sessions persist across restarts."""
        return None


_DEFAULT_STORE = EvalSessionStore()


def get_eval_session_store() -> EvalSessionStore:
    return _DEFAULT_STORE
