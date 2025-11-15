# orchestrator.py
"""
AutoBench-Lite orchestrator - robust Docker client init + simple HTTP API.

Fixes the common container issue where DOCKER_HOST inside the container contains
an unsupported scheme like "http+docker://..." which causes docker-py to raise:
  urllib3.exceptions.URLSchemeUnknown: Not supported URL scheme http+docker

Strategy:
 - Print & log the effective DOCKER_HOST and other Docker env vars at startup.
 - If DOCKER_HOST contains 'http+docker', remove it from environment (pop) so
   docker.from_env() falls back to unix socket (the mounted /var/run/docker.sock).
 - Try docker.from_env(); if it fails, try a fallback to DockerClient with
   unix:///var/run/docker.sock.
"""

import os, yaml
import logging
import asyncio
from aiohttp import web
from prometheus_client import start_http_server, Counter
import docker
from docker.errors import DockerException
# from orchestrator.db.logger import init_db
from orchestrator.logger import init_db, log_run
from prometheus_client import Counter, Histogram




# Use the same logger name you had in logs
logger = logging.getLogger("autobench-lite")
logging.basicConfig(level=logging.INFO)

# Prometheus metric
REQUEST_COUNT = Counter("autobench_requests_total", "Total API requests", ["endpoint"])

RUN_COUNT = Counter(
    "autobench_runs_total",
    "Total number of rule runs by status",
    ["status"]
)
RUN_DURATION = Histogram(
    "autobench_run_duration_seconds",
    "Duration of rule runs in seconds",
    buckets=[0.5, 1, 2, 5, 10, 20]
)

# Simple config
DOCKER_SOCKET_PATH = "/var/run/docker.sock"
DB_PATH = "/app/db/autobench.db"  # used by your logger.py (if imported)
WATCH_PORT = int(os.environ.get("PORT", 8080))
PROM_METRICS_PORT = 8000


# Path to rule directory
RULES_DIR = "/app/orchestrator/rules"

def load_rules():
    """Load all YAML rule definitions from RULES_DIR."""
    rules = []
    if not os.path.exists(RULES_DIR):
        return rules
    for f in os.listdir(RULES_DIR):
        if f.endswith(".yaml"):
            try:
                with open(os.path.join(RULES_DIR, f)) as fp:
                    rules.append(yaml.safe_load(fp))
            except Exception as e:
                print(f"[WARN] Failed to load {f}: {e}")
    return rules


# --------------------------------------------------------
# ✅ HTTP server routes
# --------------------------------------------------------
routes = web.RouteTableDef()

@routes.get("/rules")
async def list_rules(request):
    """List all available benchmark rules."""
    rules = load_rules()
    if not rules:
        raise web.HTTPNotFound(text="No rules found")
    return web.json_response(rules)

@routes.get("/health")
async def health(request):
    REQUEST_COUNT.labels("/health").inc()
    return web.json_response({"status": "ok"})

@routes.post("/trigger/{rule_id}")
async def trigger(request):
    REQUEST_COUNT.labels("/trigger").inc()
    rule_id = request.match_info["rule_id"]

    logger.info("Received trigger for rule: %s", rule_id)
    rules = load_rules()
    rule = next((r for r in rules if r["id"] == rule_id), None)
    if not rule:
        raise web.HTTPNotFound(text=f"Rule '{rule_id}' not found")

    import time
    try:
        client = docker.from_env()
        start = time.time()
        container = client.containers.run(
            rule["image"],
            rule["cmd"],
            detach=True,
            mem_limit=rule["resources"]["mem_limit"],
            cpu_shares=rule["resources"]["cpu_shares"],
        )
        logs = container.logs(stream=False).decode()
        container.wait(timeout=rule["timeout_seconds"])
        duration = round(time.time() - start, 2)

        # ✅ Log + update metrics
        RUN_COUNT.labels(status="success").inc()
        RUN_DURATION.observe(duration)

        logger.info("✅ Run completed for %s in %s seconds", rule_id, duration)
        await log_run(rule_id, "success", duration)

        return web.json_response({
            "rule": rule_id,
            "status": "success",
            "duration": duration,
            "logs": logs
        })

    except Exception as e:
        # ❌ Log + update failure metrics
        logger.error("❌ Run failed for %s: %s", rule_id, e)
        RUN_COUNT.labels(status="failed").inc()
        RUN_DURATION.observe(0)
        await log_run(rule_id, "failed", 0)
        raise web.HTTPInternalServerError(text=f"Error: {e}")




def debug_env():
    """Log key docker-related environment variables for debugging."""
    docker_env_vars = ["DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"]
    info = {k: os.environ.get(k) for k in docker_env_vars}
    # Avoid logging full certificates; only presence is useful
    logger.debug("Docker-related env: %s", info)
    # Also log an explicit line at INFO so it's visible in container logs:
    logger.info("[DEBUG] Effective DOCKER_HOST: %s", os.environ.get("DOCKER_HOST"))


def sanitize_docker_host():
    """
    Detect and remove/normalize bad DOCKER_HOST values before docker.from_env() call.

    Many environments (or incorrect passthroughs) may set DOCKER_HOST to something like:
      http+docker://localhost/v1.41
    docker-py (requests/urllib3) does not accept the scheme 'http+docker' -> URLSchemeUnknown.

    Strategy:
     - If DOCKER_HOST contains 'http+docker', remove it so docker.from_env() falls back
       to unix socket (assuming /var/run/docker.sock is mounted).
     - If you prefer a different behaviour, set DOCKER_HOST explicitly to "unix:///var/run/docker.sock".
    """
    dh = os.environ.get("DOCKER_HOST")
    if not dh:
        return

    low = dh.lower()
    if "http+docker" in low or low.startswith("http+docker://"):
        logger.warning("Detected unsupported DOCKER_HOST scheme inside container: %s", dh)
        # Remove it so docker.from_env() will fall back to the socket if present.
        os.environ.pop("DOCKER_HOST", None)
        logger.info("Removed DOCKER_HOST environment variable so docker.from_env() will use the unix socket.")
    # Add other normalizations if needed:
    # elif low.startswith("tcp://") and some policy: ...
    # For now, keep behaviour minimal and safe.


def get_docker_client():
    """
    Return a usable docker client. Tries docker.from_env() (after sanitization).
    If that fails, tries DockerClient(base_url='unix:///var/run/docker.sock').
    Raises DockerException if both fail.
    """
    debug_env()
    sanitize_docker_host()

    try:
        logger.info("Initializing Docker client via docker.from_env()...")
        client = docker.from_env()  # smart constructor
        # Try a quick call to confirm connection (fetch server version)
        client.version()  # may raise DockerException
        logger.info("✅ docker.from_env() succeeded.")
        return client
    except DockerException as ex:
        logger.error("❌ docker.from_env() failed: %s", ex)

    # Next fallback: explicitly try unix socket if present
    if os.path.exists(DOCKER_SOCKET_PATH):
        try:
            logger.info("Attempting DockerClient with unix socket %s ...", DOCKER_SOCKET_PATH)
            client = docker.DockerClient(base_url=f"unix://{DOCKER_SOCKET_PATH}")
            client.version()
            logger.info("✅ DockerClient via unix socket succeeded.")
            return client
        except DockerException as ex2:
            logger.error("Fallback DockerClient(unix socket) failed: %s", ex2)

    # Last attempt: try to remove any suspicious Docker env vars and retry once more
    for key in ["DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"]:
        os.environ.pop(key, None)
    try:
        logger.info("Retrying docker.from_env() after clearing env vars...")
        client = docker.from_env()
        client.version()
        logger.info("✅ docker.from_env() succeeded on retry.")
        return client
    except DockerException as ex3:
        logger.exception("Final attempt to connect to Docker daemon failed: %s", ex3)
        raise


async def start_prometheus_metrics_server():
    # start_http_server is blocking (starts a background thread). This call is quick.
    try:
        start_http_server(PROM_METRICS_PORT)
        logger.info("📊 Prometheus metrics available at :%d", PROM_METRICS_PORT)
    except Exception:
        logger.exception("Could not start Prometheus metrics server")


async def start_watch_in_background():
    # If you already have event_watcher.start_watcher implemented, call it here.
    try:
        # import locally to avoid circular import at module import-time in tests
        from orchestrator.event_watcher import start_watcher
        logger.info("Enabling Watcher...")
        # schedule watcher as a background task
        asyncio.create_task(start_watcher())
    except Exception:
        logger.exception("Watcher failed to start or module missing.")


async def init_app():
    app = web.Application()
    app.add_routes(routes)
    return app


def main():
    try:
        client = get_docker_client()
    except DockerException:
        logger.error("[ERROR] ❌ Failed to connect to Docker daemon: continuing in degraded mode.")
        client = None

    async def startup():
        await init_db()
        asyncio.create_task(start_prometheus_metrics_server())
        asyncio.create_task(start_watch_in_background())
        return await init_app()

    # Use one consistent event loop — aiohttp manages it internally
    app = asyncio.run(startup())
    web.run_app(app, host="0.0.0.0", port=WATCH_PORT)



if __name__ == "__main__":
    main()
