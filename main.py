import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from ollama import AsyncClient as OllamaClient
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse, HTMLResponse
from pydantic import BaseModel

from garmin_client import (
    _login_done, _login_state, _mfa_needed,
    start_login, provide_mfa, try_saved_session,
    fetch_activities, activities_to_context,
)

load_dotenv()

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

SYSTEM_PROMPT = """You are a world-class endurance sports coach with expertise in running, cycling, and swimming. You have deep knowledge of training periodization, heart rate zones, recovery, nutrition, and race preparation.

You have access to the athlete's recent Garmin training data. Use it to give specific, personalized advice — not generic tips. Reference their actual workouts, paces, heart rates, and trends when answering.

Be encouraging but honest. Point out patterns you notice (e.g. too much intensity, not enough easy miles, inconsistent training). Ask follow-up questions to understand their goals. Help them train smarter, not just harder.

{activities_context}"""

app_state: dict = {}


async def _load_activities(client):
    loop = asyncio.get_event_loop()
    activities = await loop.run_in_executor(None, fetch_activities, client)
    app_state["garmin_client"] = client
    app_state["activities"] = activities
    app_state["activities_context"] = activities_to_context(activities)
    app_state["garmin_connected"] = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = try_saved_session()
    if client:
        print(f"Resumed Garmin session for {client.display_name}")
        await _load_activities(client)
    else:
        print("No saved Garmin session — waiting for login via UI.")
        app_state["garmin_connected"] = False
        app_state["activities"] = []
        app_state["activities_context"] = "No training data available yet."
    yield


app = FastAPI(lifespan=lifespan)


# --- Models ---

class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]

class GarminCreds(BaseModel):
    email: str
    password: str

class MFACode(BaseModel):
    code: str


# --- Routes ---

@app.get("/", response_class=HTMLResponse)
async def index():
    with open("static/index.html") as f:
        return f.read()


@app.get("/api/status")
async def status():
    return {
        "garmin_connected": app_state.get("garmin_connected", False),
        "activity_count": len(app_state.get("activities", [])),
        "display_name": getattr(app_state.get("garmin_client"), "display_name", None),
        "model": OLLAMA_MODEL,
    }


@app.get("/api/activities")
async def get_activities():
    return {"activities": app_state.get("activities", [])}


@app.post("/api/garmin/connect")
async def garmin_connect(creds: GarminCreds):
    start_login(creds.email, creds.password)

    for _ in range(60):
        await asyncio.sleep(0.2)
        if _mfa_needed.is_set():
            return {"status": "mfa_required"}
        if _login_done.is_set():
            if _login_state.get("error"):
                return {"status": "error", "message": _login_state["error"]}
            await _load_activities(_login_state["client"])
            return {"status": "ok", "count": len(app_state["activities"])}

    return {"status": "error", "message": "Login timed out"}


@app.post("/api/garmin/mfa")
async def garmin_mfa(mfa: MFACode):
    provide_mfa(mfa.code)

    for _ in range(60):
        await asyncio.sleep(0.2)
        if _login_done.is_set():
            if _login_state.get("error"):
                return {"status": "error", "message": _login_state["error"]}
            await _load_activities(_login_state["client"])
            return {"status": "ok", "count": len(app_state["activities"])}

    return {"status": "error", "message": "MFA verification timed out"}


@app.post("/api/refresh")
async def refresh_activities():
    client = app_state.get("garmin_client")
    if not client:
        raise HTTPException(status_code=400, detail="Not connected to Garmin")
    try:
        await _load_activities(client)
        return {"status": "ok", "count": len(app_state["activities"])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat")
async def chat(request: ChatRequest):
    system = SYSTEM_PROMPT.format(
        activities_context=app_state.get("activities_context", "No training data available.")
    )

    messages = [{"role": "system", "content": system}] + [
        {"role": m.role, "content": m.content} for m in request.messages
    ]

    async def stream_response() -> AsyncIterator[str]:
        ollama = OllamaClient()
        async for chunk in await ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            stream=True,
        ):
            text = chunk["message"]["content"]
            if text:
                yield f"data: {json.dumps({'text': text})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream_response(), media_type="text/event-stream")
