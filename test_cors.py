from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


def test_a_listed_address_is_allowed():
    reply = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert reply.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_an_unknown_address_is_not_allowed():
    reply = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in reply.headers


def test_the_browser_check_before_login_passes():
    reply = client.options(
        "/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert reply.status_code == 200
    assert reply.headers["access-control-allow-origin"] == "http://localhost:5173"
