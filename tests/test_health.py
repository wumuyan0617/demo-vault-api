from app.server import app


def test_health():
    client = app.test_client()
    assert client.get("/health").status_code == 200
