import asyncio
import aiohttp
import pytest
import re

PROM_URL = "http://localhost:8000/metrics"
TRIGGER_URL = "http://localhost:8080/trigger/bench-example"

def parse_counter(text, name, labels=None):
    """Return float value of counter/histogram sample."""
    if labels:
        lab = ",".join(f'{k}="{v}"' for k, v in labels.items())
        pattern = rf'^{re.escape(name)}\{{{lab}\}}\s+([0-9\.eE+-]+)$'
    else:
        pattern = rf'^{re.escape(name)}\s+([0-9\.eE+-]+)$'
    for line in text.splitlines():
        m = re.match(pattern, line.strip())
        if m:
            return float(m.group(1))
    return 0.0


@pytest.mark.asyncio
async def test_metrics_increment_on_trigger():
    """Check that Prometheus metrics increment after a trigger."""
    async with aiohttp.ClientSession() as s:
        # Fetch current metrics
        r = await s.get(PROM_URL)
        before = await r.text()
        before_runs = parse_counter(before, "autobench_runs_total", {"status": "success"})
        before_requests = parse_counter(before, "autobench_requests_total", {"endpoint": "/trigger"})

        # Trigger one rule
        tr = await s.post(TRIGGER_URL)
        assert tr.status in (200, 201)
        _ = await tr.json()

        # Wait a moment for update
        await asyncio.sleep(0.5)

        # Fetch metrics again
        r2 = await s.get(PROM_URL)
        after = await r2.text()
        after_runs = parse_counter(after, "autobench_runs_total", {"status": "success"})
        after_requests = parse_counter(after, "autobench_requests_total", {"endpoint": "/trigger"})

        print("Before runs:", before_runs, "→ After:", after_runs)
        print("Before requests:", before_requests, "→ After:", after_requests)

        assert after_runs >= before_runs + 1
        assert after_requests >= before_requests + 1