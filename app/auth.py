import hashlib
import os
import time
import urllib.parse

import httpx
from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

_TOKEN_CACHE_TTL_SEC = 300.0
_token_cache: dict[str, tuple[float, dict]] = {}
_auth_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _auth_http_client
    if _auth_http_client is None or _auth_http_client.is_closed:
        _auth_http_client = httpx.AsyncClient(timeout=15.0)
    return _auth_http_client


async def close_auth_client() -> None:
    global _auth_http_client
    if _auth_http_client is not None and not _auth_http_client.is_closed:
        await _auth_http_client.aclose()
    _auth_http_client = None


def _get_supabase_config() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    anon_key = (os.getenv("SUPABASE_ANON_KEY") or "").strip()
    if not url:
        raise HTTPException(status_code=500, detail="Missing SUPABASE_URL environment variable.")
    if not anon_key:
        raise HTTPException(status_code=500, detail="Missing SUPABASE_ANON_KEY environment variable.")
    return url, anon_key


def _base_headers(anon_key: str, access_token: str | None = None) -> dict[str, str]:
    headers = {
        "apikey": anon_key,
        "Content-Type": "application/json",
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def _extract_error(resp: httpx.Response) -> tuple[str, str]:
    try:
        data = resp.json()
    except Exception:
        return "", resp.text or "Authentication request failed."
    code = str(data.get("error_code") or data.get("code") or "")
    msg = (
        data.get("msg")
        or data.get("error_description")
        or data.get("message")
        or data.get("error")
        or "Authentication request failed."
    )
    return code, str(msg)


def _token_cache_key(access_token: str) -> str:
    return hashlib.sha256(access_token.encode("utf-8")).hexdigest()


def _format_user(user_obj: dict) -> dict:
    email = user_obj.get("email") or ""
    meta = user_obj.get("user_metadata") or {}
    fallback_name = email.split("@")[0] if "@" in email else "Learner"
    name = (meta.get("full_name") or meta.get("name") or fallback_name).strip()
    return {
        "id": user_obj["id"],
        "email": email,
        "name": name,
        "email_confirmed": bool(user_obj.get("email_confirmed_at")),
    }


async def supabase_signup(email: str, password: str, name: str, redirect_to: str) -> dict:
    url, anon_key = _get_supabase_config()
    encoded_redirect = urllib.parse.quote(redirect_to, safe="")
    endpoint = f"{url}/auth/v1/signup?redirect_to={encoded_redirect}"
    payload = {
        "email": email.strip(),
        "password": password,
        "data": {"full_name": (name or "").strip()},
    }
    http = _get_http_client()
    resp = await http.post(endpoint, headers=_base_headers(anon_key), json=payload)

    if resp.status_code >= 400:
        _, msg = _extract_error(resp)
        raise HTTPException(status_code=resp.status_code if resp.status_code < 500 else 400, detail=msg)

    data = resp.json()
    session = data.get("session")
    user_obj = data.get("user") or data
    user = _format_user(user_obj) if user_obj.get("id") else {"id": "", "email": email.strip(), "name": name.strip(), "email_confirmed": False}
    return {
        "status": "authenticated" if session else "verification_sent",
        "email": email.strip(),
        "verification_required": session is None,
        "access_token": session.get("access_token") if session else None,
        "refresh_token": session.get("refresh_token") if session else None,
        "user": user,
    }


async def supabase_login(email: str, password: str) -> dict:
    url, anon_key = _get_supabase_config()
    endpoint = f"{url}/auth/v1/token?grant_type=password"
    payload = {"email": email.strip(), "password": password}
    http = _get_http_client()
    resp = await http.post(endpoint, headers=_base_headers(anon_key), json=payload)

    if resp.status_code >= 400:
        code, msg = _extract_error(resp)
        if code == "email_not_confirmed" or "email not confirmed" in msg.lower():
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "email_not_confirmed",
                    "detail": "Please verify your email via the link sent to your inbox before signing in.",
                },
            )
        raise HTTPException(status_code=401, detail=msg)

    data = resp.json()
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "user": _format_user(data["user"]),
    }


async def supabase_resend_verification(email: str, redirect_to: str) -> dict:
    url, anon_key = _get_supabase_config()
    encoded_redirect = urllib.parse.quote(redirect_to, safe="")
    endpoint = f"{url}/auth/v1/resend?redirect_to={encoded_redirect}"
    payload = {"type": "signup", "email": email.strip()}
    http = _get_http_client()
    resp = await http.post(endpoint, headers=_base_headers(anon_key), json=payload)

    if resp.status_code >= 400:
        _, msg = _extract_error(resp)
        raise HTTPException(status_code=resp.status_code if resp.status_code < 500 else 400, detail=msg)

    return {"status": "verification_sent", "email": email.strip()}


async def supabase_refresh_token(refresh_token: str) -> dict:
    url, anon_key = _get_supabase_config()
    endpoint = f"{url}/auth/v1/token?grant_type=refresh_token"
    payload = {"refresh_token": refresh_token}
    http = _get_http_client()
    resp = await http.post(endpoint, headers=_base_headers(anon_key), json=payload)

    if resp.status_code >= 400:
        _, msg = _extract_error(resp)
        raise HTTPException(status_code=401, detail=msg)

    data = resp.json()
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "user": _format_user(data["user"]),
    }


async def verify_access_token(access_token: str) -> dict:
    if not access_token:
        raise HTTPException(status_code=401, detail="Missing access token.")

    cache_key = _token_cache_key(access_token)
    cached = _token_cache.get(cache_key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]

    url, anon_key = _get_supabase_config()
    endpoint = f"{url}/auth/v1/user"
    http = _get_http_client()
    resp = await http.get(endpoint, headers=_base_headers(anon_key, access_token))

    if resp.status_code >= 400:
        _token_cache.pop(cache_key, None)
        _, msg = _extract_error(resp)
        raise HTTPException(status_code=401, detail=msg or "Invalid or expired session.")

    user = _format_user(resp.json())
    _token_cache[cache_key] = (now + _TOKEN_CACHE_TTL_SEC, user)
    return user


async def supabase_logout(access_token: str) -> None:
    if not access_token:
        return
    _token_cache.pop(_token_cache_key(access_token), None)
    try:
        url, anon_key = _get_supabase_config()
        endpoint = f"{url}/auth/v1/logout"
        http = _get_http_client()
        await http.post(endpoint, headers=_base_headers(anon_key, access_token), timeout=10.0)
    except Exception:
        pass
