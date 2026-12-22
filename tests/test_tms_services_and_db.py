"""Persistence, deduplication, idempotency, reconciliation, and timeline tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.integrations.tms_client import DelliveryTMSClient
from app.models import Base, NDREvent, Shipment, ShipmentAction, ShipmentTimeline
from app.services.ndr_service import NDRService
from app.services.pincode_service import PincodeService
from app.services.shipment_service import ShipmentService
from app.services.tms_action_service import (
    TMSActionService,
    build_idempotency_key,
    validate_reattempt_date,
)


def _make_session(tmp_path: Path) -> Session:
    db_path = tmp_path / "tms_test.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def _ndr_payload(ndr_id: str = "NDR001", awb: str = "DLV001", attempt_no: int = 1) -> dict[str, Any]:
    return {
        "ndr_id": ndr_id,
        "awb": awb,
        "brand": "Bewakoof",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "courier_remark": "Phone switched off",
        "attempt_no": attempt_no,
        "attempted_at": "2026-12-22T10:00:00Z",
        "payment_mode": "COD",
        "cod_amount": 799,
        "customer": {"name": "Hidden Name", "phone": "9876543210", "preferred_language": "hi"},
        "address": {"line1": "108 Civil Lines", "city": "Mumbai", "pincode": "400013"},
        "items": [{"sku": "SKU1", "name": "Kurta", "qty": 1}],
    }


@pytest.mark.asyncio
async def test_ndr_sync_deduplicates_and_redacts_pii(tmp_path: Path) -> None:
    db = _make_session(tmp_path)
    pages = {
        1: {"data": [_ndr_payload("N1", "A1")], "page": 1, "per_page": 1, "total": 2, "next_page": 2},
        2: {"data": [_ndr_payload("N1", "A1"), _ndr_payload("N2", "A2")], "page": 2, "per_page": 1, "total": 2, "next_page": None},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=pages[int(request.url.params["page"])])

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="key", transport=httpx.MockTransport(handler)
    ) as client:
        svc = NDRService(db, client, pii_hash_salt="salt-123")
        summary1 = await svc.sync_ndr_feed(per_page=1)
        summary2 = await svc.sync_ndr_feed(per_page=1)

    assert summary1.pages_fetched == 2
    assert summary1.events_inserted == 2
    assert summary1.duplicates_skipped == 1
    assert summary2.events_inserted == 0
    assert summary2.duplicates_skipped == 3

    assert db.scalar(select(func.count(Shipment.id))) == 2
    assert db.scalar(select(func.count(NDREvent.id))) == 2

    ev = db.execute(select(NDREvent).where(NDREvent.ndr_id == "N1")).scalar_one()
    assert ev.raw_payload["customer"]["phone"] == "[REDACTED]"
    assert ev.raw_payload["customer"]["name"] == "[REDACTED]"
    assert ev.raw_payload["address"]["line1"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_shipment_sync_deduplicates_and_timeline_is_append_only(tmp_path: Path) -> None:
    db = _make_session(tmp_path)

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "awb": "DLV999",
                "brand": "boAt",
                "status": "NDR",
                "payment_mode": "COD",
                "cod_amount": 649,
                "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
                "next_attempt": None,
                "opted_out": False,
                "timeline": [{"at": "2026-12-22T09:00:00Z", "event": "DELIVERY_FAILED", "detail": "Door locked"}],
            },
        )

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="key", transport=httpx.MockTransport(handler)
    ) as client:
        svc = ShipmentService(db, client)
        _, _, new1 = await svc.sync_shipment("DLV999")
        _, _, new2 = await svc.sync_shipment("DLV999")

    assert new1 == 1
    assert new2 == 0
    assert db.scalar(select(func.count(Shipment.id))) == 1
    entry = db.execute(select(ShipmentTimeline)).scalar_one()

    entry.summary = "mutated"
    with pytest.raises(ValueError, match="append-only"):
        db.commit()
    db.rollback()

    db.delete(entry)
    with pytest.raises(ValueError, match="append-only"):
        db.commit()
    db.rollback()


@pytest.mark.asyncio
async def test_idempotent_write_and_unknown_outcome_reconciliation(tmp_path: Path) -> None:
    db = _make_session(tmp_path)
    # Seed shipment locally first
    seed_svc = NDRService(db)
    from app.schemas.tms import TMSNDREvent

    ndr_row, _ = seed_svc.persist_ndr_event(
        TMSNDREvent.model_validate(_ndr_payload("NDR_IDEM", "DLV_IDEM")), source="POLL"
    )

    sent_keys: list[str | None] = []
    mode = "timeout"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            sent_keys.append(request.headers.get("idempotency-key"))
            if mode == "timeout":
                raise httpx.ReadTimeout("timeout", request=request)
            return httpx.Response(
                200,
                json={
                    "awb": "DLV_IDEM",
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {"date": "2026-12-23", "slot": "evening"},
                    "address": {"line1": "108 Civil Lines", "city": "Mumbai", "pincode": "400013"},
                    "payment_mode": "COD",
                    "payment_link": None,
                    "opted_out": False,
                },
            )
        # GET /v1/shipments/DLV_IDEM shows write actually landed despite timeout
        return httpx.Response(
            200,
            json={
                "awb": "DLV_IDEM",
                "brand": "Bewakoof",
                "status": "REATTEMPT_SCHEDULED",
                "payment_mode": "COD",
                "cod_amount": 799,
                "address": {"line1": "108 Civil Lines", "city": "Mumbai", "pincode": "400013"},
                "next_attempt": {"date": "2026-12-23", "slot": "evening"},
                "opted_out": False,
                "timeline": [
                    {"at": "2026-12-22T10:00:00Z", "event": "DELIVERY_FAILED", "detail": "No answer"},
                    {"at": "2026-12-22T10:05:00Z", "event": "REATTEMPT_SCHEDULED", "detail": "2026-12-23 evening"},
                ],
            },
        )

    async def no_sleep(_: float) -> None:
        return None

    fixed_now = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
    payload = {"date": "2026-12-23", "slot": "evening", "note": "customer confirmed"}

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=1,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        svc = TMSActionService(db, client)
        action = await svc.execute_action(
            awb="DLV_IDEM",
            action_type="reattempt",
            payload=payload,
            ndr_event_id=ndr_row.id,
            now_utc=fixed_now,
        )
        assert action.status == "unknown"
        assert action.attempt_count == 1
        assert len(set(sent_keys)) == 1
        expected_key = build_idempotency_key(ndr_row.id, "reattempt", payload)
        assert action.idempotency_key == expected_key

        # Re-calling execute_action while unknown returns same row without generating new key
        again = await svc.execute_action(
            awb="DLV_IDEM",
            action_type="reattempt",
            payload=payload,
            ndr_event_id=ndr_row.id,
            now_utc=fixed_now,
        )
        assert again.id == action.id
        assert again.idempotency_key == expected_key
        assert db.scalar(select(func.count(ShipmentAction.id))) == 1

        # Reconcile against live shipment timeline -> flips unknown to succeeded
        reconciled = await svc.reconcile_action(action.id)
        assert reconciled.status == "succeeded"
        assert reconciled.reconciled_at is not None


@pytest.mark.asyncio
async def test_retry_unknown_reuses_exact_same_key_and_4xx_marks_failed(tmp_path: Path) -> None:
    db = _make_session(tmp_path)
    from app.schemas.tms import TMSNDREvent

    seed_svc = NDRService(db)
    ndr_row, _ = seed_svc.persist_ndr_event(
        TMSNDREvent.model_validate(_ndr_payload("NDR_RETRY", "DLV_RETRY")), source="POLL"
    )
    keys: list[str | None] = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        keys.append(request.headers.get("idempotency-key"))
        if calls == 1:
            raise httpx.ConnectTimeout("connect timeout", request=request)
        if request.url.path.endswith("/rto"):
            return httpx.Response(422, json={"error": {"code": "INVALID", "message": "cannot rto"}})
        return httpx.Response(
            200,
            json={
                "awb": "DLV_RETRY",
                "status": "NDR",
                "next_attempt": None,
                "address": {"line1": "108 Civil Lines", "city": "Mumbai", "pincode": "400013"},
                "payment_mode": "COD",
                "payment_link": None,
                "opted_out": True,
            },
        )

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=0,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        svc = TMSActionService(db, client)
        act = await svc.execute_action(
            awb="DLV_RETRY", action_type="opt_out", payload={}, ndr_event_id=ndr_row.id
        )
        assert act.status == "unknown"

        retried = await svc.retry_action(act.id, {})
        assert retried.status == "succeeded"
        assert keys[0] == keys[1] == act.idempotency_key

        failed = await svc.execute_action(
            awb="DLV_RETRY",
            action_type="rto",
            payload={"reason": "bad"},
            ndr_event_id=ndr_row.id,
        )
        assert failed.status == "failed"
        assert failed.tms_response_code == 422


def test_validate_reattempt_date_rules() -> None:
    # 2026-12-22 is Tuesday (IST)
    tuesday = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
    assert str(validate_reattempt_date("2026-12-22", now_utc=tuesday)) == "2026-12-22"
    assert str(validate_reattempt_date("2026-12-25", now_utc=tuesday)) == "2026-12-25"
    with pytest.raises(ValueError, match="past"):
        validate_reattempt_date("2026-12-21", now_utc=tuesday)
    with pytest.raises(ValueError, match="3 days"):
        validate_reattempt_date("2026-12-26", now_utc=tuesday)
    # 2026-12-27 is Sunday; check from Friday 2026-12-25
    friday = datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="Sunday"):
        validate_reattempt_date("2026-12-27", now_utc=friday)


@pytest.mark.asyncio
async def test_pincode_service() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pin = request.url.path.rsplit("/", 1)[-1]
        if len(pin) == 6 and pin.isdigit():
            return httpx.Response(200, json={"pincode": pin, "valid": True, "serviceable": True})
        return httpx.Response(200, json={"pincode": pin, "valid": False, "serviceable": False})

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="key", transport=httpx.MockTransport(handler)
    ) as client:
        svc = PincodeService(client)
        assert (await svc.check_serviceability("560038")).serviceable is True
        assert (await svc.check_serviceability("41102")).valid is False
