#!/usr/bin/env python3
"""TVBox Source Guardian v3: authorized-source discovery and layered diagnostics.
Only entries explicitly attested by the repository owner are actively probed.
"""
import json, time, urllib.request, urllib.error, urllib.parse, subprocess, shutil, socket, ipaddress
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "TVBox-Source-Guardian/3.0 (+authorized diagnostics)"
MAX_BODY = 5_000_000
TIMEOUT = 15

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def safe_url(url):
    p = urllib.parse.urlparse(str(url or ""))
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        return False
    try:
        for info in socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM):
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                return False
    except Exception:
        return False
    return True

class PublicOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_url(newurl):
            raise ValueError("重定向目标不是公网 HTTP(S)，已阻止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(url, accept="application/json,text/plain,*/*"):
    if not safe_url(url):
        raise ValueError("URL 非公网 HTTP(S) 地址，已拒绝请求")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Cache-Control": "no-cache"})
    opener = urllib.request.build_opener(PublicOnlyRedirect())
    with opener.open(req, timeout=TIMEOUT) as response:
        body = response.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ValueError("响应超过 5MB")
        return response.status, response.headers.get("Content-Type", ""), body

def parse_config(data):
    if isinstance(data, list):
        return {"sites": [], "repos": data, "shape": "array"}
    if not isinstance(data, dict):
        return {"sites": [], "repos": [], "shape": "unknown"}
    sites = data.get("sites")
    if not isinstance(sites, list) and isinstance(data.get("data"), dict):
        sites = data["data"].get("sites")
    repos = data.get("urls") if isinstance(data.get("urls"), list) else []
    if not repos and isinstance(data.get("data"), dict) and isinstance(data["data"].get("urls"), list):
        repos = data["data"]["urls"]
    shape = "tvbox_config" if isinstance(sites, list) else ("multi_repo" if repos else "json")
    return {"sites": sites if isinstance(sites, list) else [], "repos": repos, "shape": shape}

def expand_repositories(cfg, depth=0, seen=None):
    """Recursively discover sites from explicitly authorized root config repos."""
    seen = seen or set()
    sites = list(cfg.get("sites", []))
    repo_urls = []
    if depth >= 2:
        return sites, repo_urls
    for entry in cfg.get("repos", [])[:20]:
        ref = entry.get("url") or entry.get("uri") if isinstance(entry, dict) else entry
        ref = str(ref or "").strip()
        if not ref or ref in seen or not safe_url(ref):
            continue
        seen.add(ref)
        repo_urls.append(ref)
        try:
            _, _, body = fetch(ref)
            child = parse_config(json.loads(body.decode("utf-8-sig")))
            child_sites, child_repos = expand_repositories(child, depth + 1, seen)
            sites.extend(child_sites)
            repo_urls.extend(child_repos)
        except Exception:
            continue
        if len(sites) >= 100:
            break
    # Stable deduplication by API URL.
    unique, keys = [], set()
    for site in sites:
        key = str(site.get("api") or site.get("key") or site.get("name") or "")
        if key and key not in keys:
            keys.add(key)
            unique.append(site)
    return unique[:100], repo_urls[:40]

def api_base(site):
    api = str(site.get("api") or "").strip()
    if not api or not safe_url(api):
        return ""
    return api

def first_vod_id(payload):
    if not isinstance(payload, dict):
        return None
    rows = payload.get("list") or payload.get("data", {}).get("list", [])
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0].get("vod_id") or rows[0].get("id")
    return None

def probe_site(site, keyword, do_decode):
    result = {"site": site, "site_name": site.get("name") or "未命名站点", "api": site.get("api", ""),
              "search_ok": False, "detail_ok": False, "decode_ok": None, "note": ""}
    base = api_base(site)
    if not base:
        result["note"] = "站点 API 地址无效或非公网地址"
        return result
    q = urllib.parse.urlencode({"ac": "videolist", "wd": keyword})
    try:
        status, _, body = fetch(base + ("&" if "?" in base else "?") + q)
        data = json.loads(body.decode("utf-8-sig"))
        result["search_ok"] = 200 <= status < 300 and isinstance(data, dict) and isinstance(data.get("list", data.get("data", {}).get("list", [])), list)
        vid = first_vod_id(data)
        if not result["search_ok"] or not vid:
            result["note"] = "搜索请求有响应，但没有可用于详情验证的影片记录"
            return result
        detail_q = urllib.parse.urlencode({"ac": "detail", "ids": str(vid)})
        status2, _, body2 = fetch(base + ("&" if "?" in base else "?") + detail_q)
        detail = json.loads(body2.decode("utf-8-sig"))
        rows = detail.get("list") or detail.get("data", {}).get("list", [])
        result["detail_ok"] = 200 <= status2 < 300 and isinstance(rows, list) and bool(rows)
        if not result["detail_ok"]:
            result["note"] = "搜索成功，详情接口未返回有效记录"
            return result
        if do_decode and shutil.which("ffprobe"):
            play = rows[0].get("vod_play_url", "")
            candidate = ""
            for part in str(play).replace("#", "$").split("$"):
                if part.startswith(("http://", "https://")):
                    candidate = part.strip()
                    break
            if candidate and safe_url(candidate):
                p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", "-rw_timeout", "10000000", candidate],
                                   capture_output=True, text=True, timeout=20)
                result["decode_ok"] = p.returncode == 0 and bool(p.stdout.strip())
                result["note"] = "搜索、详情及媒体流解码均通过" if result["decode_ok"] else "搜索与详情通过，但媒体流解码失败"
            else:
                result["decode_ok"] = False
                result["note"] = "搜索与详情通过，但未提取到可探测的公网播放直链"
        else:
            result["note"] = "搜索与详情通过；未运行媒体解码（未启用或 ffprobe 不可用）"
    except Exception as exc:
        result["note"] = type(exc).__name__ + ": " + str(exc)[:180]
    return result

def check_source(item, do_decode=True):
    started = time.monotonic()
    out = {"name": item.get("name", "未命名"), "url": item.get("url", ""),
           "kind": item.get("kind", "tvbox_config"), "authorized": bool(item.get("authorized")),
           "authorization_basis": item.get("authorization_basis", ""),
           "http_ok": False, "json_ok": False, "structure_ok": False,
           "search_ok": False, "detail_ok": False, "decode_ok": None,
           "app_playback_ok": None, "discovered_sites": [], "status": None, "note": ""}
    if not out["authorized"] or not out["authorization_basis"].strip():
        out["note"] = "未提供授权确认及依据；仅登记，不主动探测、不推荐"
        out["checked_at"] = now()
        return out
    try:
        status, ctype, body = fetch(item["url"])
        out["status"], out["http_ok"] = status, 200 <= status < 300
        data = json.loads(body.decode("utf-8-sig"))
        out["json_ok"] = isinstance(data, (dict, list))
        cfg = parse_config(data)
        out["structure_ok"] = cfg["shape"] in ("tvbox_config", "multi_repo") and bool(cfg["sites"] or cfg["repos"])
        out["config_shape"] = cfg["shape"]
        all_sites, repo_urls = expand_repositories(cfg)
        out["site_count"] = len(all_sites)
        out["repo_count"] = len(repo_urls)
        out["repo_urls"] = repo_urls
        out["discovery_count"] = len(all_sites)
        keyword = item.get("probe_keyword", "guardian")
        for site in all_sites[:int(item.get("max_sites", 30))]:
            if not isinstance(site, dict):
                continue
            s = probe_site(site, keyword, do_decode and bool(item.get("allow_media_decode", False)))
            out["discovered_sites"].append(s)
        if out["discovered_sites"]:
            out["search_ok"] = any(x["search_ok"] for x in out["discovered_sites"])
            out["detail_ok"] = any(x["detail_ok"] for x in out["discovered_sites"])
            decoded = [x["decode_ok"] for x in out["discovered_sites"] if x["decode_ok"] is not None]
            out["decode_ok"] = any(decoded) if decoded else None
        out["quality_score"] = min(100, (15 if out["http_ok"] else 0) + (10 if out["json_ok"] else 0) + (15 if out["structure_ok"] else 0) + (30 if out["search_ok"] else 0) + (30 if out["detail_ok"] else 0) + (10 if out["decode_ok"] is True else 0))
        out["note"] = "结构可用不等于授权有效；站点搜索、详情、解码分层记录。连续两次健康检查后才启用，连续三次失败后暂停；影视仓 App 实际播放无法由云端替代验证。"
    except Exception as exc:
        out["note"] = type(exc).__name__ + ": " + str(exc)[:180]
    out["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    out["checked_at"] = now()
    return out

def apply_lifecycle(results, previous):
    """Require two consecutive healthy checks to activate; retire after three failures and recover after two passes."""
    old = {x.get("url"): x for x in previous if x.get("url")}
    for item in results:
        prior = old.get(item.get("url"), {})
        probeable = any(s.get("api") for s in item.get("discovered_sites", []))
        passed = bool(item.get("authorized")) and bool(item.get("http_ok")) and bool(item.get("structure_ok")) and (not probeable or (item.get("search_ok") and item.get("detail_ok")))
        failure_streak = 0 if passed else int(prior.get("failure_streak", 0)) + 1
        success_streak = int(prior.get("success_streak", 0)) + 1 if passed else 0
        item["failure_streak"] = failure_streak
        item["success_streak"] = success_streak
        was_retired = bool(prior.get("retired")) or int(prior.get("failure_streak", 0)) >= 3
        item["retired"] = bool(item.get("authorized")) and (failure_streak >= 3 or (was_retired and success_streak < 2))
        healthy = [s for s in item.get("discovered_sites", []) if s.get("search_ok") and s.get("detail_ok")]
        item["active"] = bool(item.get("authorized")) and bool(healthy) and success_streak >= 2 and not item["retired"]
        item["stability"] = "稳定" if item["active"] else ("恢复观察" if passed and healthy else ("已暂停" if item["retired"] else "观察中"))
    return results

def main():
    cfg = json.loads((ROOT / "sources.json").read_text("utf-8"))
    sources = cfg.get("sources", [])
    previous = []
    report_path = ROOT / "results.json"
    if report_path.exists():
        try:
            previous = json.loads(report_path.read_text("utf-8")).get("results", [])
        except Exception:
            previous = []
    results = apply_lifecycle([check_source(x, do_decode=True) for x in sources], previous)
    export_sites = []
    for item in results:
        if item.get("active"):
            export_sites.extend(s.get("site") for s in item.get("discovered_sites", [])
                                if s.get("search_ok") and s.get("detail_ok") and isinstance(s.get("site"), dict))
    (ROOT / "usable-sources.json").write_text(json.dumps({
        "sites": export_sites, "generated_at": now(),
        "description": "仅包含连续检测中 HTTP/结构/搜索/详情通过的已登记授权站点；媒体解码和影视仓实机播放需单独判断。"
    }, ensure_ascii=False, indent=2), "utf-8")
    summary = {
        "total": len(results),
        "authorized": sum(x["authorized"] for x in results),
        "http_ok": sum(x["http_ok"] for x in results),
        "structure_ok": sum(x["structure_ok"] for x in results),
        "search_ok": sum(x["search_ok"] for x in results),
        "detail_ok": sum(x["detail_ok"] for x in results),
        "decode_ok": sum(x.get("decode_ok") is True for x in results),
        "app_playback_unverified": sum(x["app_playback_ok"] is None for x in results),
        "active": sum(x.get("active", False) for x in results),
        "retired": sum(x.get("retired", False) for x in results),
        "observing": sum(x.get("stability") == "观察中" or x.get("stability") == "恢复观察" for x in results)
    }
    report = {"schema_version": 4, "checked_at": now(), "summary": summary, "results": results,
              "limitations": ["授权由仓库维护者声明，工具不具备法律确权能力",
                              "ffprobe 成功仅代表当前运行环境可解码样本流",
                              "影视仓客户端实际播放必须在目标设备/客户端中验证",
                              "连续两次检查通过后才进入稳定可用列表；连续三次失败后暂停，之后可经连续两次成功恢复"]}
    (ROOT / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for x in results:
        print(x["name"], x["note"])

if __name__ == "__main__":
    main()
