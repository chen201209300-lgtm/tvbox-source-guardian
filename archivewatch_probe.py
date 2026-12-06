#!/usr/bin/env python3
"""Read-only health check for Archive Watch's publicly published Xtream Movies API."""
import json, socket, ipaddress, urllib.parse, urllib.request, subprocess, shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER = "https://archivewatch-pulse.benwilkoff.workers.dev"
USERNAME = "archivewatch"
PASSWORD = "archivewatch"
UA = "TVBox-Source-Guardian/5.0 (public Movies API health check)"
TIMEOUT = 45

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def safe_public(url):
    p = urllib.parse.urlparse(str(url or ""))
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        return False
    if not (p.hostname == "archivewatch-pulse.benwilkoff.workers.dev" or p.hostname == "archive.org" or p.hostname.endswith(".archive.org")):
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)
        return bool(infos) and all(ipaddress.ip_address(x[4][0]).is_global for x in infos)
    except Exception:
        return False

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_public(newurl):
            raise ValueError("重定向到非允许公网域名，已阻止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def request_json(url):
    if not safe_public(url):
        raise ValueError("目标地址不在允许的公开服务域名")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Cache-Control": "no-cache"})
    with urllib.request.build_opener(SafeRedirect()).open(req, timeout=TIMEOUT) as r:
        raw = r.read(50_000_000)
        return r.status, json.loads(raw.decode("utf-8-sig"))

def api_url(action=None, extra=None):
    q = {"username": USERNAME, "password": PASSWORD}
    if action:
        q["action"] = action
    if extra:
        q.update(extra)
    return SERVER + "/player_api.php?" + urllib.parse.urlencode(q)

def login_ok(data):
    info = data.get("user_info") if isinstance(data, dict) else None
    return isinstance(info, dict) and str(info.get("auth")) == "1" and str(info.get("status", "Active")).lower() == "active"

def movie_url(stream):
    sid = stream.get("stream_id") or stream.get("vod_id")
    ext = str(stream.get("container_extension") or "mp4").lstrip(".")
    if sid is None or not ext.replace("_", "").isalnum():
        return ""
    return f"{SERVER}/movie/{urllib.parse.quote(USERNAME)}/{urllib.parse.quote(PASSWORD)}/{urllib.parse.quote(str(sid))}.{ext}"

def probe_stream(url):
    if not safe_public(url) or not shutil.which("ffprobe"):
        return {"ok": False, "reason": "URL 不安全或 ffprobe 不可用"}
    try:
        p = subprocess.run(
            ["ffprobe", "-v", "error", "-rw_timeout", "10000000",
             "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", url],
            capture_output=True, text=True, timeout=18
        )
        return {"ok": p.returncode == 0 and bool(p.stdout.strip()),
                "duration": p.stdout.strip()[:30],
                "reason": "" if p.returncode == 0 else p.stderr[-180:]}
    except Exception as exc:
        return {"ok": False, "reason": type(exc).__name__ + ": " + str(exc)[:140]}

def run_check(get_json=request_json, stream_probe=probe_stream):
    out = {
        "provider": "Archive Watch", "server": SERVER, "username": USERNAME,
        "checked_at": now(), "login_ok": False, "vod_categories_ok": False,
        "vod_streams_ok": False, "vod_details_ok": False, "media_probe_ok": False,
        "device_playback": "not_verified", "series_rights_audit": "not_verified",
        "movie_count": 0, "category_count": 0, "samples": [], "error": ""
    }
    try:
        status, auth = get_json(api_url())
        out["login_ok"] = status == 200 and login_ok(auth)
        if not out["login_ok"]:
            raise ValueError("Xtream 登录认证未通过")
        status, cats = get_json(api_url("get_vod_categories"))
        out["vod_categories_ok"] = status == 200 and isinstance(cats, list)
        out["category_count"] = len(cats) if isinstance(cats, list) else 0
        status, streams = get_json(api_url("get_vod_streams"))
        out["vod_streams_ok"] = status == 200 and isinstance(streams, list)
        out["movie_count"] = len(streams) if isinstance(streams, list) else 0
        if not out["vod_streams_ok"] or not streams:
            raise ValueError("Movies/VOD 列表为空或格式不正确")
        for item in streams[:3]:
            if not isinstance(item, dict):
                continue
            sid = item.get("stream_id") or item.get("vod_id")
            if sid is None:
                continue
            _, detail = get_json(api_url("get_vod_info", {"vod_id": str(sid)}))
            info = detail.get("info") if isinstance(detail, dict) else None
            movie_data = detail.get("movie_data") if isinstance(detail, dict) else None
            detail_ok = isinstance(info, dict) or isinstance(movie_data, dict)
            media = movie_url(item)
            probe = stream_probe(media) if media else {"ok": False, "reason": "没有 stream_id"}
            out["samples"].append({
                "title": str(item.get("name") or item.get("title") or "未命名影片")[:180],
                "stream_id": str(sid), "detail_ok": detail_ok,
                "media_probe_ok": bool(probe.get("ok")), "duration": probe.get("duration", ""),
                "media_url": media, "note": probe.get("reason", "")[:160]
            })
        out["vod_details_ok"] = bool(out["samples"]) and any(x["detail_ok"] for x in out["samples"])
        out["media_probe_ok"] = any(x["media_probe_ok"] for x in out["samples"])
    except Exception as exc:
        out["error"] = type(exc).__name__ + ": " + str(exc)[:220]
    out["summary"] = (
        "仅检查公开发布的 Movies/VOD API；Series 未纳入版权通过结论。"
        "云端 ffprobe 通过不代表电视端影视仓播放成功。"
    )
    return out

def main():
    result = run_check()
    (ROOT / "archivewatch-status.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: result[k] for k in ("login_ok", "vod_categories_ok", "vod_streams_ok", "vod_details_ok", "media_probe_ok", "movie_count", "category_count", "error")}, ensure_ascii=False))

if __name__ == "__main__":
    main()
