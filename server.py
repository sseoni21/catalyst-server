#!/usr/bin/env python3
"""
Catalyst Calendar Data Server — Railway deployment.

Endpoints:
  GET  /catalyst-calendar.json  — serve latest calendar data
  PUT  /update                  — receive new calendar data (API key required)
  GET  /health                  — liveness check
"""

import os
import json
import time
from pathlib import Path
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Catalyst Calendar Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "PUT"],
    allow_headers=["*"],
)

DATA_DIR = Path(os.environ.get("DATA_DIR", "/tmp/catalyst_data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
CALENDAR_FILE = DATA_DIR / "catalyst-calendar.json"

API_KEY = os.environ.get("CATALYST_API_KEY", "")

_cached: dict | None = None
_cached_at: float = 0


def _load() -> dict | None:
    global _cached, _cached_at
    if CALENDAR_FILE.exists():
        mtime = CALENDAR_FILE.stat().st_mtime
        if _cached is None or mtime > _cached_at:
            _cached = json.loads(CALENDAR_FILE.read_text(encoding="utf-8"))
            _cached_at = mtime
    return _cached


def _require_api_key(request: Request):
    if not API_KEY:
        raise HTTPException(503, "Server not configured: CATALYST_API_KEY not set")
    key = request.headers.get("X-API-Key", "")
    if key != API_KEY:
        raise HTTPException(401, "Invalid API key")


@app.get("/health")
def health():
    data = _load()
    return {
        "status": "ok",
        "has_data": data is not None,
        "last_updated": data.get("last_updated") if data else None,
    }


@app.get("/catalyst-calendar.json")
def get_calendar():
    data = _load()
    if data is None:
        raise HTTPException(404, "No calendar data available yet. Push data first.")
    return Response(
        content=json.dumps(data, ensure_ascii=False),
        media_type="application/json",
    )


@app.put("/update")
async def update_calendar(request: Request, _=Depends(_require_api_key)):
    body = await request.body()
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"Invalid JSON: {e}")

    tmp = CALENDAR_FILE.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(CALENDAR_FILE)

    global _cached, _cached_at
    _cached = data
    _cached_at = time.time()

    total = data.get("total_events", "?")
    updated = data.get("last_updated", "?")
    return {"status": "ok", "total_events": total, "last_updated": updated}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port)
