from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from server.contracts import PairingPending, TvSession
from server.pairing import PairingExpired, PairingThrottled, SQLitePairings


def test_only_initiating_tv_can_redeem_approval_once_across_workers(tmp_path):
    path = tmp_path / "pairings.sqlite3"
    first, second = SQLitePairings(path), SQLitePairings(path)
    a = first.create("device-a")
    b = first.create("device-b")
    assert isinstance(second.redeem(a.device_secret), PairingPending)
    first.approve(a.code, "web-user")
    assert isinstance(second.redeem(b.device_secret), PairingPending)

    def redeem(service):
        try:
            return service.redeem(a.device_secret)
        except PairingExpired:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(redeem, (first, second)))
    session = next(x for x in results if isinstance(x, TvSession))
    assert results.count(None) == 1
    session_id = second.session_id(session.token)
    assert session_id is not None
    assert second.revoke(session_id, "web-owner", source="web")
    assert first.session_id(session.token) is None


def test_expiry_and_rate_limit(tmp_path):
    tick = datetime(2026, 12, 3, tzinfo=timezone.utc)
    service = SQLitePairings(tmp_path / "pairings.sqlite3", clock=lambda: tick)
    request = service.create("device")
    for _ in range(9):
        service.create("device")
    with pytest.raises(PairingThrottled):
        service.create("device")
    service.create("other-device")
    tick += timedelta(minutes=11)
    with pytest.raises(PairingExpired):
        service.approve(request.code, "web-user")
    with pytest.raises(PairingExpired):
        service.redeem(request.device_secret)
    fresh = service.create("device")
    service.approve(fresh.code, "web-user")
    session = service.redeem(fresh.device_secret)
    assert isinstance(session, TvSession)
    tick = session.expires_at
    assert service.session_id(session.token) is None
