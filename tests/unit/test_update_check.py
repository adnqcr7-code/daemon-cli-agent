import httpx

from daemon.update_check import check_for_update


def _response(payload, status_code=200):
    return httpx.Response(
        status_code,
        json=payload,
        request=httpx.Request("GET", "https://api.github.com/releases/latest"),
    )


class _FakeClient:
    """Stand-in for daemon.http_client.sync_client().

    update_check fetches through sync_client (the NO_PROXY-safe
    client), not httpx.get — mocking httpx.get left these tests
    hitting the real GitHub API.
    """

    def __init__(self, get):
        self.get = get

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _mock_get(monkeypatch, get):
    monkeypatch.setattr(
        "daemon.http_client.sync_client",
        lambda **kwargs: _FakeClient(get),
    )


def test_update_check_reports_new_release_and_caches_it(tmp_path, monkeypatch):
    calls = []

    def fake_get(*args, **kwargs):
        calls.append((args, kwargs))
        return _response({"tag_name": "v0.2.0"})

    _mock_get(monkeypatch, fake_get)

    assert check_for_update("0.1.0", tmp_path, now=1000) == "0.2.0"
    assert check_for_update("0.1.0", tmp_path, now=1001) == "0.2.0"
    assert len(calls) == 1
    assert calls[0][1]["timeout"].read == 2.0


def test_update_check_does_not_report_same_or_older_version(tmp_path, monkeypatch):
    _mock_get(monkeypatch, lambda *args, **kwargs: _response({"tag_name": "v0.1.0"}))
    assert check_for_update("0.1.0", tmp_path, now=1000) is None


def test_update_check_normalizes_trailing_zero_components(tmp_path, monkeypatch):
    _mock_get(monkeypatch, lambda *args, **kwargs: _response({"tag_name": "v0.1"}))
    assert check_for_update("0.1.0", tmp_path, now=1000) is None


def test_update_check_uses_cached_release_when_network_fails(tmp_path, monkeypatch):
    _mock_get(monkeypatch, lambda *args, **kwargs: _response({"tag_name": "v0.3.0"}))
    assert check_for_update("0.1.0", tmp_path, now=1000) == "0.3.0"

    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    _mock_get(monkeypatch, fail)
    assert check_for_update("0.1.0", tmp_path, now=1000 + 86401) == "0.3.0"


def test_update_check_ignores_invalid_release_tag(tmp_path, monkeypatch):
    _mock_get(monkeypatch, lambda *args, **kwargs: _response({"tag_name": "release-next"}))
    assert check_for_update("0.1.0", tmp_path, now=1000) is None


def test_update_check_handles_missing_release(tmp_path, monkeypatch):
    _mock_get(monkeypatch, lambda *args, **kwargs: _response({}, status_code=404))
    assert check_for_update("0.1.0", tmp_path, now=1000) is None
    assert check_for_update("0.1.0", tmp_path, now=1001) is None
