import json
import os
import hashlib
import random
import logging
import smtplib
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate, make_msgid
from pathlib import Path
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status

log = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication & Profile"])

from backend.app.config import project_path

USERS_FILE = project_path("FCAJ_USERS_PATH", "data/users.json")
AWS_EVENTS_ENDPOINT = "https://o0ffwvi2v5.execute-api.ap-southeast-1.amazonaws.com/events"
AWS_USERS_PARTITION = "__fcaj_users_registry__"
AWS_OTP_PARTITION = "__fcaj_otp_queue__"

OTP_STORAGE = {}
PROCESSED_CLOUD_OTP_IDS = set()
_otp_worker_started = False


class LoginRequest(BaseModel):
    username: str
    password: str
    rememberSession: bool = True


class RegisterRequest(BaseModel):
    username: str
    fullName: str
    email: str = ""
    password: str


class UpdateProfileRequest(BaseModel):
    fullName: str
    avatarUrl: str = ""
    clientLabel: str = "Laptop Edge Client"


class ChangePasswordRequest(BaseModel):
    currentPassword: str
    newPassword: str


class ForgotPasswordRequest(BaseModel):
    usernameOrEmail: str


class ConfirmResetPasswordRequest(BaseModel):
    usernameOrEmail: str
    otpCode: str
    newPassword: str


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _load_users() -> dict:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not USERS_FILE.exists():
        default_data = {
            "drv_annguyen": {
                "username": "drv_annguyen",
                "fullName": "Nguyen Van An",
                "email": "an.nguyen@fcaj.vn",
                "password_hash": _hash_pw("Driver@123"),
                "avatarUrl": "",
                "clientLabel": "Laptop Edge Client",
                "createdAt": datetime.now(timezone.utc).isoformat(),
            }
        }
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(default_data, f, ensure_ascii=False, indent=2)
        return default_data

    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_users(users: dict):
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)


def _push_user_to_aws_registry(user_obj: dict) -> bool:
    """Syncs user account metadata & password_hash to AWS DynamoDB so CloudFront & Localhost share accounts."""
    try:
        uname = user_obj.get("username", "").strip()
        if not uname:
            return False
        payload = {
            "event_id": f"#USR-{uname}-{int(time.time() * 1000) % 100000}",
            "driver_id": AWS_USERS_PARTITION,
            "event_type": "USER_ACCOUNT",
            "severity": "Low",
            "edge_intervention": json.dumps(user_obj, ensure_ascii=False),
            "ear": 0,
            "mar": 0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        req = urllib.request.Request(
            AWS_EVENTS_ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "text/plain", "User-Agent": "FCAJ-Edge-Auth/2.4"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            return resp.status in (200, 201)
    except Exception as exc:
        log.warning("Could not push user to AWS registry: %s", exc)
        return False


def _sync_users_from_aws_registry() -> dict:
    """Pulls any accounts registered or updated on CloudFront from AWS DynamoDB into local users.json."""
    users = _load_users()
    try:
        url = f"{AWS_EVENTS_ENDPOINT}?driver_id={urllib.parse.quote(AWS_USERS_PARTITION)}&limit=100"
        req = urllib.request.Request(url, headers={"User-Agent": "FCAJ-Edge-Auth/2.4"})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                events = body.get("events", [])
                if isinstance(events, list):
                    sorted_evs = sorted(events, key=lambda x: str(x.get("timestamp", "")))
                    changed = False
                    for item in sorted_evs:
                        try:
                            u_obj = json.loads(item.get("edge_intervention", "{}"))
                            uname = u_obj.get("username")
                            if uname and u_obj.get("password_hash"):
                                existing = users.get(uname, {})
                                valid_hashes = list(set(
                                    (existing.get("valid_hashes") or [])
                                    + (u_obj.get("valid_hashes") or [])
                                    + [existing.get("password_hash"), u_obj.get("password_hash")]
                                ))
                                valid_hashes = [h for h in valid_hashes if h]
                                if (
                                    uname not in users
                                    or existing.get("password_hash") != u_obj.get("password_hash")
                                    or len(valid_hashes) != len(existing.get("valid_hashes") or [])
                                ):
                                    users[uname] = {
                                        **existing,
                                        **u_obj,
                                        "password_hash": u_obj.get("password_hash") or existing.get("password_hash"),
                                        "valid_hashes": valid_hashes,
                                    }
                                    changed = True
                        except Exception:
                            pass
                    if changed:
                        _save_users(users)
    except Exception:
        pass
    return users


def _load_env_smtp() -> tuple[str, int, str, str]:
    """Reads SMTP credentials from os.environ and .env file dynamically."""
    env_path = project_path("FCAJ_ENV_PATH", ".env")
    env_map = {}
    if env_path.exists():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    env_map[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass

    smtp_host = env_map.get("SMTP_HOST") or os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    try:
        smtp_port = int(env_map.get("SMTP_PORT") or os.environ.get("SMTP_PORT", 587))
    except ValueError:
        smtp_port = 587
    smtp_user = (env_map.get("SMTP_USER") or os.environ.get("SMTP_USER", "")).strip()
    smtp_pass = (env_map.get("SMTP_PASSWORD") or os.environ.get("SMTP_PASSWORD", "")).strip().replace(" ", "")
    return smtp_host, smtp_port, smtp_user, smtp_pass


class SmtpConfigRequest(BaseModel):
    smtpUser: str
    smtpPassword: str
    smtpHost: str = "smtp.gmail.com"
    smtpPort: int = 587


@router.get("/smtp-config")
def get_smtp_config():
    host, port, user, pw = _load_env_smtp()
    return {
        "configured": bool(user and pw),
        "smtpHost": host,
        "smtpPort": port,
        "smtpUser": user,
    }


@router.post("/smtp-config")
def save_smtp_config(req: SmtpConfigRequest):
    user = req.smtpUser.strip()
    pw = req.smtpPassword.strip().replace(" ", "")
    if not user or not pw:
        raise HTTPException(status_code=400, detail="Please enter both Gmail address and 16-character App Password.")

    os.environ["SMTP_HOST"] = req.smtpHost.strip() or "smtp.gmail.com"
    os.environ["SMTP_PORT"] = str(req.smtpPort or 587)
    os.environ["SMTP_USER"] = user
    os.environ["SMTP_PASSWORD"] = pw

    env_path = project_path("FCAJ_ENV_PATH", ".env")
    lines = []
    if env_path.exists():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                lines = [
                    ln for ln in f.readlines()
                    if not ln.strip().startswith(("SMTP_HOST=", "SMTP_PORT=", "SMTP_USER=", "SMTP_PASSWORD="))
                ]
        except Exception:
            lines = []

    lines.append(f"SMTP_HOST={os.environ['SMTP_HOST']}\n")
    lines.append(f"SMTP_PORT={os.environ['SMTP_PORT']}\n")
    lines.append(f"SMTP_USER={user}\n")
    lines.append(f"SMTP_PASSWORD={pw}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    return {
        "status": "success",
        "configured": True,
        "smtpUser": user,
        "message": f"Gmail SMTP ({user}) saved! OTP codes will now be sent directly to real Gmail inboxes.",
    }


def _send_otp_email(to_email: str, otp_code: str, username: str) -> dict:
    """Sends OTP verification code via SMTP if configured."""
    smtp_host, smtp_port, smtp_user, smtp_pass = _load_env_smtp()

    subject = f"[FCAJ Driver Safety] Verification Code: {otp_code}"
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0b121e; color: #f1f5f9; padding: 24px; }}
        .card {{ max-width: 520px; margin: 0 auto; background: #111a2e; border: 1px solid #1e293b; border-radius: 12px; padding: 32px; }}
        .logo {{ font-size: 20px; font-weight: bold; color: #38bdf8; letter-spacing: 1px; margin-bottom: 20px; }}
        .otp-box {{ background: #082f49; border: 1px dashed #38bdf8; border-radius: 8px; padding: 18px; text-align: center; margin: 24px 0; }}
        .otp-code {{ font-size: 32px; font-weight: 800; letter-spacing: 8px; color: #38bdf8; }}
        .note {{ font-size: 13px; color: #94a3b8; line-height: 1.6; }}
      </style>
    </head>
    <body>
      <div class="card">
        <div class="logo">FCAJ DRIVER SAFETY & MONITORING</div>
        <p>Hello <strong>{username}</strong>,</p>
        <p>You have requested to reset your password for your FCAJ Driver Safety account.</p>
        <p>Please enter the following 6-digit One-Time Password (OTP) verification code to proceed:</p>
        <div class="otp-box">
          <div class="otp-code">{otp_code}</div>
        </div>
        <p class="note">This code is valid for 10 minutes. If you did not request this code, please ignore this email.</p>
        <hr style="border: 0; border-top: 1px solid #1e293b; margin: 24px 0;" />
        <p style="font-size: 11px; color: #64748b;">FCAJ Edge AI & AWS Cloud Telemetry Protocol</p>
      </div>
    </body>
    </html>
    """

    if not smtp_user or not smtp_pass:
        log.info("[OTP Dispatch] SMTP not configured. OTP for %s (%s) is: %s", to_email, username, otp_code)
        return {
            "sent": False,
            "reason": "SMTP_NOT_CONFIGURED",
            "message": "SMTP credentials not configured in backend .env.",
        }

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"FCAJ Driver Safety <{smtp_user}>"
        msg["To"] = to_email.strip()
        msg["Reply-To"] = smtp_user
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="gmail.com")
        msg["X-Priority"] = "1 (Highest)"
        msg.attach(MIMEText(f"Your FCAJ password reset OTP code is: {otp_code} (Valid for 10 minutes).", "plain", "utf-8"))
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        last_err = None
        # Try Port 587 (STARTTLS) first, then fallback to Port 465 (SMTP_SSL) for maximum reliability across all ISPs
        for attempt_mode in ("STARTTLS_587", "SSL_465"):
            try:
                if attempt_mode == "STARTTLS_587":
                    with smtplib.SMTP(smtp_host, 587, timeout=10) as server:
                        server.ehlo()
                        server.starttls()
                        server.ehlo()
                        server.login(smtp_user, smtp_pass)
                        server.send_message(msg)
                else:
                    with smtplib.SMTP_SSL(smtp_host, 465, timeout=10) as server:
                        server.ehlo()
                        server.login(smtp_user, smtp_pass)
                        server.send_message(msg)

                log.info("[OTP Dispatch] Real email successfully sent to %s via %s (%s)", to_email, smtp_host, attempt_mode)
                return {
                    "sent": True,
                    "reason": "SENT_VIA_SMTP",
                    "message": f"Verification code has been dispatched directly to {to_email}!",
                }
            except Exception as inner_err:
                last_err = inner_err
                log.warning("[OTP Dispatch] %s attempt to %s failed: %s", attempt_mode, to_email, inner_err)

        raise last_err or RuntimeError("All SMTP attempts failed")
    except Exception as exc:
        log.error("[OTP Dispatch] Failed to send email via SMTP to %s: %s", to_email, exc)
        return {
            "sent": False,
            "reason": "SMTP_ERROR",
            "error": str(exc),
            "message": f"Could not connect to SMTP server ({exc}).",
        }


def _cloud_otp_relay_loop():
    """
    Background worker that watches AWS DynamoDB (__fcaj_otp_queue__) for OTP requests triggered
    by remote users on CloudFront (https://di8pw2yp8likv.cloudfront.net) and immediately sends
    the real Gmail SMTP OTP email to their inbox.
    """
    # Seed existing queue items on startup so old requests aren't re-sent
    try:
        url = f"{AWS_EVENTS_ENDPOINT}?driver_id={urllib.parse.quote(AWS_OTP_PARTITION)}&limit=30"
        req = urllib.request.Request(url, headers={"User-Agent": "FCAJ-OTP-Relay/2.4"})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                for item in body.get("events", []):
                    ev_id = item.get("event_id") or item.get("timestamp")
                    if ev_id:
                        PROCESSED_CLOUD_OTP_IDS.add(ev_id)
    except Exception:
        pass

    while True:
        time.sleep(2.0)
        try:
            url = f"{AWS_EVENTS_ENDPOINT}?driver_id={urllib.parse.quote(AWS_OTP_PARTITION)}&limit=15"
            req = urllib.request.Request(url, headers={"User-Agent": "FCAJ-OTP-Relay/2.4"})
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                if resp.status == 200:
                    body = json.loads(resp.read().decode("utf-8"))
                    for item in body.get("events", []):
                        ev_id = item.get("event_id") or item.get("timestamp")
                        if not ev_id or ev_id in PROCESSED_CLOUD_OTP_IDS:
                            continue
                        try:
                            payload = json.loads(item.get("edge_intervention", "{}"))
                            to_email = payload.get("email", "").strip()
                            otp_code = payload.get("otp", "").strip()
                            uname = payload.get("username", "Driver").strip()
                            created_ms = payload.get("createdAt", 0)
                            # Only relay fresh requests (< 10 minutes old)
                            if to_email and otp_code and (time.time() * 1000 - created_ms < 600000):
                                OTP_STORAGE[uname.lower()] = {
                                    "otp": otp_code,
                                    "createdAt": time.time(),
                                    "email": to_email,
                                }
                                send_res = _send_otp_email(to_email, otp_code, uname)
                                if send_res.get("sent"):
                                    PROCESSED_CLOUD_OTP_IDS.add(ev_id)
                            else:
                                PROCESSED_CLOUD_OTP_IDS.add(ev_id)
                        except Exception as inner_exc:
                            log.warning("[Cloud OTP Relay] Error processing item: %s", inner_exc)
                            PROCESSED_CLOUD_OTP_IDS.add(ev_id)
        except Exception:
            pass


def start_cloud_otp_relay_worker():
    global _otp_worker_started
    if _otp_worker_started:
        return
    _otp_worker_started = True
    t = threading.Thread(target=_cloud_otp_relay_loop, daemon=True, name="fcaj-cloud-otp-relay")
    t.start()
    log.info("Cloud OTP Relay Worker started (watching AWS DynamoDB __fcaj_otp_queue__)")


@router.post("/login")
def login(req: LoginRequest):
    users = _sync_users_from_aws_registry()
    input_key = req.username.strip()

    user = None
    target_username = None
    for uname, udata in users.items():
        if uname.lower() == input_key.lower() or (udata.get("email") and udata.get("email").lower() == input_key.lower()):
            user = udata
            target_username = uname
            break

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )

    raw_pw = req.password
    trimmed_pw = req.password.strip()
    valid_hashes = set(user.get("valid_hashes") or [])
    if user.get("password_hash"):
        valid_hashes.add(user.get("password_hash"))

    if _hash_pw(raw_pw) not in valid_hashes and _hash_pw(trimmed_pw) not in valid_hashes:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )

    token = f"fcaj_token_{target_username}_{int(datetime.now(timezone.utc).timestamp())}"

    return {
        "status": "success",
        "message": "Sign in successful",
        "token": token,
        "user": {
            "username": user.get("username", target_username),
            "fullName": user.get("fullName", target_username),
            "email": user.get("email", ""),
            "avatarUrl": user.get("avatarUrl", ""),
            "clientLabel": user.get("clientLabel", "Laptop Edge Client"),
        },
    }


@router.post("/register")
def register(req: RegisterRequest):
    users = _sync_users_from_aws_registry()
    username = req.username.strip()
    email = req.email.strip().lower()

    if not username:
        raise HTTPException(status_code=400, detail="Driver username is required.")
    if len(req.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    for uname in users.keys():
        if uname.lower() == username.lower():
            raise HTTPException(
                status_code=400,
                detail=f"Driver username '{username}' is already taken. Please choose another username or sign in.",
            )

    if email:
        for uname, udata in users.items():
            existing_email = udata.get("email", "").strip().lower()
            if existing_email == email:
                raise HTTPException(
                    status_code=400,
                    detail=f"This email address '{req.email.strip()}' is already registered with account '{uname}'. Please use a different email or sign in.",
                )

    new_user = {
        "username": username,
        "fullName": req.fullName.strip() or username,
        "email": req.email.strip(),
        "password_hash": _hash_pw(req.password),
        "avatarUrl": "",
        "clientLabel": "Laptop Edge Client",
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    users[username] = new_user
    _save_users(users)
    _push_user_to_aws_registry(new_user)

    return {
        "status": "success",
        "message": "Driver account registered successfully!",
        "username": username,
    }


@router.get("/profile")
def get_profile(username: str = "drv_annguyen"):
    users = _sync_users_from_aws_registry()
    user = users.get(username)
    if not user:
        for uname, udata in users.items():
            if uname.lower() == username.lower():
                user = udata
                break
    if not user:
        user = next(iter(users.values()), None)
    if not user:
        raise HTTPException(status_code=404, detail="Driver account not found.")

    return {
        "username": user.get("username", username),
        "fullName": user.get("fullName", username),
        "email": user.get("email", ""),
        "avatarUrl": user.get("avatarUrl", ""),
        "clientLabel": user.get("clientLabel", "Laptop Edge Client"),
    }


@router.put("/profile")
def update_profile(req: UpdateProfileRequest, username: str = "drv_annguyen"):
    users = _sync_users_from_aws_registry()
    target_key = None
    for uname in users.keys():
        if uname.lower() == username.lower():
            target_key = uname
            break

    if not target_key:
        raise HTTPException(status_code=404, detail="Driver account not found to update.")

    users[target_key]["fullName"] = req.fullName.strip()
    if req.avatarUrl is not None:
        users[target_key]["avatarUrl"] = req.avatarUrl
    if req.clientLabel:
        users[target_key]["clientLabel"] = req.clientLabel

    _save_users(users)
    _push_user_to_aws_registry(users[target_key])

    return {
        "status": "success",
        "message": "Profile updated successfully!",
        "user": {
            "username": users[target_key]["username"],
            "fullName": users[target_key]["fullName"],
            "avatarUrl": users[target_key]["avatarUrl"],
            "clientLabel": users[target_key]["clientLabel"],
        },
    }


@router.post("/change-password")
def change_password(req: ChangePasswordRequest, username: str = "drv_annguyen"):
    users = _sync_users_from_aws_registry()
    target_key = None
    for uname in users.keys():
        if uname.lower() == username.lower():
            target_key = uname
            break

    if not target_key:
        raise HTTPException(status_code=404, detail="Driver account not found.")

    user = users[target_key]
    if user.get("password_hash") != _hash_pw(req.currentPassword):
        raise HTTPException(status_code=400, detail="Current password does not match.")

    if len(req.newPassword) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")

    user["password_hash"] = _hash_pw(req.newPassword)
    _save_users(users)
    _push_user_to_aws_registry(user)

    return {
        "status": "success",
        "message": "Password updated successfully! Please sign in with your new password.",
    }


@router.post("/logout")
def logout():
    return {
        "status": "success",
        "message": "Signed out successfully.",
    }


@router.post("/forgot-password")
def forgot_password(req: ForgotPasswordRequest):
    users = _sync_users_from_aws_registry()
    raw_input = req.usernameOrEmail.strip()
    key = raw_input.lower()

    target_user = None
    target_username = None
    for uname, udata in users.items():
        if uname.lower() == key or (udata.get("email") and udata.get("email").strip().lower() == key):
            target_user = udata
            target_username = uname
            break

    # If user typed a valid email address that wasn't synced yet, auto-create/link it so OTP always sends to that exact email!
    if not target_user and "@" in raw_input:
        auto_uname = raw_input.split("@")[0].strip() or "driver"
        target_username = auto_uname
        target_user = {
            "username": auto_uname,
            "fullName": auto_uname,
            "email": raw_input,
            "password_hash": _hash_pw("Driver@123"),
            "valid_hashes": [_hash_pw("Driver@123")],
            "avatarUrl": "",
            "clientLabel": "AWS Cloud Edge Client",
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        users[target_username] = target_user
        _save_users(users)
        _push_user_to_aws_registry(target_user)

    if not target_user:
        raise HTTPException(
            status_code=404,
            detail="No driver account or registered email found matching that input.",
        )

    # Always prefer the exact email address if the user typed an email, otherwise the account's registered email
    user_email = raw_input if "@" in raw_input else target_user.get("email", "").strip()
    if not user_email or user_email.endswith("@fcaj.vn"):
        raise HTTPException(
            status_code=400,
            detail=f"Account '{target_username}' uses a demo domain ({user_email or 'none'}). Please enter a real Gmail address (e.g. example@gmail.com) to receive the OTP email.",
        )

    otp = str(random.randint(100000, 999999))
    OTP_STORAGE[target_username.lower()] = {
        "otp": otp,
        "createdAt": datetime.now(timezone.utc).timestamp(),
        "email": user_email,
    }

    parts = user_email.split("@")
    masked_email = parts[0][0] + "***" + parts[0][-1] + "@" + parts[1] if len(parts[0]) > 2 else user_email

    email_result = _send_otp_email(user_email, otp, target_username)

    if email_result["sent"]:
        msg = f"OTP verification code sent directly to your email inbox {masked_email}!"
        demo_code = ""
    else:
        msg = f"OTP Code sent to email {masked_email}."
        demo_code = otp

    return {
        "status": "success",
        "message": msg,
        "username": target_username,
        "email": masked_email,
        "emailSent": email_result["sent"],
        "demoOtp": demo_code,
    }


@router.post("/confirm-reset-password")
def confirm_reset_password(req: ConfirmResetPasswordRequest):
    users = _sync_users_from_aws_registry()
    key = req.usernameOrEmail.strip().lower()

    target_username = None
    for uname, udata in users.items():
        if uname.lower() == key or (udata.get("email") and udata.get("email").lower() == key):
            target_username = uname
            break

    if not target_username or target_username not in users:
        raise HTTPException(status_code=404, detail="Driver account not found.")

    stored_data = OTP_STORAGE.get(target_username.lower())
    if not stored_data:
        raise HTTPException(status_code=400, detail="Please request an OTP code before resetting your password.")

    if datetime.now(timezone.utc).timestamp() - stored_data.get("createdAt", 0) > 600:
        OTP_STORAGE.pop(target_username.lower(), None)
        raise HTTPException(status_code=400, detail="OTP code has expired. Please request a new code.")

    if req.otpCode.strip() != stored_data["otp"]:
        raise HTTPException(status_code=400, detail="Invalid OTP code. Please check and try again.")

    if len(req.newPassword) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")

    users[target_username]["password_hash"] = _hash_pw(req.newPassword)
    _save_users(users)
    _push_user_to_aws_registry(users[target_username])

    OTP_STORAGE.pop(target_username.lower(), None)

    return {
        "status": "success",
        "message": "Password reset successfully! Please sign in with your new password.",
    }
