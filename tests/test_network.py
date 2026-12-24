from mediarelay.network import Manager, validate_wifi


def test_ap_policy_requires_consecutive_failures_and_recovers(monkeypatch, tmp_path):
    manager = Manager.__new__(Manager)
    manager.interface = "wifi-test"
    manager.active = lambda: (
        "station" if not changes or changes[-1][1] == "down" else "hotspot"
    )
    manager.hotspot = ("hotspot", None, None)
    manager.preferred = tmp_path / "wifi"
    manager.online_checks = 0
    manager.offline_checks = 0
    manager.last_retry = 0
    manager.retry_after = 300
    connections = iter([False, False, True, True])
    manager.internet = lambda: next(connections)
    changes = []
    monkeypatch.setattr(
        "mediarelay.network.nm", lambda *args, **kwargs: changes.append(args)
    )
    manager.reconcile()
    assert manager.state == "checking" and changes == []
    manager.reconcile()
    assert manager.state == "hotspot" and changes[-1][:4] == (
        "connection",
        "up",
        "uuid",
        "hotspot",
    )
    manager.reconcile()
    assert len(changes) == 1
    manager.reconcile()
    assert manager.state == "online" and changes[-1] == (
        "connection",
        "down",
        "uuid",
        "hotspot",
    )


def test_wifi_credentials_validation():
    validate_wifi("My network", "letters and spaces", 1)
