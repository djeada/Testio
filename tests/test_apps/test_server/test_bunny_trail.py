"""The picture puzzle is public and independent of classroom data."""

import pytest
from fastapi.testclient import TestClient

from testio.apps.server.app.testio_server import create_app
from testio.apps.server.database.connection_pool import ConnectionPool


@pytest.mark.parametrize("mode", ["teacher", "student"])
def test_bunny_trail_is_public_and_read_only(mode, monkeypatch):
    app = create_app(mode)
    with TestClient(app, follow_redirects=False) as client:
        home = client.get("/")
        assert 'href="/play"' in home.text
        assert "/static/img/bunny.svg" in home.text

        def no_database(*args, **kwargs):
            pytest.fail("The puzzle must not access the classroom databases")

        monkeypatch.setattr(ConnectionPool, "acquire", no_database)
        queue = app.state.execution_queue
        before = queue.get_stats()["total_submitted"]
        page = client.get("/play")
        assert page.status_code == 200
        assert page.template.name == "bunny_trail.html"
        assert "/static/js/bunny_trail.js" in page.text
        assert "/static/styles/bunny_trail.css" in page.text
        assert "set-cookie" not in page.headers
        assert client.post("/play", json={}).status_code == 405
        assert queue.get_stats()["total_submitted"] == before


def test_bunny_trail_assets_are_public(anon_client):
    for asset in (
        "js/bunny_trail.js",
        "js/bunny_puzzles.js",
        "styles/bunny_trail.css",
        "img/bunny.svg",
        "img/carrot.svg",
    ):
        response = anon_client.get("/static/" + asset, follow_redirects=False)
        assert response.status_code == 200, asset
        assert response.content
