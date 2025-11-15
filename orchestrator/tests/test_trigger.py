import pytest
from aiohttp import web
from orchestrator import orchestrator

@pytest.mark.asyncio
async def test_list_rules(aiohttp_client, tmp_path, monkeypatch):
    p = tmp_path / "rules"
    p.mkdir()
    (p / "test.yaml").write_text("id: demo\nimage: busybox\ncmd: [\"echo\",\"hi\"]\n")
    monkeypatch.setattr(orchestrator, "RULES_DIR", str(p))
    app = web.Application()
    app.add_routes(orchestrator.routes)
    client = await aiohttp_client(app)
    resp = await client.get("/rules")
    assert resp.status == 200
    data = await resp.json()
    assert "demo" in data
