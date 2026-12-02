from ucm_console import create_app


def test_health():
    resp = create_app().test_client().get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
