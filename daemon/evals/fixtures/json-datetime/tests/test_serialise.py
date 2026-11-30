import json
from datetime import datetime

from src.serialise import to_json


def test_datetime_serialises_as_iso_string():
    result = json.loads(to_json({"at": datetime(2026, 1, 2, 3, 4, 5)}))
    assert result == {"at": "2026-01-02T03:04:05"}


def test_plain_data_unchanged():
    assert json.loads(to_json({"a": 1})) == {"a": 1}
