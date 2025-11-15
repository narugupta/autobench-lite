import pytest
from aiohttp import web
from orchestrator import orchestrator

@pytest.mark.asyncio
async def test_health(aiohttp_client):
    app = orchestrator.create_app()
    client = await aiohttp_client(app)
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
