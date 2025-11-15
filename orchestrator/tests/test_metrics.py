import aiohttp
import pytest

# Define the base URLs (inside Docker these might differ, but on your host they’re correct)
BASE_URL = "http://localhost:8080"
METRICS_URL = "http://localhost:8000/metrics"

@pytest.mark.asyncio
async def test_metrics_update_after_trigger():
    """
    ✅ Functional reliability test:
    Ensure that triggering a rule updates Prometheus metrics.
    """
    async with aiohttp.ClientSession() as session:
        # Step 1: Trigger the rule
        async with session.post(f"{BASE_URL}/trigger/bench-example") as resp:
            assert resp.status == 200, "Trigger API failed"
            trigger_output = await resp.json()
            assert trigger_output["status"] == "success"

        # Step 2: Fetch Prometheus metrics
        async with session.get(METRICS_URL) as metrics_resp:
            assert metrics_resp.status == 200, "Prometheus metrics not reachable"
            metrics_text = await metrics_resp.text()

        # Step 3: Validate expected metrics
        assert "autobench_runs_total" in metrics_text, "Missing run counter"
        assert "success" in metrics_text, "Success label missing"
        assert "autobench_run_duration_seconds" in metrics_text, "Duration histogram missing"
