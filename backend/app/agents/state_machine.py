"""Explicit conversation state machine preventing invalid transitions."""

from __future__ import annotations

from app.schemas.conversation import ConversationState


class InvalidStateTransitionError(ValueError):
    """Raised when attempting a disallowed conversation state transition."""


ALLOWED_TRANSITIONS: dict[ConversationState, frozenset[ConversationState]] = {
    "initiated": frozenset(
        {"awaiting_customer", "human_takeover", "opted_out", "closed"}
    ),
    "awaiting_customer": frozenset(
        {
            "awaiting_customer",
            "intent_identified",
            "awaiting_details",
            "awaiting_confirmation",
            "human_takeover",
            "opted_out",
            "closed",
        }
    ),
    "intent_identified": frozenset(
        {
            "awaiting_customer",
            "awaiting_details",
            "awaiting_confirmation",
            "human_takeover",
            "opted_out",
            "closed",
        }
    ),
    "awaiting_details": frozenset(
        {
            "awaiting_details",
            "awaiting_confirmation",
            "intent_identified",
            "human_takeover",
            "opted_out",
            "closed",
        }
    ),
    "awaiting_confirmation": frozenset(
        {
            "awaiting_confirmation",
            "awaiting_details",
            "awaiting_customer",
            "action_pending",
            "human_takeover",
            "opted_out",
            "closed",
        }
    ),
    "action_pending": frozenset(
        {"action_pending", "resolved", "human_takeover", "opted_out", "closed"}
    ),
    "resolved": frozenset({"resolved", "opted_out"}),
    "closed": frozenset({"closed", "opted_out"}),
    "human_takeover": frozenset({"human_takeover", "resolved", "closed", "opted_out"}),
    "opted_out": frozenset({"opted_out"}),
}

TERMINAL_OR_LOCKED_STATES: frozenset[ConversationState] = frozenset(
    {"resolved", "closed", "human_takeover", "opted_out"}
)


def can_transition(current: ConversationState, target: ConversationState) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def validate_transition(current: ConversationState, target: ConversationState) -> ConversationState:
    """Validate and return target state or raise InvalidStateTransitionError."""
    if not can_transition(current, target):
        raise InvalidStateTransitionError(
            f"Invalid conversation state transition: '{current}' -> '{target}'"
        )
    return target
