from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from lifetrace.services.sync_service import (
    graph_datetime,
    microsoft_event_to_todo_create,
    microsoft_task_to_todo_create,
    microsoft_task_to_todo_update,
    parse_graph_datetime,
    stable_hash,
    todo_has_calendar_time,
    todo_to_microsoft_event_payload,
    todo_to_microsoft_task_payload,
)

PERCENT_COMPLETE_DONE = 100


def test_todo_to_microsoft_task_payload_maps_core_fields() -> None:
    todo = {
        "name": "Submit report",
        "summary": "Submit report",
        "description": "Upload final PDF",
        "priority": "high",
        "status": "completed",
        "due": datetime(2026, 6, 8, 9, 0, tzinfo=UTC),
        "completed_at": datetime(2026, 6, 8, 8, 0, tzinfo=UTC),
    }

    payload = todo_to_microsoft_task_payload(todo)

    assert payload["title"] == "Submit report"
    assert payload["body"]["content"] == "Upload final PDF"
    assert payload["status"] == "completed"
    assert payload["importance"] == "high"
    assert payload["dueDateTime"]["timeZone"] == "UTC"


def test_microsoft_task_to_todo_create_and_update_maps_status_and_dates() -> None:
    task = {
        "id": "task-1",
        "title": "Read paper",
        "body": {"content": "CASM notes"},
        "status": "completed",
        "importance": "low",
        "dueDateTime": {"dateTime": "2026-06-08T10:00:00", "timeZone": "UTC"},
        "completedDateTime": {"dateTime": "2026-06-08T09:00:00", "timeZone": "UTC"},
    }

    created = microsoft_task_to_todo_create(task)
    updated = microsoft_task_to_todo_update(task)

    assert created.uid == "task-1"
    assert created.status.value == "completed"
    assert created.priority.value == "low"
    assert created.percent_complete == PERCENT_COMPLETE_DONE
    assert updated.completed_at == datetime(2026, 6, 8, 9, 0, tzinfo=UTC)


def test_todo_to_microsoft_event_payload_defaults_end_time() -> None:
    start = datetime(2026, 6, 8, 12, 0, tzinfo=UTC)
    todo = {
        "name": "Project sync",
        "description": "Discuss sync rollout",
        "priority": "medium",
        "dtstart": start,
        "location": "Teams",
        "categories": "work,planning",
    }

    payload = todo_to_microsoft_event_payload(todo)

    assert payload["subject"] == "Project sync"
    assert payload["start"]["dateTime"] == "2026-06-08T12:00:00"
    assert payload["end"]["dateTime"] == "2026-06-08T12:30:00"
    assert payload["location"]["displayName"] == "Teams"
    assert payload["categories"] == ["work", "planning"]


def test_microsoft_event_to_todo_create_maps_calendar_fields() -> None:
    event = {
        "id": "event-1",
        "iCalUId": "ical-1",
        "subject": "Lecture",
        "body": {"content": "Room 301"},
        "importance": "normal",
        "start": {"dateTime": "2026-06-08T13:00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-06-08T14:00:00", "timeZone": "UTC"},
        "isAllDay": False,
        "location": {"displayName": "Room 301"},
        "categories": ["school"],
    }

    todo = microsoft_event_to_todo_create(event)

    assert todo.uid == "ical-1"
    assert todo.item_type.value == "VEVENT"
    assert todo.dtstart == datetime(2026, 6, 8, 13, 0, tzinfo=UTC)
    assert todo.location == "Room 301"
    assert todo.categories == "school"


def test_parse_and_format_graph_datetime_are_stable() -> None:
    dt = datetime(2026, 6, 8, 15, 0, tzinfo=UTC)

    payload = graph_datetime(dt, "UTC")
    parsed = parse_graph_datetime(payload)

    assert payload == {"dateTime": "2026-06-08T15:00:00", "timeZone": "UTC"}
    assert parsed == dt


def test_graph_datetime_normalizes_non_utc_values() -> None:
    shanghai = timezone(timedelta(hours=8))
    dt = datetime(2026, 6, 8, 23, 30, tzinfo=shanghai)

    payload = graph_datetime(dt, "Asia/Shanghai")

    assert payload == {"dateTime": "2026-06-08T15:30:00", "timeZone": "UTC"}


def test_stable_hash_ignores_dict_order() -> None:
    assert stable_hash({"a": 1, "b": 2}) == stable_hash({"b": 2, "a": 1})


def test_todo_has_calendar_time() -> None:
    assert todo_has_calendar_time({"name": "No time"}) is False
    assert todo_has_calendar_time({"name": "Timed", "due": "2026-06-08T00:00:00Z"}) is True
