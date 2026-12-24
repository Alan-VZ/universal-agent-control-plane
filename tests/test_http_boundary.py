"""Exercise the launcher and HTTP routing without starting a network listener."""

import sys
from collections import Counter
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from starlette.responses import Response
from starlette.routing import Mount

from universal_agent_control_plane import api


@pytest.mark.parametrize("host", [None, "localhost", "127.0.0.1", "::1", "0.0.0.0", "::", "192.0.2.1", "example.org"])
def test_gateway_bind(monkeypatch, host):
    run = Mock()
    monkeypatch.setattr(api.uvicorn, "run", run)
    monkeypatch.setattr(api, "configure_logging", Mock())
    monkeypatch.setattr(sys, "argv", ["gateway"] + (["--host", host] if host else []))
    if host in (None, "localhost", "127.0.0.1", "::1"):
        api.main()
        run.assert_called_once_with(api.app, host=host or "127.0.0.1", port=8000)
    else:
        with pytest.raises(ValueError, match="localhost"):
            api.main()
        run.assert_not_called()


def test_gateway_route_inventory(monkeypatch):
    """Report current middleware coverage without requiring gaps to persist."""
    probes = [{}, {"host": "invalid.example"}, {"origin": "https://invalid.example"}]
    counts = Counter()
    routes = []
    mounts = []
    for route in api.app.routes:
        if isinstance(route, Mount):
            mounts.append(route.app)
            continue
        monkeypatch.setattr(route, "app", Response(status_code=204))
        path = route.path_format
        for key in route.param_convertors:
            path = path.replace("{" + key + "}", "sample")
        routes.extend((method, path) for method in sorted(route.methods))

    assert mounts == [api.mcp_app]
    # The SDK session manager can enter its lifespan only once per instance.
    isolated = api.mcp.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True, host="127.0.0.1",
    )
    mount = next(route for route in api.app.routes if isinstance(route, Mount))
    monkeypatch.setattr(mount, "app", isolated)
    monkeypatch.setattr(api, "mcp_app", isolated)
    assert routes
    with TestClient(api.app, base_url="http://127.0.0.1:8000") as client:
        for method, path in routes:
            for headers in probes:
                status = client.request(method, path, headers=headers, follow_redirects=False).status_code
                assert status in ({204, 400, 403, 421} if headers else {204}), (method, path)
                counts[next(iter(headers), "local"), status] += 1
        print("REST and docs", counts)
        for method in ("POST", "GET", "DELETE"):
            for headers in probes:
                if method != "POST" and not headers:
                    continue  # Avoid opening a streaming session.
                response = client.request(
                    method, "/mcp",
                    headers={"accept": "application/json, text/event-stream", **headers},
                    json={"jsonrpc": "2.0", "id": 1, "method": "ping"} if method == "POST" else None,
                )
                if not headers:
                    assert response.status_code == 200
                else:
                    assert response.status_code in {400, 403, 421}
