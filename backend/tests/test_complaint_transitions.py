"""
tests/test_complaint_transitions.py

Unit tests for ComplaintService.transition_status against the
ALLOWED_TRANSITIONS graph (Module 9) — the piece of logic most likely to
have a subtle bug (an accidentally-allowed or accidentally-blocked
transition), and cheap to test exhaustively with fakes.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.core.exceptions import ValidationFailedError
from app.modules.complaints.service import ALLOWED_TRANSITIONS, ComplaintService


class _FakeComplaintRepo:
    def __init__(self, initial_status: str):
        self.complaint = SimpleNamespace(
            id="c1", status=initial_status, resolved_at=None, closed_at=None,
        )

    async def get_by_id(self, id_):
        return self.complaint if id_ == "c1" else None

    async def update(self, instance, **fields):
        for k, v in fields.items():
            setattr(instance, k, v)
        return instance


class _FakeHistoryRepo:
    def __init__(self):
        self.entries = []

    async def append(self, **kwargs):
        self.entries.append(kwargs)


def make_service(initial_status: str):
    repo = _FakeComplaintRepo(initial_status)
    history = _FakeHistoryRepo()
    service = ComplaintService(
        repository=repo, image_repository=None, history_repository=history,
        citizen_service=None, sla_repository=None, ward_detection_service=None,
    )
    return service, repo, history


@pytest.mark.asyncio
async def test_open_to_assigned_is_allowed():
    service, repo, history = make_service("OPEN")
    result = await service.transition_status(complaint_id="c1", new_status="ASSIGNED", changed_by="u1")
    assert result.status == "ASSIGNED"
    assert len(history.entries) == 1


@pytest.mark.asyncio
async def test_open_to_resolved_is_rejected_skipping_the_pipeline():
    service, repo, history = make_service("OPEN")
    with pytest.raises(ValidationFailedError):
        await service.transition_status(complaint_id="c1", new_status="RESOLVED", changed_by="u1")


@pytest.mark.asyncio
async def test_resolved_sets_resolved_at_timestamp():
    service, repo, history = make_service("PENDING_APPROVAL")
    result = await service.transition_status(complaint_id="c1", new_status="RESOLVED", changed_by="u1")
    assert result.resolved_at is not None


@pytest.mark.asyncio
async def test_rejected_is_terminal_no_transitions_allowed():
    assert ALLOWED_TRANSITIONS["REJECTED"] == set()
    service, repo, history = make_service("REJECTED")
    with pytest.raises(ValidationFailedError):
        await service.transition_status(complaint_id="c1", new_status="OPEN", changed_by="u1")


@pytest.mark.asyncio
async def test_every_non_terminal_status_has_at_least_one_outgoing_transition():
    terminal = {"REJECTED"}
    for status_name, transitions in ALLOWED_TRANSITIONS.items():
        if status_name in terminal:
            continue
        assert len(transitions) > 0, f"{status_name} has no outgoing transitions and isn't marked terminal"
