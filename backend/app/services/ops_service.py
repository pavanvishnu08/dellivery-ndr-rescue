"""Operations console query & mutation service backed strictly by database records."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from statistics import median
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.entities import (
    AIUsageLog,
    BrandConfiguration,
    Conversation,
    CustomerOptOut,
    HumanTakeover,
    Message,
    NDREvent,
    Reminder,
    Shipment,
    ShipmentAction,
)
from app.schemas.ops import (
    ActionItem,
    ConversationSummary,
    MessageItem,
    MetricDefinition,
    NDREventSummary,
    OpsOverviewMetrics,
    OpsOverviewResponse,
    PaginatedShipmentsResponse,
    ReminderItem,
    ShipmentDetailResponse,
    ShipmentListItem,
    TakeoverRecordItem,
    TimelineItem,
)
from app.services.timeline_service import TimelineEventTypes, TimelineService

METRIC_DEFINITIONS: list[MetricDefinition] = [
    MetricDefinition(
        key="contact_rate_pct",
        label="Contact Rate",
        formula="conversations with first_outbound_at / total conversations * 100",
        note="Measures outreach initiation only; does not indicate customer reply or delivery.",
    ),
    MetricDefinition(
        key="resolution_rate_pct",
        label="Resolution Rate",
        formula="conversations in state 'resolved' / total conversations * 100",
        note="A customer reply alone does not count as resolved.",
    ),
    MetricDefinition(
        key="reattempt_scheduling_rate_pct",
        label="Reattempt Scheduling Rate",
        formula="succeeded TMS 'reattempt' actions / total NDR events * 100",
        note="Scheduled reattempt is an operational action, NOT a delivered shipment.",
    ),
    MetricDefinition(
        key="actual_reattempt_success_rate_pct",
        label="Actual Reattempt Success Rate",
        formula="shipments with succeeded reattempt AND verified delivered_at / shipments with succeeded reattempt * 100",
        note="Only verified TMS delivery status counts as delivered.",
    ),
    MetricDefinition(
        key="confirmed_rto_rate_pct",
        label="Confirmed RTO Rate",
        formula="succeeded TMS 'rto' actions / total shipments * 100",
        note="Reflects confirmed TMS RTO write-backs only.",
    ),
    MetricDefinition(
        key="median_resolution_time_minutes",
        label="Median Resolution Time",
        formula="median(resolved_at - started_at) in minutes for resolved conversations",
        note="Null when no resolved conversations have timestamps.",
    ),
    MetricDefinition(
        key="ai_cost_per_conversation_inr",
        label="AI Cost / Conversation",
        formula="sum(ai_usage_logs.estimated_cost_inr) / distinct conversations with priced logs",
        note="Null unless explicit INR token pricing and actual Gemini token counts exist.",
    ),
    MetricDefinition(
        key="ai_cost_per_resolved_conversation_inr",
        label="AI Cost / Resolved Conversation",
        formula="sum(ai_usage_logs.estimated_cost_inr) / resolved conversations",
        note="Null unless priced AI usage logs and resolved conversations exist.",
    ),
    MetricDefinition(
        key="cost_per_rescued_shipment_inr",
        label="Cost / Rescued Shipment",
        formula="sum(ai_usage_logs.estimated_cost_inr) / verified delivered shipments",
        note="Excludes unmeasured messaging/infra costs; do not claim <= ₹10 target without full billing evidence.",
    ),
]


def _mask_customer_ref(phone_hash: str | None) -> str:
    if not phone_hash:
        return "Protected"
    return f"Cust ••••{phone_hash[-4:]}"


def _parse_date_bounds(
    from_date: str | None, to_date: str | None
) -> tuple[datetime | None, datetime | None]:
    start_dt: datetime | None = None
    end_dt: datetime | None = None
    try:
        if from_date:
            d = date.fromisoformat(from_date)
            start_dt = datetime.combine(d, time.min, tzinfo=timezone.utc)
        if to_date:
            d = date.fromisoformat(to_date)
            end_dt = datetime.combine(d + timedelta(days=1), time.min, tzinfo=timezone.utc)
    except ValueError as exc:
        raise AppError(
            code="INVALID_DATE_FILTER",
            message="Date filters must use YYYY-MM-DD format.",
            status_code=422,
        ) from exc
    return start_dt, end_dt


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round((num / den) * 100.0, 2)


def _recommended_next_action(
    *,
    shipment_status: str,
    opted_out: bool,
    human_takeover_active: bool,
    conv_state: str | None,
    ndr_reason: str | None,
) -> str:
    if opted_out or conv_state == "opted_out":
        return "No contact (opted out)"
    if shipment_status.upper() == "DELIVERED":
        return "None (verified delivered)"
    if shipment_status.upper() in ("RTO", "RTO_CONFIRMED", "RTO_INITIATED"):
        return "None (RTO initiated/confirmed)"
    if human_takeover_active or conv_state == "human_takeover":
        return "Operator response required"
    if conv_state == "action_pending":
        return "Verify/reconcile pending TMS action"
    if conv_state == "awaiting_confirmation":
        return "Await customer confirmation"
    if conv_state == "awaiting_details":
        return "Collect missing delivery details"
    if conv_state == "awaiting_customer":
        return "Await reply (or single reminder)"
    if conv_state in ("resolved", "closed"):
        return "Monitor final TMS delivery status"
    if ndr_reason == "ADDRESS_ISSUE":
        return "Start chat to collect address & landmark"
    if ndr_reason == "COD_NOT_READY":
        return "Offer prepaid switch or reattempt"
    if ndr_reason == "CUSTOMER_REFUSED":
        return "Confirm cancellation/RTO politely"
    return "Initiate NDR outreach"


def _confirmation_status(conv: Conversation) -> Literal[
    "not_requested", "awaiting_confirmation", "confirmed", "not_applicable"
]:
    if conv.state == "awaiting_confirmation":
        return "awaiting_confirmation"
    if conv.state in ("action_pending", "resolved") and conv.resolution_outcome in (
        "reattempt",
        "address_update",
        "prepaid",
        "rto",
    ):
        return "confirmed"
    if conv.state in ("closed", "opted_out", "human_takeover"):
        return "not_applicable"
    return "not_requested"


def _redact_extracted_fields(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not payload:
        return {}
    return {
        k: ("[REDACTED]" if k.lower() in ("line1", "phone", "name") else v)
        for k, v in payload.items()
        if k != "pincode_verified"
    }


def _to_action_item(row: ShipmentAction) -> ActionItem:
    return ActionItem(
        id=row.id,
        action_type=row.action_type,
        status=row.status,
        idempotency_key=row.idempotency_key,
        attempt_count=row.attempt_count,
        tms_response_code=row.tms_response_code,
        last_error=row.last_error,
        executed_at=row.executed_at,
        reconciled_at=row.reconciled_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        can_reconcile=row.status == "unknown",
        can_retry=row.status in ("unknown", "pending"),
    )


class OpsService:
    """Provides strictly DB-backed operational queries and safe operator mutations."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._timeline = TimelineService(db)

    def get_overview(
        self, *, from_date: str | None = None, to_date: str | None = None
    ) -> OpsOverviewResponse:
        start_dt, end_dt = _parse_date_bounds(from_date, to_date)

        # Fetch scoped rows cleanly (portable across PostgreSQL & SQLite)
        shipments_q = select(Shipment)
        ndr_q = select(NDREvent)
        conv_q = select(Conversation)
        act_q = select(ShipmentAction)
        opt_q = select(CustomerOptOut)
        ai_q = select(AIUsageLog)

        if start_dt is not None:
            shipments_q = shipments_q.where(Shipment.created_at >= start_dt)
            ndr_q = ndr_q.where(NDREvent.attempted_at >= start_dt)
            conv_q = conv_q.where(Conversation.started_at >= start_dt)
            act_q = act_q.where(ShipmentAction.created_at >= start_dt)
            opt_q = opt_q.where(CustomerOptOut.opted_out_at >= start_dt)
            ai_q = ai_q.where(AIUsageLog.created_at >= start_dt)
        if end_dt is not None:
            shipments_q = shipments_q.where(Shipment.created_at < end_dt)
            ndr_q = ndr_q.where(NDREvent.attempted_at < end_dt)
            conv_q = conv_q.where(Conversation.started_at < end_dt)
            act_q = act_q.where(ShipmentAction.created_at < end_dt)
            opt_q = opt_q.where(CustomerOptOut.opted_out_at < end_dt)
            ai_q = ai_q.where(AIUsageLog.created_at < end_dt)

        shipments = self._db.execute(shipments_q).scalars().all()
        ndrs = self._db.execute(ndr_q).scalars().all()
        convs = self._db.execute(conv_q).scalars().all()
        actions = self._db.execute(act_q).scalars().all()
        opt_rows = self._db.execute(opt_q).scalars().all()
        ai_logs = self._db.execute(ai_q).scalars().all()

        total_open_ndrs = sum(1 for n in ndrs if n.status.lower() == "open")
        contacted_customers = sum(1 for c in convs if c.first_outbound_at is not None)
        awaiting_customer_response = sum(
            1
            for c in convs
            if c.state in ("awaiting_customer", "awaiting_details", "awaiting_confirmation")
        )
        resolved_conversations = sum(1 for c in convs if c.state == "resolved")
        human_takeovers_active = sum(
            1 for c in convs if c.human_takeover_active or c.state == "human_takeover"
        )

        reattempts_scheduled = sum(
            1 for a in actions if a.action_type == "reattempt" and a.status == "succeeded"
        )
        address_updates = sum(
            1 for a in actions if a.action_type == "address" and a.status == "succeeded"
        )
        confirmed_rtos = sum(
            1 for a in actions if a.action_type == "rto" and a.status == "succeeded"
        )

        opted_out_shipment_count = sum(1 for s in shipments if s.opted_out)
        opt_outs = max(len(opt_rows), opted_out_shipment_count)

        verified_delivered_shipments = sum(1 for s in shipments if s.delivered_at is not None)
        reattempt_ship_ids = {
            a.shipment_id for a in actions if a.action_type == "reattempt" and a.status == "succeeded"
        }
        reattempt_delivered = sum(
            1 for s in shipments if s.id in reattempt_ship_ids and s.delivered_at is not None
        )

        resolution_minutes: list[float] = []
        for c in convs:
            if c.state == "resolved" and c.resolved_at and c.started_at:
                delta = (c.resolved_at - c.started_at).total_seconds() / 60.0
                if delta >= 0:
                    resolution_minutes.append(delta)
        median_res = round(float(median(resolution_minutes)), 2) if resolution_minutes else None

        priced_logs = [l for l in ai_logs if l.estimated_cost_inr is not None]
        total_ai_cost = sum(float(l.estimated_cost_inr or 0.0) for l in priced_logs)
        priced_conv_ids = {l.conversation_id for l in priced_logs}

        ai_cost_per_conv = (
            round(total_ai_cost / len(priced_conv_ids), 4) if priced_conv_ids else None
        )
        ai_cost_per_resolved = (
            round(total_ai_cost / resolved_conversations, 4)
            if priced_logs and resolved_conversations > 0
            else None
        )
        cost_per_rescued = (
            round(total_ai_cost / verified_delivered_shipments, 4)
            if priced_logs and verified_delivered_shipments > 0
            else None
        )

        metrics = OpsOverviewMetrics(
            contact_rate_pct=_pct(contacted_customers, len(convs)),
            resolution_rate_pct=_pct(resolved_conversations, len(convs)),
            reattempt_scheduling_rate_pct=_pct(reattempts_scheduled, len(ndrs)),
            actual_reattempt_success_rate_pct=_pct(reattempt_delivered, len(reattempt_ship_ids)),
            confirmed_rto_rate_pct=_pct(confirmed_rtos, len(shipments)),
            median_resolution_time_minutes=median_res,
            ai_cost_per_conversation_inr=ai_cost_per_conv,
            ai_cost_per_resolved_conversation_inr=ai_cost_per_resolved,
            cost_per_rescued_shipment_inr=cost_per_rescued,
            priced_ai_requests=len(priced_logs),
            total_ai_requests=len(ai_logs),
            definitions=METRIC_DEFINITIONS,
        )

        notice = (
            "All counts and metrics are calculated live from persisted database records. "
            "Scheduled reattempts and TMS write successes are tracked separately from verified delivered shipments."
        )
        return OpsOverviewResponse(
            date_from=from_date,
            date_to=to_date,
            total_open_ndrs=total_open_ndrs,
            contacted_customers=contacted_customers,
            awaiting_customer_response=awaiting_customer_response,
            resolved_conversations=resolved_conversations,
            reattempts_scheduled=reattempts_scheduled,
            address_updates=address_updates,
            confirmed_rtos=confirmed_rtos,
            opt_outs=opt_outs,
            human_takeovers_active=human_takeovers_active,
            verified_delivered_shipments=verified_delivered_shipments,
            metrics=metrics,
            data_notice=notice,
        )

    def list_shipments(
        self,
        *,
        search: str | None = None,
        reason_code: str | None = None,
        shipment_status: str | None = None,
        conversation_status: str | None = None,
        language: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        human_takeover: bool | None = None,
        opted_out: bool | None = None,
        sort_by: Literal["awb", "last_activity", "status", "reason_code"] = "last_activity",
        sort_dir: Literal["asc", "desc"] = "desc",
        page: int = 1,
        per_page: int = 20,
    ) -> PaginatedShipmentsResponse:
        start_dt, end_dt = _parse_date_bounds(date_from, date_to)

        shipments = self._db.execute(
            select(Shipment, BrandConfiguration.display_name)
            .join(BrandConfiguration, BrandConfiguration.id == Shipment.brand_id)
        ).all()

        # Preload latest NDR event, latest conversation, and active takeover per shipment
        all_ndrs = (
            self._db.execute(select(NDREvent).order_by(NDREvent.attempted_at.desc()))
            .scalars()
            .all()
        )
        latest_ndr: dict[str, NDREvent] = {}
        for ev in all_ndrs:
            latest_ndr.setdefault(ev.shipment_id, ev)

        all_convs = (
            self._db.execute(select(Conversation).order_by(Conversation.updated_at.desc()))
            .scalars()
            .all()
        )
        latest_conv: dict[str, Conversation] = {}
        for c in all_convs:
            latest_conv.setdefault(c.shipment_id, c)

        active_takeovers = (
            self._db.execute(
                select(HumanTakeover).where(HumanTakeover.status == "active")
            )
            .scalars()
            .all()
        )
        operator_by_conv = {t.conversation_id: t.assigned_operator for t in active_takeovers}

        search_q = search.strip().lower() if search else None
        filtered: list[ShipmentListItem] = []

        for sh, brand_name in shipments:
            ndr = latest_ndr.get(sh.id)
            conv = latest_conv.get(sh.id)
            conv_lang = (conv.detected_language if conv else None) or sh.preferred_language
            conv_state = conv.state if conv else None
            tk_active = bool(conv and (conv.human_takeover_active or conv.state == "human_takeover"))
            last_activity = conv.updated_at if conv else (ndr.attempted_at if ndr else sh.updated_at)
            if last_activity.tzinfo is None:
                last_activity = last_activity.replace(tzinfo=timezone.utc)

            if search_q:
                haystack = " ".join(
                    [
                        sh.awb.lower(),
                        brand_name.lower(),
                        (ndr.reason_code.lower() if ndr else ""),
                        sh.address_city.lower(),
                        sh.address_pincode.lower(),
                    ]
                )
                if search_q not in haystack:
                    continue
            if reason_code and (not ndr or ndr.reason_code.upper() != reason_code.upper()):
                continue
            if shipment_status and sh.status.upper() != shipment_status.upper():
                continue
            if conversation_status and conv_state != conversation_status:
                continue
            if language and (not conv_lang or conv_lang.lower() != language.lower()):
                continue
            if human_takeover is not None and tk_active != human_takeover:
                continue
            if opted_out is not None and sh.opted_out != opted_out:
                continue
            if start_dt is not None and last_activity < start_dt:
                continue
            if end_dt is not None and last_activity >= end_dt:
                continue

            filtered.append(
                ShipmentListItem(
                    awb=sh.awb,
                    brand=brand_name,
                    customer_masked=_mask_customer_ref(sh.customer_phone_hash),
                    ndr_reason=ndr.reason_code if ndr else None,
                    language=conv_lang,
                    shipment_status=sh.status,
                    conversation_id=conv.id if conv else None,
                    conversation_status=conv_state,
                    last_activity=last_activity,
                    assigned_operator=operator_by_conv.get(conv.id) if conv else None,
                    human_takeover_active=tk_active,
                    opted_out=sh.opted_out,
                    attempt_count=sh.attempt_count,
                    cod_amount_inr=round(sh.cod_amount_paise / 100.0, 2),
                    recommended_next_action=_recommended_next_action(
                        shipment_status=sh.status,
                        opted_out=sh.opted_out,
                        human_takeover_active=tk_active,
                        conv_state=conv_state,
                        ndr_reason=ndr.reason_code if ndr else None,
                    ),
                )
            )

        reverse = sort_dir == "desc"
        if sort_by == "awb":
            filtered.sort(key=lambda r: r.awb, reverse=reverse)
        elif sort_by == "status":
            filtered.sort(key=lambda r: r.shipment_status, reverse=reverse)
        elif sort_by == "reason_code":
            filtered.sort(key=lambda r: r.ndr_reason or "", reverse=reverse)
        else:
            filtered.sort(key=lambda r: r.last_activity, reverse=reverse)

        total = len(filtered)
        total_pages = max(1, (total + per_page - 1) // per_page)
        start_idx = (page - 1) * per_page
        page_items = filtered[start_idx : start_idx + per_page]

        return PaginatedShipmentsResponse(
            items=page_items,
            page=page,
            per_page=per_page,
            total=total,
            total_pages=total_pages,
        )

    def get_shipment_detail(self, awb: str) -> ShipmentDetailResponse:
        row = self._db.execute(
            select(Shipment, BrandConfiguration.display_name)
            .join(BrandConfiguration, BrandConfiguration.id == Shipment.brand_id)
            .where(Shipment.awb == awb)
        ).one_or_none()
        if row is None:
            raise AppError(
                code="SHIPMENT_NOT_FOUND",
                message=f"Shipment '{awb}' was not found.",
                status_code=404,
            )
        sh, brand_name = row

        ndrs = (
            self._db.execute(
                select(NDREvent)
                .where(NDREvent.shipment_id == sh.id)
                .order_by(NDREvent.attempt_no.desc())
            )
            .scalars()
            .all()
        )
        conv = self._db.execute(
            select(Conversation)
            .where(Conversation.shipment_id == sh.id)
            .order_by(Conversation.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()

        messages: list[MessageItem] = []
        takeovers: list[TakeoverRecordItem] = []
        reminders: list[ReminderItem] = []
        conv_summary: ConversationSummary | None = None

        if conv is not None:
            msg_rows = (
                self._db.execute(
                    select(Message)
                    .where(Message.conversation_id == conv.id)
                    .order_by(Message.seq_no.asc())
                )
                .scalars()
                .all()
            )
            messages = [
                MessageItem(
                    id=m.id,
                    seq_no=m.seq_no,
                    direction=m.direction,
                    sender_type=m.sender_type,
                    text=m.text,
                    detected_intent=m.detected_intent,
                    detected_language=m.detected_language,
                    confidence=m.confidence,
                    created_at=m.created_at,
                )
                for m in msg_rows
            ]
            tk_rows = (
                self._db.execute(
                    select(HumanTakeover)
                    .where(HumanTakeover.conversation_id == conv.id)
                    .order_by(HumanTakeover.taken_over_at.desc())
                )
                .scalars()
                .all()
            )
            takeovers = [
                TakeoverRecordItem(
                    id=t.id,
                    assigned_operator=t.assigned_operator,
                    reason=t.reason,
                    previous_state=t.previous_state,
                    status=t.status,
                    notes=t.notes,
                    taken_over_at=t.taken_over_at,
                    released_at=t.released_at,
                    released_by=t.released_by,
                    release_notes=t.release_notes,
                )
                for t in tk_rows
            ]
            rem_rows = (
                self._db.execute(
                    select(Reminder)
                    .where(Reminder.conversation_id == conv.id)
                    .order_by(Reminder.created_at.desc())
                )
                .scalars()
                .all()
            )
            reminders = [
                ReminderItem(
                    id=r.id,
                    reminder_no=r.reminder_no,
                    scheduled_for=r.scheduled_for,
                    sent_at=r.sent_at,
                    status=r.status,
                )
                for r in rem_rows
            ]
            conv_summary = ConversationSummary(
                id=conv.id,
                state=conv.state,
                channel=conv.channel,
                detected_language=conv.detected_language,
                last_intent=conv.last_intent,
                last_confidence=conv.last_confidence,
                resolution_outcome=conv.resolution_outcome,
                human_takeover_active=conv.human_takeover_active,
                reminder_count=conv.reminder_count,
                pending_action_type=conv.pending_action_type,
                extracted_fields=_redact_extracted_fields(conv.pending_action_payload),
                confirmation_status=_confirmation_status(conv),
                started_at=conv.started_at,
                first_outbound_at=conv.first_outbound_at,
                resolved_at=conv.resolved_at,
            )

        action_rows = (
            self._db.execute(
                select(ShipmentAction)
                .where(ShipmentAction.shipment_id == sh.id)
                .order_by(ShipmentAction.created_at.desc())
            )
            .scalars()
            .all()
        )
        timeline_rows = self._timeline.list_for_awb(sh.awb)

        return ShipmentDetailResponse(
            awb=sh.awb,
            brand=brand_name,
            customer_masked=_mask_customer_ref(sh.customer_phone_hash),
            shipment_status=sh.status,
            payment_mode=sh.payment_mode,
            cod_amount_inr=round(sh.cod_amount_paise / 100.0, 2),
            address_city=sh.address_city,
            address_pincode=sh.address_pincode,
            address_landmark=sh.address_landmark,
            next_attempt_date=sh.next_attempt_date,
            next_attempt_slot=sh.next_attempt_slot,
            opted_out=sh.opted_out,
            delivered_at=sh.delivered_at,
            rto_confirmed_at=sh.rto_confirmed_at,
            attempt_count=sh.attempt_count,
            recommended_next_action=_recommended_next_action(
                shipment_status=sh.status,
                opted_out=sh.opted_out,
                human_takeover_active=bool(conv and conv.human_takeover_active),
                conv_state=conv.state if conv else None,
                ndr_reason=ndrs[0].reason_code if ndrs else None,
            ),
            ndr_events=[
                NDREventSummary(
                    ndr_id=n.ndr_id,
                    source=n.source,
                    status=n.status,
                    reason_code=n.reason_code,
                    courier_remark=n.courier_remark,
                    attempt_no=n.attempt_no,
                    attempted_at=n.attempted_at,
                )
                for n in ndrs
            ],
            conversation=conv_summary,
            messages=messages,
            timeline=[TimelineItem(**t) for t in timeline_rows],
            actions=[_to_action_item(a) for a in action_rows],
            takeover_history=takeovers,
            reminders=reminders,
        )

    def send_operator_message(
        self, *, conversation_id: str, operator: str, text: str
    ) -> tuple[MessageItem, str]:
        """Allow an operator to reply ONLY while human takeover is active and not opted out."""
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one_or_none()
        if conv is None:
            raise AppError(
                code="CONVERSATION_NOT_FOUND",
                message=f"Conversation '{conversation_id}' was not found.",
                status_code=404,
            )
        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == conv.shipment_id)
        ).scalar_one()
        if shipment.opted_out or conv.state == "opted_out":
            raise AppError(
                code="CUSTOMER_OPTED_OUT",
                message="Cannot message a customer who has opted out.",
                status_code=409,
            )
        if not (conv.human_takeover_active or conv.state == "human_takeover"):
            raise AppError(
                code="TAKEOVER_REQUIRED",
                message="Take over the conversation before sending an operator reply.",
                status_code=409,
            )

        max_seq = (
            self._db.scalar(
                select(func.max(Message.seq_no)).where(Message.conversation_id == conv.id)
            )
            or 0
        )
        now = datetime.now(timezone.utc)
        msg = Message(
            conversation_id=conv.id,
            direction="OUTBOUND",
            sender_type="HUMAN_OPS",
            seq_no=max_seq + 1,
            text=text.strip(),
            detected_language=conv.detected_language,
            created_at=now,
        )
        self._db.add(msg)
        self._db.flush()
        if conv.first_outbound_at is None:
            conv.first_outbound_at = now

        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.CUSTOMER_CONTACTED,
            actor="HUMAN_OPS",
            source="ops_console",
            dedupe_key=f"ops_msg:{msg.id}",
            summary=f"Operator '{operator.strip()}' sent a manual message.",
            metadata={"conversation_id": conv.id, "operator": operator.strip(), "message_id": msg.id},
            occurred_at=now,
        )
        self._db.commit()
        self._db.refresh(msg)
        return (
            MessageItem(
                id=msg.id,
                seq_no=msg.seq_no,
                direction=msg.direction,
                sender_type=msg.sender_type,
                text=msg.text,
                detected_intent=msg.detected_intent,
                detected_language=msg.detected_language,
                confidence=msg.confidence,
                created_at=msg.created_at,
            ),
            conv.state,
        )
