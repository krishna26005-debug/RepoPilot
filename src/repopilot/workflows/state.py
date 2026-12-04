"""Run state machine.

Every transition is checked against ALLOWED. Terminal states are final except
`awaiting_review`, which only a human reviewer can move on.
"""

from __future__ import annotations

from enum import Enum


class RunStatus(str, Enum):
    CREATED = "created"
    PREPARING = "preparing"
    RETRIEVING = "retrieving"
    PLANNING = "planning"
    REPRODUCING = "reproducing"
    PATCHING = "patching"
    VALIDATING = "validating"
    TESTING = "testing"
    AWAITING_REVIEW = "awaiting_review"
    NEEDS_CLARIFICATION = "needs_clarification"
    COULD_NOT_REPRODUCE = "could_not_reproduce"
    NO_PATCH = "no_patch"
    FAILED = "failed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


S = RunStatus
_STOP = {S.NEEDS_CLARIFICATION, S.COULD_NOT_REPRODUCE, S.NO_PATCH, S.FAILED}
ALLOWED = {
    S.CREATED: {S.PREPARING, S.FAILED},
    S.PREPARING: {S.RETRIEVING, S.FAILED},
    S.RETRIEVING: {S.PLANNING, S.FAILED},
    S.PLANNING: {S.REPRODUCING, S.PATCHING, S.NEEDS_CLARIFICATION, S.FAILED},
    S.REPRODUCING: {S.PATCHING} | _STOP,
    S.PATCHING: {S.VALIDATING} | _STOP,
    S.VALIDATING: {S.TESTING, S.PATCHING} | _STOP,
    S.TESTING: {S.AWAITING_REVIEW, S.PATCHING} | _STOP,
    S.AWAITING_REVIEW: {S.ACCEPTED, S.REJECTED, S.CHANGES_REQUESTED},
    S.CHANGES_REQUESTED: {S.ACCEPTED, S.REJECTED, S.CHANGES_REQUESTED},
    S.ACCEPTED: set(), S.REJECTED: set(),
    S.NEEDS_CLARIFICATION: set(), S.COULD_NOT_REPRODUCE: set(), S.NO_PATCH: set(), S.FAILED: set(),
}
REVIEW_DECISIONS = {"accept": S.ACCEPTED, "reject": S.REJECTED, "request_changes": S.CHANGES_REQUESTED}


class InvalidTransition(RuntimeError):
    pass


def check_transition(current: RunStatus, new: RunStatus) -> RunStatus:
    if new not in ALLOWED[current]:
        raise InvalidTransition(f"{current.value} -> {new.value} is not allowed")
    return new
