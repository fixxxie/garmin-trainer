# Garmin Trainer — AI Endurance Coach

A local AI coaching chat app that pulls your Garmin Connect training history and lets you have a conversation with a personal coach powered by a local LLM (no cloud costs).

## Features

- Connects to Garmin Connect and loads up to 2 years of activities (runs, rides, swims, etc.)
- Chat interface with streaming responses
- Fully local AI via [Ollama](https://ollama.com) — no API keys, no cost
- Handles Garmin 2FA in the browser UI
- Saves Garmin session tokens so you only log in once
- Stats bar showing activity summary

## Stack

- **Backend**: Python + FastAPI
- **AI**: Ollama (`llama3.2` by default)
- **Garmin**: `garminconnect` + `garth`
- **Frontend**: Single-page chat UI (vanilla JS + SSE streaming)

## Setup

### Prerequisites

- Python 3.9+
- [Ollama](https://ollama.com/download) installed and running

### Install

```bash
git clone https://github.com/fixxxie/garmin-trainer
cd garmin-trainer
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
# Edit .env and fill in your Garmin email and password
```

### Pull the AI model (one-time, ~2 GB)

```bash
ollama pull llama3.2
```

### Run

```bash
uvicorn main:app --reload
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

## First login

If your Garmin account has 2FA enabled, the app will show a code entry form in the browser after you submit your credentials. Enter the code from your email or authenticator app. The session is cached after the first login.

## Environment variables

| Variable | Description |
|---|---|
| `GARMIN_EMAIL` | Your Garmin Connect email |
| `GARMIN_PASSWORD` | Your Garmin Connect password |
| `OLLAMA_MODEL` | Ollama model to use (default: `llama3.2`) |

## API endpoints

| Endpoint | Description |
|---|---|
| `GET /` | Chat UI |
| `GET /api/status` | Connection + activity count |
| `GET /api/activities` | Raw activity list |
| `POST /api/garmin/connect` | Log in to Garmin |
| `POST /api/garmin/mfa` | Submit 2FA code |
| `POST /api/refresh` | Re-fetch activities |
| `POST /api/chat` | Streaming chat (SSE) |
