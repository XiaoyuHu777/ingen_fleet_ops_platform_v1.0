"""The no-build dashboard is served from a constrained set of local assets."""

from fastapi.testclient import TestClient
from pydantic import SecretStr

from services.controller.app import create_app
from services.controller.config import ControllerSettings


def test_dashboard_assets_and_browser_boundaries() -> None:
    app = create_app(
        ControllerSettings(
            _env_file=None,
            postgres_db="test",
            postgres_user="test",
            postgres_password=SecretStr("test"),
            operator_api_key=SecretStr("test-operator"),
        ),
        start_worker=False,
    )
    with TestClient(app) as client:
        page = client.get("/dashboard")
        assert page.status_code == 200
        assert 'type="password"' in page.text
        assert 'name="operator-key"' not in page.text
        assert page.headers["Cache-Control"] == "no-store"
        csp = page.headers["Content-Security-Policy"]
        assert "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
        assets = {"dashboard.css": "text/css", "dashboard.js": "text/javascript"}
        for name, media_type in assets.items():
            route = f"/dashboard/assets/{name}"
            assert route in page.text
            asset = client.get(route)
            assert asset.status_code == 200
            assert asset.headers["Content-Type"].split(";", 1)[0] == media_type
            assert asset.headers["X-Content-Type-Options"] == "nosniff"
        assert client.get("/dashboard/assets/index.html").status_code == 404
        assert "/dashboard" not in client.get("/openapi.json").json()["paths"]
        assert client.get("/v1/rollouts").status_code == 401
