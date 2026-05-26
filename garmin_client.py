import os
import queue
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Optional
from garminconnect import Garmin

TOKEN_STORE = str(Path.home() / ".garth")

ACTIVITY_TYPE_MAP = {
    "running": "Run",
    "cycling": "Ride",
    "swimming": "Swim",
    "walking": "Walk",
    "hiking": "Hike",
    "strength_training": "Strength",
    "yoga": "Yoga",
    "other": "Other",
}

# --- Thread-safe MFA flow ---
_mfa_queue: queue.Queue = queue.Queue()
_mfa_needed = threading.Event()
_login_done = threading.Event()
_login_state: dict = {}


def _mfa_prompt() -> str:
    _mfa_needed.set()
    return _mfa_queue.get(timeout=300)


def _login_thread(email: str, password: str):
    try:
        client = Garmin(email, password)
        # Patch garth to use our MFA callback
        _orig = client.garth.login
        client.garth.login = lambda *a, **kw: _orig(*a, prompt_mfa=_mfa_prompt, **kw)
        client.login()
        try:
            client.garth.dump(TOKEN_STORE)
        except Exception:
            pass
        _login_state["client"] = client
        _login_state["error"] = None
    except Exception as e:
        _login_state["client"] = None
        _login_state["error"] = str(e)
    finally:
        _login_done.set()


def start_login(email: str, password: str):
    _mfa_needed.clear()
    _login_done.clear()
    _login_state.clear()
    t = threading.Thread(target=_login_thread, args=(email, password), daemon=True)
    t.start()


def provide_mfa(code: str):
    _mfa_queue.put(code.strip())


def try_saved_session() -> Optional[Garmin]:
    if not Path(TOKEN_STORE).exists():
        return None
    try:
        client = Garmin("", "")
        client.login(tokenstore=TOKEN_STORE)
        return client
    except Exception:
        return None


# --- Activity formatting ---

def meters_to_km(meters: float) -> float:
    return round(meters / 1000, 2)


def seconds_to_hms(seconds: int) -> str:
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s"


def pace_to_str(seconds_per_meter: float, activity_type: str) -> str:
    if not seconds_per_meter or seconds_per_meter <= 0:
        return "N/A"
    if "swim" in activity_type.lower():
        spm100 = seconds_per_meter * 100
        return f"{int(spm100 // 60)}:{int(spm100 % 60):02d} /100m"
    spkm = seconds_per_meter * 1000
    return f"{int(spkm // 60)}:{int(spkm % 60):02d} /km"


def format_activity(raw: dict) -> dict:
    activity_type = raw.get("activityType", {}).get("typeKey", "other")
    label = ACTIVITY_TYPE_MAP.get(activity_type, activity_type.replace("_", " ").title())
    distance_m = raw.get("distance") or 0
    duration_s = int(raw.get("duration") or 0)
    avg_hr = raw.get("averageHR")
    max_hr = raw.get("maxHR")
    avg_speed = raw.get("averageSpeed")
    calories = raw.get("calories")
    elevation = raw.get("elevationGain")
    date_str = raw.get("startTimeLocal", "")[:10]
    return {
        "date": date_str,
        "type": label,
        "distance_km": meters_to_km(distance_m) if distance_m else None,
        "duration": seconds_to_hms(duration_s),
        "pace": pace_to_str(1 / avg_speed, activity_type) if avg_speed else "N/A",
        "avg_hr": int(avg_hr) if avg_hr else None,
        "max_hr": int(max_hr) if max_hr else None,
        "calories": int(calories) if calories else None,
        "elevation_m": int(elevation) if elevation else None,
        "name": raw.get("activityName", "Untitled"),
    }


def fetch_activities(client: Garmin, years: int = 2) -> list:
    end = date.today().strftime("%Y-%m-%d")
    start = (date.today() - timedelta(days=365 * years)).strftime("%Y-%m-%d")
    raw_activities = client.get_activities_by_date(start, end)
    return [format_activity(a) for a in raw_activities]


def activities_to_context(activities: list) -> str:
    if not activities:
        return "No recent activities found."
    lines = ["Here are the athlete's recent training activities:\n"]
    for i, a in enumerate(activities, 1):
        parts = [f"{i}. [{a['date']}] {a['type']} — {a['name']}"]
        if a["distance_km"]:
            parts.append(f"   Distance: {a['distance_km']} km")
        parts.append(f"   Duration: {a['duration']}")
        if a["pace"] != "N/A":
            parts.append(f"   Pace: {a['pace']}")
        if a["avg_hr"]:
            parts.append(f"   Avg HR: {a['avg_hr']} bpm | Max HR: {a['max_hr']} bpm")
        if a["calories"]:
            parts.append(f"   Calories: {a['calories']} kcal")
        if a["elevation_m"]:
            parts.append(f"   Elevation gain: {a['elevation_m']} m")
        lines.append("\n".join(parts))
    return "\n\n".join(lines)
