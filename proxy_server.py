"""FastAPI proxy server — intercepts /v1/chat/completions, records token usage."""
import json
import time
import asyncio
import threading
from contextlib import asynccontextmanager

from pathlib import Path
import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from config import load_config, V4_PRICING
from api_client import calculate_cost, extract_usage
import usage_tracker

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8000
CHAT_URL = "https://api.deepseek.com/v1/chat/completions"


def _make_app(api_key_holder: dict) -> FastAPI:
    """api_key_holder is a mutable dict so the key can be updated at runtime."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        usage_tracker.init_db()
        yield

    app = FastAPI(title="DeepSeek V4 Monitor Proxy", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    def _get_key() -> str:
        k = api_key_holder.get("key", "")
        if not k:
            cfg = load_config()
            k = cfg.api_key
        return k

    # ── Non-streaming ──────────────────────────────────────────
    async def _forward(body: dict, key: str, db) -> dict:
        model = body.get("model", "unknown")
        start = time.monotonic()

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                CHAT_URL, json=body,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )

        duration_ms = round((time.monotonic() - start) * 1000)

        try:
            resp_data = resp.json()
        except Exception:
            resp_data = {"error": {"message": resp.text[:500]}}

        if resp.status_code == 200:
            u = extract_usage(resp_data)
            costs = calculate_cost(model, u["prompt_tokens"], u["completion_tokens"], u["cached_tokens"])
            choice = (resp_data.get("choices") or [{}])[0]
            resp_text = choice.get("message", {}).get("content", "") or ""
            asyncio.create_task(_save({
                "model": model, "prompt_tokens": u["prompt_tokens"],
                "completion_tokens": u["completion_tokens"], "total_tokens": u["total_tokens"],
                "cached_tokens": u["cached_tokens"], "reasoning_tokens": u["reasoning_tokens"],
                "prompt_cost": costs["prompt_cost"], "completion_cost": costs["completion_cost"],
                "total_cost": costs["total_cost"], "duration_ms": duration_ms,
                "streamed": 0, "status_code": 200,
                "request_preview": json.dumps(body, ensure_ascii=False)[:500],
            }))
        else:
            err = resp_data.get("error", {}).get("message", str(resp_data))[:500]
            asyncio.create_task(_save({
                "model": model, "status_code": resp.status_code,
                "error_message": err, "duration_ms": duration_ms, "streamed": 0,
            }))

        return resp_data, resp.status_code

    # ── Streaming ──────────────────────────────────────────────

    async def _forward_stream(body: dict, key: str) -> StreamingResponse:
        model = body.get("model", "unknown")
        start = time.monotonic()

        async def gen():
            last_chunk = b""
            status = 200
            try:
                async with httpx.AsyncClient(timeout=300.0) as client:
                    async with client.stream(
                        "POST", CHAT_URL, json=body,
                        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    ) as resp:
                        status = resp.status_code
                        buf = b""
                        async for chunk in resp.aiter_bytes():
                            yield chunk
                            buf += chunk
                            while b"\n" in buf:
                                line, buf = buf.split(b"\n", 1)
                                stripped = line.strip()
                                if stripped.startswith(b"data: ") and not stripped.endswith(b"[DONE]"):
                                    last_chunk = stripped
            except Exception as e:
                asyncio.create_task(_save({
                    "model": model, "status_code": 502,
                    "error_message": str(e)[:500], "streamed": 1,
                }))
                return

            dur = round((time.monotonic() - start) * 1000)
            if last_chunk and status == 200:
                try:
                    data = json.loads(last_chunk[len(b"data: "):].decode())
                    u = extract_usage(data)
                    costs = calculate_cost(model, u["prompt_tokens"], u["completion_tokens"], u["cached_tokens"])
                    asyncio.create_task(_save({
                        "model": model, "prompt_tokens": u["prompt_tokens"],
                        "completion_tokens": u["completion_tokens"], "total_tokens": u["total_tokens"],
                        "cached_tokens": u["cached_tokens"], "reasoning_tokens": u["reasoning_tokens"],
                        "prompt_cost": costs["prompt_cost"], "completion_cost": costs["completion_cost"],
                        "total_cost": costs["total_cost"], "duration_ms": dur,
                        "streamed": 1, "status_code": 200,
                        "request_preview": json.dumps(body, ensure_ascii=False)[:500],
                    }))
                except Exception:
                    pass

        return StreamingResponse(gen(), media_type="text/event-stream")

    # ── Route ──────────────────────────────────────────────────

    @app.post("/v1/chat/completions")
    async def proxy(request: Request):
        key = _get_key()
        if not key:
            return JSONResponse(
                {"error": "No API key configured. Set your DeepSeek API key in Settings."}, 401)

        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "Invalid JSON body"}, 400)

        if body.get("stream") is True:
            return await _forward_stream(body, key)
        else:
            resp_data, status_code = await _forward(body, key, None)
            return JSONResponse(resp_data, status_code)

    # ── Stats API ───────────────────────────────────────────────

    @app.get("/api/stats/summary")
    async def stats_summary():
        return usage_tracker.get_summary()

    @app.get("/api/stats/daily")
    async def stats_daily(days: int = 30):
        return usage_tracker.get_daily_usage_from_records(days)

    @app.get("/api/stats/by-model")
    async def stats_by_model(days: int = 30):
        return usage_tracker.get_per_model_stats(days)

    @app.get("/api/stats/history")
    async def stats_history(page: int = 1, limit: int = 50):
        return usage_tracker.get_history(page, limit)

    @app.get("/api/config/pricing")
    async def config_pricing():
        return V4_PRICING

    # ── Static files for web dashboard ──
    static_dir = Path(__file__).parent / "static"
    static_dir.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(static_dir / "index.html")

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


async def _save(record: dict):
    try:
        usage_tracker.save_usage_record(record)
    except Exception:
        pass


def start_proxy(api_key_holder: dict):
    """Run the proxy server in a background daemon thread."""
    app = _make_app(api_key_holder)

    def _run():
        uvicorn.run(app, host=PROXY_HOST, port=PROXY_PORT, log_level="warning")

    t = threading.Thread(target=_run, daemon=True)
    t.start()
