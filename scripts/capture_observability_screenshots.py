"""Render live backend logs, /ready & /metrics, and LangGraph/LLM trace tables into crisp PNGs."""

import html
import json
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright

MEDIA_DIR = Path("docs/media")


def render_terminal_png(title: str, subtitle: str, body_text: str, out_path: Path) -> None:
    escaped = html.escape(body_text)
    doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{
    margin: 0; padding: 28px; background: #0f172a; color: #e2e8f0;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  .card {{
    background: #020617; border: 1px solid #1e293b; border-radius: 12px;
    padding: 20px 24px; box-shadow: 0 10px 30px rgba(0,0,0,0.45);
  }}
  .hdr {{ display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 14px; border-bottom: 1px solid #1e293b; padding-bottom: 10px; }}
  .title {{ font-size: 16px; font-weight: 700; color: #38bdf8; }}
  .sub {{ font-size: 12px; color: #94a3b8; }}
  pre {{ margin: 0; font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; color: #cbd5e1; }}
</style>
</head>
<body>
  <div class="card">
    <div class="hdr">
      <div class="title">{html.escape(title)}</div>
      <div class="sub">{html.escape(subtitle)}</div>
    </div>
    <pre>{escaped}</pre>
  </div>
</body>
</html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1320, "height": 820})
        page.set_content(doc)
        page.screenshot(path=str(out_path), full_page=True)
        browser.close()


def main() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Backend structured JSON logs
    log_path = Path("/tmp/api.log")
    if log_path.exists():
        lines = [ln for ln in log_path.read_text(errors="ignore").splitlines() if '"http_request"' in ln or '"event"' in ln]
        sample_logs = "\n".join(lines[-22:])
    else:
        sample_logs = "No /tmp/api.log found."
    render_terminal_png(
        "Backend Structured JSON Logs (structlog + Correlation IDs)",
        "services/api — uvicorn :8000",
        sample_logs,
        MEDIA_DIR / "07-backend-structured-logs.png",
    )

    # 2. /ready & /metrics
    ready_out = subprocess.check_output(["curl", "-s", "http://127.0.0.1:8000/ready"], text=True)
    metrics_out = subprocess.check_output(["curl", "-s", "http://127.0.0.1:8000/metrics"], text=True)
    combined_obs = (
        "$ curl -s http://127.0.0.1:8000/ready | jq\n"
        + json.dumps(json.loads(ready_out), indent=2)
        + "\n\n$ curl -s http://127.0.0.1:8000/metrics | jq\n"
        + json.dumps(json.loads(metrics_out), indent=2)
    )
    render_terminal_png(
        "Monitoring: /ready & /metrics (PostgreSQL + Redis + LLM Circuit Breaker)",
        "Live HTTP Probes",
        combined_obs,
        MEDIA_DIR / "08-monitoring-metrics-health.png",
    )

    # 3. PostgreSQL Agent & LLM Observability Trace
    sql = """
SELECT left(id::text, 8) AS run_id, status, execution_mode, iteration_count AS iters,
       tool_call_count AS tools, model_provider, model_name, created_at::timestamp(0)
FROM agent_runs ORDER BY created_at DESC LIMIT 5;

SELECT step_number AS step, decision_category, tool_name, outcome, duration_ms
FROM agent_steps ORDER BY created_at DESC LIMIT 10;

SELECT operation, provider, model, outcome, latency_ms, prompt_tokens, completion_tokens,
       estimated_cost_usd, failure_category
FROM llm_telemetry ORDER BY created_at DESC LIMIT 8;
"""
    db_out = subprocess.check_output(
        [
            "docker",
            "exec",
            "fed-postgres",
            "psql",
            "-U",
            "fed_user",
            "-d",
            "fulfillment_exception_desk",
            "-c",
            sql,
        ],
        text=True,
    )
    render_terminal_png(
        "LLM Observability & LangGraph Agent Execution Trace (PostgreSQL)",
        "agent_runs · agent_steps · llm_telemetry",
        db_out,
        MEDIA_DIR / "09-llm-agent-tracing.png",
    )
    print("Captured backend logs, monitoring, and LLM/agent tracing screenshots.")


if __name__ == "__main__":
    main()
