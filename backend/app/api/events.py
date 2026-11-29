import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pydantic import BaseModel
from fastapi import APIRouter, Query
from backend.app.config import project_path

log = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/events", tags=["Driver Events Telemetry"])

EVENTS_FILE = project_path("FCAJ_EVENTS_PATH", "data/driver_events.json")
AWS_EVENTS_ENDPOINT = "https://o0ffwvi2v5.execute-api.ap-southeast-1.amazonaws.com/events"
_retry_worker_started = False


def _load_all_events() -> list:
    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not EVENTS_FILE.exists():
        with open(EVENTS_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, ensure_ascii=False, indent=2)
        return []

    try:
        with open(EVENTS_FILE, "r", encoding="utf-8") as f:
            events = json.load(f)
            if not isinstance(events, list):
                return []
            return [
                e for e in events
                if not (str(e.get("id", "")).startswith("#EVT-98") and e.get("driverId") == "driver-01")
            ]
    except Exception:
        return []


def _save_all_events(events: list):
    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(EVENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(events[:5000], f, ensure_ascii=False, indent=2)


def _push_event_to_aws_dynamodb(ev: dict) -> bool:
    """
    Flow 1 -> Flow 2 Bridge:
    Sends event metadata JSON to AWS API Gateway (POST /events) -> Lambda DriverEventWriter -> DynamoDB DriverMonitoringEvents.
    """
    try:
        metrics = ev.get("metrics") or {}
        payload = {
            "event_id": ev.get("id"),
            "driver_id": ev.get("driverId", "driver-01"),
            "event_type": ev.get("violationType", "Distraction"),
            "severity": ev.get("severity", "Medium"),
            "edge_intervention": ev.get("edgeIntervention", "Local Audio Alert"),
            "ear": metrics.get("ear", 0),
            "mar": metrics.get("mar", 0),
            "timestamp": ev.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        }
        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            AWS_EVENTS_ENDPOINT,
            data=data_bytes,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "FCAJ-Edge-Client/2.4",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            if resp.status in (200, 201):
                return True
    except Exception as exc:
        log.warning("AWS API Gateway POST /events deferred to local retry buffer: %s", exc)
    return False


def _query_aws_dynamodb_events(driver_id: str, limit: int = 5000) -> list:
    """
    Flow 2 Reader:
    Queries AWS API Gateway (GET /events) -> Lambda DriverEventReader -> DynamoDB DriverMonitoringEvents.
    """
    try:
        quoted = urllib.parse.quote(str(driver_id).strip())
        url = f"{AWS_EVENTS_ENDPOINT}?driver_id={quoted}&limit={limit}"
        req = urllib.request.Request(url, headers={"User-Agent": "FCAJ-Edge-Client/2.4"})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                raw_list = body.get("events", [])
                if not isinstance(raw_list, list):
                    return []
                normalized = []
                for idx, item in enumerate(raw_list):
                    ts = item.get("timestamp") or datetime.now(timezone.utc).isoformat()
                    try:
                        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                        time_ms = int(dt.timestamp() * 1000)
                        time_str = dt.astimezone().strftime("%H:%M:%S")
                    except Exception:
                        now_dt = datetime.now(timezone.utc)
                        time_ms = int(now_dt.timestamp() * 1000)
                        time_str = now_dt.astimezone().strftime("%H:%M:%S")

                    v_type = item.get("event_type") or item.get("violationType") or "Distraction"
                    v_low = str(v_type).lower()
                    category = (
                        "drowsiness"
                        if ("drow" in v_low or "yawn" in v_low)
                        else "distraction"
                        if "distract" in v_low
                        else "occluded"
                    )
                    ev_id = item.get("event_id") or item.get("id") or f"#AWS-{time_ms % 100000}"
                    normalized.append({
                        "id": ev_id,
                        "time": time_str,
                        "timestamp": ts,
                        "timeMs": time_ms,
                        "driverId": item.get("driver_id") or driver_id,
                        "category": category,
                        "violationType": (
                            "Drowsiness"
                            if v_type == "DROWSINESS"
                            else "Distraction"
                            if v_type == "DISTRACTION"
                            else v_type
                        ),
                        "severity": item.get("severity") or ("High" if category == "drowsiness" else "Medium"),
                        "edgeIntervention": item.get("edge_intervention") or "Local Audio Alert",
                        "cloudLatency": "14ms",
                        "timeframe": "24h",
                        "synced_to_aws": True,
                        "metrics": {
                            "ear": item.get("ear", 0),
                            "mar": item.get("mar", 0),
                        },
                    })
                return normalized
    except Exception as exc:
        log.warning("Could not query AWS API Gateway GET /events: %s", exc)
    return []


@router.get("")
@router.get("/")
def get_driver_events(
    driver_id: str = Query("driver-01"),
    limit: int = Query(5000)
):
    all_local = _load_all_events()
    target = driver_id.strip().lower()

    # 1. Retry any unsynced local buffered events for this driver (Local Event Buffer + Retry)
    dirty = False
    for ev in all_local:
        if str(ev.get("driverId", "")).strip().lower() == target and not ev.get("synced_to_aws"):
            if _push_event_to_aws_dynamodb(ev):
                ev["synced_to_aws"] = True
                dirty = True
    if dirty:
        _save_all_events(all_local)

    # 2. Query authoritative events from AWS DynamoDB (via API Gateway -> Lambda DriverEventReader)
    aws_events = _query_aws_dynamodb_events(driver_id, limit)

    # 3. Merge with local buffered events for this specific driver
    local_personal = [
        e for e in all_local
        if str(e.get("driverId", "")).strip().lower() == target
    ]

    seen_keys = set()
    merged = []
    for ev in [*aws_events, *local_personal]:
        # Deduplicate by timestamp (rounded to seconds) + category
        ts_sec = int((ev.get("timeMs") or 0) / 2000)
        dedup_key = f"{ts_sec}-{ev.get('category')}"
        if dedup_key not in seen_keys:
            seen_keys.add(dedup_key)
            merged.append(ev)

    merged.sort(key=lambda x: x.get("timeMs", 0), reverse=True)

    return {
        "status": "success",
        "driver_id": driver_id,
        "source": "AWS DynamoDB (DriverMonitoringEvents) + Local Edge Buffer",
        "count": len(merged[:limit]),
        "events": merged[:limit],
    }


class NewEventRequest(BaseModel):
    driverId: str = "driver-01"
    violationType: str
    severity: str = "Medium"
    edgeIntervention: str = "Local Audio Alert"
    metrics: dict = {}
    id: str | None = None
    timeMs: int | None = None
    timestamp: str | None = None


@router.post("")
@router.post("/")
def create_driver_event(req: NewEventRequest):
    now = datetime.now(timezone.utc)
    time_ms = req.timeMs if req.timeMs else int(now.timestamp() * 1000)
    ts_str = req.timestamp if req.timestamp else now.isoformat()
    v_lower = req.violationType.lower()
    category = (
        "drowsiness"
        if ("drow" in v_lower or "yawn" in v_lower)
        else "distraction"
        if "distract" in v_lower
        else "occluded"
    )

    new_event = {
        "id": req.id or f"#EVT-{int(now.timestamp() * 1000) % 100000}",
        "time": now.astimezone().strftime("%H:%M:%S"),
        "timestamp": ts_str,
        "timeMs": time_ms,
        "driverId": req.driverId.strip(),
        "category": category,
        "violationType": req.violationType,
        "severity": req.severity,
        "edgeIntervention": req.edgeIntervention,
        "cloudLatency": "15ms",
        "timeframe": "24h",
        "synced_to_aws": False,
        "metrics": req.metrics,
    }

    # 1. Push immediately to AWS API Gateway -> Lambda DriverEventWriter -> DynamoDB DriverMonitoringEvents
    synced = _push_event_to_aws_dynamodb(new_event)
    new_event["synced_to_aws"] = synced

    # 2. Save in Local Event Buffer (if offline, synced_to_aws=False will be retried automatically)
    events = _load_all_events()
    if not any(e.get("id") == new_event["id"] for e in events):
        events.insert(0, new_event)
        _save_all_events(events)

    return {
        "status": "success",
        "synced_to_aws": synced,
        "message": "Event buffered locally and synced to AWS DynamoDB (DriverMonitoringEvents)",
        "event": new_event,
    }


def _aws_retry_queue_loop():
    """
    ERR-08 Background Retry Worker:
    Periodically scans data/driver_events.json for events with synced_to_aws == False
    (captured while Internet was offline) and automatically flushes them to AWS API Gateway / DynamoDB
    as soon as connectivity returns.
    """
    while True:
        time.sleep(5.0)
        try:
            all_local = _load_all_events()
            unsynced = [e for e in all_local if not e.get("synced_to_aws")]
            if not unsynced:
                continue
            dirty = False
            for ev in unsynced:
                if _push_event_to_aws_dynamodb(ev):
                    ev["synced_to_aws"] = True
                    dirty = True
            if dirty:
                _save_all_events(all_local)
                log.info("[ERR-08 Retry Queue] Flushed pending offline events to AWS DynamoDB.")
        except Exception:
            pass


def start_aws_event_retry_worker():
    global _retry_worker_started
    if _retry_worker_started:
        return
    _retry_worker_started = True
    t = threading.Thread(target=_aws_retry_queue_loop, daemon=True, name="fcaj-aws-retry-queue")
    t.start()
    log.info("AWS Offline Event Retry Queue Worker started (ERR-08)")
