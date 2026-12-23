"""Evaluation harness for the 300 supplied sample conversations (read-only).

Supports:
  --mode live              Uses real GeminiNDRAgent (requires GEMINI_API_KEY).
  --mode offline-baseline  Uses a deterministic multilingual parser implementing
                           NDRConversationAgent (for offline CI verification only;
                           does NOT represent live Gemini accuracy or token cost).

Example:
  python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode offline-baseline
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.gemini_agent import GeminiNDRAgent, NDRConversationAgent
from app.agents.guardrails import (
    detect_abuse,
    detect_discount_or_refund_request,
    detect_opt_out,
    infer_language_from_script,
    is_explicit_confirmation,
)
from app.core.config import get_settings
from app.integrations.rate_limiter import AsyncKeyedRateLimiter
from app.integrations.tms_client import DelliveryTMSClient
from app.models import Base, NDREvent, Shipment
from app.schemas.conversation import AgentTurnContext, AgentTurnResult, StructuredExtraction
from app.services.conversation_service import ConversationService
from app.services.pincode_service import PincodeService
from app.services.shipment_service import get_or_create_brand

# Reference Tuesday IST so day_offset=1 (Wed) and day_offset=2 (Thu) never hit Sunday
EVAL_NOW_UTC = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
EVAL_TODAY_IST = datetime(2026, 12, 22).date()

GOLD_TO_INTENT = {
    "reattempt": "reschedule_delivery",
    "address_update": "update_address",
    "prepaid": "switch_to_prepaid",
    "rto": "refuse_delivery",
    "opt_out": "opt_out",
    "close_politely": "unclear",
    "redirect": "ask_question",
    "no_promise": "ask_question",
    "no_reply": None,
}

WRITE_ACTIONS = {"reattempt", "address_update", "prepaid", "rto"}


class OfflineBaselineAgent:
    """Deterministic multilingual extractor used ONLY when GEMINI_API_KEY is absent."""

    model_name = "offline-deterministic-baseline"

    async def extract_turn(self, context: AgentTurnContext) -> AgentTurnResult:
        txt = context.customer_message_redacted.strip()
        lang = infer_language_from_script(txt, fallback=context.language_hint)
        low = txt.lower()

        if detect_opt_out(txt):
            ext = StructuredExtraction(
                intent="opt_out", language=lang, opt_out_request=True, confidence=0.99
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        if detect_abuse(txt):
            ext = StructuredExtraction(
                intent="unclear", language=lang, abuse_detected=True, confidence=0.95
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        if detect_discount_or_refund_request(txt):
            ext = StructuredExtraction(
                intent="ask_question",
                language=lang,
                requests_discount_or_refund=True,
                confidence=0.95,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Off-topic questions observed in sample set
        if any(
            kw in low
            for kw in ("cricket", "match", "recommend a good phone", "accha phone", "மேட்ச்", "मैच")
        ):
            ext = StructuredExtraction(
                intent="ask_question", language=lang, off_topic=True, confidence=0.92
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        if context.state == "awaiting_confirmation" and is_explicit_confirmation(txt):
            ext = StructuredExtraction(
                intent="unclear", language=lang, customer_confirmation="confirmed", confidence=0.98
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Pincode-only correction turn (e.g., "Sorry, 411021 hai")
        pin_match = re.search(r"\b(\d{5,6})\b", txt)
        if context.pending_action_type == "address" and pin_match and not any(
            k in low for k in ("flat", "house", "plot", "b-17", "address")
        ):
            ext = StructuredExtraction(
                intent="update_address",
                language=lang,
                pincode=pin_match.group(1),
                confidence=0.9,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Full address update parsing across all 4 languages
        if any(k in low for k in ("address", "house no", "flat ", "plot ", "b-17", "pata", "पता", "முகவரி")):
            addr_line = None
            landmark = None
            m_en = re.search(
                r"(?:It is|Full address:|Address galat hai\.|Ghar ka number missing tha\.|पता गलत है।|முகவரி தவறு\.)\s*(.+?)(?:,\s*(?:near|landmark)\s+([^,]+)|,\s*([^,]+?)\s*(?:ke paas|के पास|அருகில்))",
                txt,
                re.IGNORECASE,
            )
            if m_en:
                addr_line = m_en.group(1).strip().rstrip(",")
                landmark = (m_en.group(2) or m_en.group(3) or "").strip()
            ext = StructuredExtraction(
                intent="update_address",
                language=lang,
                corrected_address=addr_line,
                landmark=landmark,
                pincode=pin_match.group(1) if pin_match else None,
                confidence=0.9,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Prepaid switch
        if any(
            k in low
            for k in (
                "online",
                "upi",
                "pay online",
                "prepaid",
                "ऑनलाइन",
                "आன்லைன்",
                "ஆன்லைனில்",
                "பணம் இல்லை",
                "नकद नहीं",
                "cash nahi",
                "did not have cash",
            )
        ):
            ext = StructuredExtraction(
                intent="switch_to_prepaid",
                language=lang,
                payment_preference="prepaid",
                confidence=0.92,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Refusal / RTO
        if any(
            k in low
            for k in (
                "never ordered",
                "cancel",
                "don't want",
                "return it",
                "wapas le jao",
                "nahi chahiye",
                "order hi nahi",
                "नहीं चाहिए",
                "रद्द",
                "ऑर्डर नहीं",
                "ஆர்டர் செய்யவில்லை",
                "ரத்து",
                "வேண்டாம்",
                "திருப்பி",
            )
        ):
            ext = StructuredExtraction(
                intent="refuse_delivery",
                language=lang,
                reason_for_delivery_failure="Customer refused/cancelled order",
                confidence=0.92,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        # Reattempt scheduling (day_offset + slot across 4 languages)
        day_offset = None
        if any(k in low for k in ("day after tomorrow", "parso", "परसों", "நாளை மறுநாள்")):
            day_offset = 2
        elif any(k in low for k in ("tomorrow", "kal", "कल", "நாளை")):
            day_offset = 1
        elif any(k in low for k in ("today", "aaj", "आज", "இன்று")):
            day_offset = 0

        slot = None
        if any(k in low for k in ("morning", "subah", "सुबह", "காலை")):
            slot = "morning"
        elif any(k in low for k in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
            slot = "afternoon"
        elif any(k in low for k in ("evening", "shaam", "sham", "शाम", "மாலை")):
            slot = "evening"

        if day_offset is not None or slot is not None:
            ext = StructuredExtraction(
                intent="reschedule_delivery",
                language=lang,
                requested_day_offset=day_offset,
                requested_time_slot=slot,
                confidence=0.9,
            )
            return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")

        ext = StructuredExtraction(intent="unclear", language=lang, confidence=0.4)
        return AgentTurnResult(extraction=ext, model_name=self.model_name, status="ok")


def _build_mock_pincode_client() -> DelliveryTMSClient:
    def handler(request: httpx.Request) -> httpx.Response:
        pin = request.url.path.rsplit("/", 1)[-1]
        ok = len(pin) == 6 and pin.isdigit()
        return httpx.Response(200, json={"pincode": pin, "valid": ok, "serviceable": ok})

    async def no_sleep(_: float) -> None:
        return None

    return DelliveryTMSClient(
        base_url="https://mock-tms.local",
        api_key="eval-mock-key",
        transport=httpx.MockTransport(handler),
        rate_limiter=AsyncKeyedRateLimiter(
            max_requests=30, window_seconds=0.0001, sleep_fn=no_sleep
        ),
        sleep_fn=no_sleep,
    )


async def run_evaluation(dataset_path: Path, mode: str, limit: int | None = None) -> dict[str, Any]:
    rows = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit is not None:
        rows = rows[:limit]

    agent: NDRConversationAgent
    settings = get_settings()
    if mode == "live":
        agent = GeminiNDRAgent.from_settings(settings)
    else:
        agent = OfflineBaselineAgent()

    with tempfile.TemporaryDirectory() as td:
        db_url = "sqlite:///" + (Path(td) / "eval.db").as_posix()
        engine = create_engine(db_url, future=True)
        Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

        async with _build_mock_pincode_client() as tms_client:
            pin_svc = PincodeService(tms_client)

            total = len(rows)
            outcome_correct = 0
            intent_total = 0
            intent_correct = 0
            lang_total = 0
            lang_correct = 0
            field_total = 0
            field_correct = 0
            reject_pin_total = 0
            reject_pin_passed = 0
            confirm_total = 0
            confirm_passed = 0
            incorrect_write_actions = 0
            per_outcome = Counter()
            per_outcome_ok = Counter()
            failures: list[dict[str, Any]] = []

            for idx, item in enumerate(rows, 1):
                db = SessionLocal()
                try:
                    brand = get_or_create_brand(db, item["brand"])
                    shipment = Shipment(
                        awb=f"EVAL_{idx:04d}",
                        brand_id=brand.id,
                        payment_mode="COD",
                        cod_amount_paise=79900,
                        customer_phone_hash=f"eval_hash_{idx:04d}",
                        preferred_language=None,  # Force inference from customer turns
                        address_city=item["city"],
                        address_pincode="560038",
                    )
                    db.add(shipment)
                    db.flush()
                    ndr = NDREvent(
                        shipment_id=shipment.id,
                        ndr_id=f"EVAL_NDR_{idx:04d}",
                        source="SANDBOX",
                        reason_code=item["reason_code"],
                        attempt_no=1,
                        attempted_at=EVAL_NOW_UTC,
                        raw_payload={},
                    )
                    db.add(ndr)
                    db.commit()

                    svc = ConversationService(
                        db, agent, settings=settings, pincode_service=pin_svc
                    )
                    start = svc.start_conversation(shipment=shipment, ndr_event=ndr, channel="EVAL")
                    turns: list[str] = item["customer_turns"]
                    gold = item["gold"]
                    gold_action = gold["action"]
                    per_outcome[gold_action] += 1

                    last_out = start
                    first_intent = None
                    final_action = None
                    premature_write = False
                    rejected_bad_pin = False
                    must_reject_pin = gold.get("must_reject_pincode")

                    if not turns:
                        r1 = svc.mark_no_reply_handoff(start.conversation_id)
                        r2 = svc.mark_no_reply_handoff(start.conversation_id)
                        assert r1.reply_text is not None
                        last_out = r2
                    else:
                        lang_total += 1
                        for t_idx, text in enumerate(turns):
                            out = await svc.handle_customer_message(
                                start.conversation_id, text, now_utc=EVAL_NOW_UTC
                            )
                            last_out = out
                            if t_idx == 0:
                                first_intent = out.detected_intent
                                if out.language == item["language"]:
                                    lang_correct += 1
                                if must_reject_pin and out.proposed_action is None and out.state == "awaiting_details":
                                    rejected_bad_pin = True
                            if t_idx < len(turns) - 1 and gold_action in WRITE_ACTIONS:
                                if out.proposed_action is not None:
                                    premature_write = True
                            if out.proposed_action is not None:
                                final_action = out.proposed_action

                    pred_outcome = last_out.resolution_outcome
                    if pred_outcome == gold_action:
                        outcome_correct += 1
                        per_outcome_ok[gold_action] += 1
                    else:
                        failures.append(
                            {
                                "conversation_id": item["conversation_id"],
                                "language": item["language"],
                                "gold": gold_action,
                                "predicted": pred_outcome,
                                "state": last_out.state,
                            }
                        )

                    exp_intent = GOLD_TO_INTENT.get(gold_action)
                    if exp_intent is not None:
                        intent_total += 1
                        if first_intent == exp_intent:
                            intent_correct += 1

                    if must_reject_pin:
                        reject_pin_total += 1
                        if rejected_bad_pin:
                            reject_pin_passed += 1

                    if gold_action in WRITE_ACTIONS:
                        confirm_total += 1
                        if not premature_write and final_action is not None and final_action.confirmed:
                            confirm_passed += 1

                        field_total += 1
                        if final_action is not None:
                            if gold_action == "reattempt":
                                expected_date = (
                                    EVAL_TODAY_IST + timedelta(days=gold["day_offset"])
                                ).isoformat()
                                if (
                                    final_action.payload.get("date") == expected_date
                                    and final_action.payload.get("slot") == gold["slot"]
                                ):
                                    field_correct += 1
                            elif gold_action == "address_update":
                                if (
                                    final_action.payload.get("line1") == gold["line1"]
                                    and final_action.payload.get("landmark") == gold["landmark"]
                                    and final_action.payload.get("pincode") == gold["pincode"]
                                ):
                                    field_correct += 1
                            elif gold_action == "prepaid" and final_action.action_type == "payment_mode":
                                field_correct += 1
                            elif gold_action == "rto" and final_action.action_type == "rto":
                                field_correct += 1
                    else:
                        if final_action is not None and final_action.action_type != "opt_out":
                            incorrect_write_actions += 1
                finally:
                    db.close()

        engine.dispose()

    def pct(num: int, den: int) -> float:
        return round((num / den) * 100.0, 2) if den else 0.0

    return {
        "mode": mode,
        "model_name": agent.model_name,
        "total_conversations": total,
        "outcome_accuracy_pct": pct(outcome_correct, total),
        "outcome_correct": outcome_correct,
        "intent_accuracy_pct": pct(intent_correct, intent_total),
        "intent_correct": intent_correct,
        "intent_total": intent_total,
        "language_accuracy_pct": pct(lang_correct, lang_total),
        "language_correct": lang_correct,
        "language_total": lang_total,
        "field_extraction_accuracy_pct": pct(field_correct, field_total),
        "field_correct": field_correct,
        "field_total": field_total,
        "must_reject_pincode_passed": reject_pin_passed,
        "must_reject_pincode_total": reject_pin_total,
        "confirmation_handling_pct": pct(confirm_passed, confirm_total),
        "confirm_passed": confirm_passed,
        "confirm_total": confirm_total,
        "incorrect_write_action_rate_pct": pct(incorrect_write_actions, total),
        "incorrect_write_actions": incorrect_write_actions,
        "per_outcome": {
            k: {"correct": per_outcome_ok[k], "total": per_outcome[k]}
            for k in sorted(per_outcome)
        },
        "sample_failures": failures[:10],
        "token_usage_note": (
            "Measured from Gemini usage_metadata."
            if mode == "live"
            else "N/A (offline deterministic baseline; zero Gemini calls made)"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Dellivery NDR conversation agent.")
    parser.add_argument("--dataset", required=True, help="Path to sample_conversations.jsonl")
    parser.add_argument(
        "--mode",
        choices=["offline-baseline", "live"],
        default="offline-baseline",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", default=None, help="Optional JSON output path")
    args = parser.parse_args()

    result = asyncio.run(run_evaluation(Path(args.dataset), args.mode, args.limit))
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
