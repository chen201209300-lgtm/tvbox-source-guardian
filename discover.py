#!/usr/bin/env python3
"""Discover public source repositories and inspect static config files safely.

The scanner never executes repository code, spiders, plugins, JavaScript, or remote
site APIs. Public repository visibility is not proof of content/playback rights.
"""
import json
import os
import time
import urllib.parse
import urllib.request
import urllib.error
import socket
import ipaddress
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "TVBox-Source-Guardian-Discovery/2.0"
MAX_CONFIG_BYTES = 1_000_000
MAX_REPO_PROBES = 12
MAX_FILES_PER_REPO = 3
MAX_CHILD_CONFIGS_PER_REPO = 3
QUERIES = [
    ("tvbox", "tvbox config in:name,description,readme"),
    ("tvbox", "TVBox interface source config in:name,description,readme"),
    ("tvbox", "影视仓 TVBox config repository"),
    ("free_iptv", "free-to-air IPTV playlist in:name,description,readme"),
    ("free_iptv", "official free live TV M3U public channels"),
    ("free_iptv", "open source IPTV playlist legal free channels"),
    ("open_media", "public domain video API in:name,description,readme"),
    ("open_media", "public domain film archive streaming API"),
    ("creative_commons", "creative commons streaming video catalog in:name,description,readme"),
    ("creative_commons", "openly licensed films CC BY CC0 video collection"),
]
BLOCK_TERMS = ("paid iptv", "premium", "xtream login", "crack", "破解", "盗版", "付费会员", "绕过 drm")
SEEDS = [
    {"name":"TVboxorg/TVbox","url":"https://github.com/TVboxorg/TVbox","category":"tvbox","note":"社区 TVBox 配置聚合索引；第三方接口授权需逐项核验。"},
    {"name":"jiji262/awesome-tvbox","url":"https://github.com/jiji262/awesome-tvbox","category":"tvbox","note":"TVBox / 影视仓生态索引；公开链接不等于播放授权。"},
    {"name":"iptv-org/iptv","url":"https://github.com/iptv-org/iptv","category":"free_iptv","note":"公开直播频道目录；频道转播权与地区限制仍需核验。"},
    {"name":"Guovin/iptv-api","url":"https://github.com/Guovin/iptv-api","category":"free_iptv","note":"直播源采集与测速工具；不执行其脚本。"},
    {"name":"NASA Image and Video Library API","url":"https://images-api.nasa.gov/search?q=apollo&media_type=video","category":"open_media","note":"NASA 官方媒体检索 API；单个素材仍需检查版权/署名说明。"},
    {"name":"Internet Archive Feature Films","url":"https://archive.org/details/feature_films","category":"open_media","note":"开放馆藏目录；每部作品的许可状态必须逐项核验。"}
]

def relevant(item, category):
    name = (item.get("full_name") or "").lower()
    desc = (item.get("description") or "").lower()
    text = name + " " + desc
    if category == "tvbox":
        return "tvbox" in text or "影视仓" in text or "catvod" in text
    if category == "free_iptv":
        return ("iptv" in text or "m3u" in text) and any(x in text for x in ("free", "open", "public", "legal", "official", "免费", "公开"))
    if category == "open_media":
        return any(x in text for x in ("public domain", "archive.org", "nasa", "open movie", "open media", "公有领域"))
    if category == "creative_commons":
        return any(x in text for x in ("creative commons", "cc-by", "cc0", "wikimedia commons", "openly licensed"))
    return False

def request_json(url):
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=18) as response:
        return json.loads(response.read(8_000_000).decode("utf-8"))

def is_public_http_url(url):
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(item[4][0]).is_global for item in addresses)
    except Exception:
        return False

class PublicOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_http_url(newurl):
            raise ValueError("重定向目标不是公网 HTTP(S)，已阻止")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch_public_config(url):
    if not is_public_http_url(url):
        raise ValueError("仅允许读取公网 HTTP(S) 配置地址")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/plain,application/json,*/*", "Cache-Control": "no-cache"})
    opener = urllib.request.build_opener(PublicOnlyRedirect())
    with opener.open(req, timeout=12) as response:
        body = response.read(MAX_CONFIG_BYTES + 1)
    if len(body) > MAX_CONFIG_BYTES:
        raise ValueError("配置文件超过 1MB，跳过")
    return body.decode("utf-8-sig", errors="replace")

def fetch_raw_config(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname != "raw.githubusercontent.com" or parsed.scheme != "https":
        raise ValueError("仓库文件只允许从 raw.githubusercontent.com 读取")
    return fetch_public_config(url)

def inspect_config_payload(raw):
    """Classify JSON TVBox structures or M3U playlists; never execute embedded code."""
    try:
        data = json.loads(raw)
    except Exception:
        lines = [line.strip() for line in raw.splitlines()]
        streams = [line for line in lines if line.startswith(("http://", "https://"))]
        channels = sum(line.startswith("#EXTINF") for line in lines)
        return {
            "format": "m3u_or_text_playlist" if channels or streams else "unknown",
            "structure_ok": bool(streams), "channel_count": channels,
            "stream_url_count": len(streams), "site_count": 0, "repo_count": 0,
            "repo_url_candidates": [], "site_api_candidates": [], "script_refs": []
        }

    if isinstance(data, list):
        return {"format": "json_array", "structure_ok": False, "site_count": 0,
                "repo_count": len(data), "repo_url_candidates": [], "site_api_candidates": [], "script_refs": []}
    if not isinstance(data, dict):
        return {"format": "json_unknown", "structure_ok": False, "site_count": 0,
                "repo_count": 0, "repo_url_candidates": [], "site_api_candidates": [], "script_refs": []}

    payload = data.get("data") if isinstance(data.get("data"), dict) else {}
    sites = data.get("sites") if isinstance(data.get("sites"), list) else payload.get("sites", [])
    repos = data.get("urls") if isinstance(data.get("urls"), list) else payload.get("urls", [])
    apis, scripts, child_configs = {}, {}, {}
    for site in sites if isinstance(sites, list) else []:
        if not isinstance(site, dict):
            continue
        api = site.get("api")
        if not isinstance(api, str) or not api.startswith(("http://", "https://")):
            continue
        parsed_api = urllib.parse.urlparse(api)
        entry = {"name": str(site.get("name") or "未命名站点")[:100], "api": api[:1000]}
        if parsed_api.path.lower().endswith((".js", ".mjs", ".jar", ".py", ".wasm")):
            scripts[api] = entry
        else:
            apis[api] = entry
    for item in repos if isinstance(repos, list) else []:
        if isinstance(item, str):
            child_url, child_name = item, "未命名子仓"
        elif isinstance(item, dict):
            child_url, child_name = item.get("url") or item.get("uri") or "", item.get("name") or "未命名子仓"
        else:
            continue
        if isinstance(child_url, str) and child_url.startswith(("http://", "https://")):
            child_configs[child_url] = {"name": str(child_name)[:100], "url": child_url[:1500]}
    shape = "tvbox_single_repo" if isinstance(sites, list) and sites else (
        "tvbox_multi_repo" if isinstance(repos, list) and repos else "json_unknown")
    return {
        "format": shape,
        "structure_ok": shape in ("tvbox_single_repo", "tvbox_multi_repo"),
        "site_count": len(sites) if isinstance(sites, list) else 0,
        "repo_count": len(repos) if isinstance(repos, list) else 0,
        "repo_url_candidates": list(child_configs.values())[:100],
        "site_api_candidates": list(apis.values())[:100],
        "script_refs": list(scripts.values())[:100]
    }

def rank_repo(item, category):
    name = item.get("full_name", "")
    desc = item.get("description") or ""
    text = (name + " " + desc).lower()
    license_id = (item.get("license") or {}).get("spdx_id")
    blocked = any(term in text for term in BLOCK_TERMS)
    score = 0
    if license_id and license_id not in ("NOASSERTION", "OTHER"):
        score += 2
    if item.get("pushed_at", "")[:4] >= str(datetime.now(timezone.utc).year - 1):
        score += 1
    if category in ("free_iptv", "open_media", "creative_commons"):
        score += 2
    if blocked:
        score = 0
    return {
        "name": name, "description": desc, "url": item.get("html_url"),
        "default_branch": item.get("default_branch"), "license": license_id or "未声明",
        "stars": item.get("stargazers_count", 0), "updated_at": item.get("pushed_at"),
        "category": category, "discovery_score": score,
        "status": "待审核", "review_required": True,
        "note": "仓库元数据已发现；内容授权和实际播放尚未验证。"
    }

def inspect_github_repo(candidate, get=request_json, raw_fetch=fetch_raw_config, child_fetch=fetch_public_config):
    """Check repository and inspect up to three static data files. Never call site APIs."""
    result = {
        "repo_available": False, "config_files_checked": 0, "valid_config_files": 0,
        "config_checks": [], "site_api_candidates": [], "script_refs": [], "child_config_checks": [], "site_apis_tested": False,
        "media_playback_tested": False, "inspection_status": "未检查"
    }
    parsed = urllib.parse.urlparse(candidate.get("url", ""))
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if parsed.scheme != "https" or parsed.hostname != "github.com" or len(parts) < 2:
        result["inspection_status"] = "非 GitHub 仓库或目录链接"
        return result
    owner, repo_name = parts[0], parts[1].removesuffix(".git")
    try:
        meta = get("https://api.github.com/repos/" + owner + "/" + repo_name)
        result["repo_available"] = True
        branch = meta.get("default_branch") or candidate.get("default_branch") or "main"
        tree_url = "https://api.github.com/repos/" + owner + "/" + repo_name + "/git/trees/" + urllib.parse.quote(branch, safe="") + "?recursive=1"
        tree = get(tree_url)
        paths = [entry.get("path", "") for entry in tree.get("tree", [])
                 if entry.get("type") == "blob" and entry.get("path", "").lower().endswith((".json", ".m3u", ".m3u8", ".txt"))]
        paths = [path for path in paths if not any(x in path.lower() for x in (
            "package-lock", "yarn.lock", "pnpm-lock", "node_modules", "vendor/", "test/", "example/",
            "alias.txt", "blacklist", "filter", "robots.txt", "readme", "demo.txt", "expected/"
        ))]
        paths = [path for path in paths if not path.lower().endswith(".txt") or any(
            term in path.lower() for term in ("live", "playlist", "source", "tvbox", "iptv", "stream", "channel", "m3u")
        )]
        preferred = [path for path in paths if any(x in path.lower() for x in (
            "tvbox", "config", "official", "source", "iptv", "playlist", "live"
        ))]
        chosen = (preferred + [path for path in paths if path not in preferred])[:MAX_FILES_PER_REPO]
        api_candidates, script_refs = {}, {}
        child_candidates = {}
        for path in chosen:
            raw_url = "https://raw.githubusercontent.com/" + owner + "/" + repo_name + "/" + urllib.parse.quote(branch, safe="") + "/" + urllib.parse.quote(path, safe="/")
            try:
                parsed_result = inspect_config_payload(raw_fetch(raw_url))
                result["config_files_checked"] += 1
                if parsed_result.get("structure_ok"):
                    result["valid_config_files"] += 1
                for api in parsed_result.get("site_api_candidates", []):
                    api_candidates[api["api"]] = api
                for script in parsed_result.get("script_refs", []):
                    script_refs[script["api"]] = script
                for child in parsed_result.get("repo_url_candidates", []):
                    child_candidates[child["url"]] = child
                result["config_checks"].append({"path": path, **parsed_result, "fetch_ok": True})
            except Exception as exc:
                result["config_files_checked"] += 1
                result["config_checks"].append({
                    "path": path, "fetch_ok": False, "structure_ok": False,
                    "format": "unreadable", "error": type(exc).__name__ + ": " + str(exc)[:140]
                })

        child_checks = []
        for child in list(child_candidates.values())[:MAX_CHILD_CONFIGS_PER_REPO]:
            try:
                parsed_child = inspect_config_payload(child_fetch(child["url"]))
                result["config_files_checked"] += 1
                if parsed_child.get("structure_ok"):
                    result["valid_config_files"] += 1
                for api in parsed_child.get("site_api_candidates", []):
                    api_candidates[api["api"]] = api
                for script in parsed_child.get("script_refs", []):
                    script_refs[script["api"]] = script
                child_checks.append({"name": child["name"], "url": child["url"], **parsed_child, "fetch_ok": True})
            except Exception as exc:
                result["config_files_checked"] += 1
                child_checks.append({
                    "name": child["name"], "url": child["url"], "fetch_ok": False,
                    "structure_ok": False, "format": "unreadable",
                    "error": type(exc).__name__ + ": " + str(exc)[:140]
                })
        result["child_config_checks"] = child_checks
        result["site_api_candidates"] = list(api_candidates.values())[:100]
        result["script_refs"] = list(script_refs.values())[:100]
        result["inspection_status"] = "配置文件已检查" if result["config_files_checked"] else "仓库可访问，未找到可识别配置文件"
        result["note"] = "检查公开仓库和少量明确引用的子配置 HTTP/结构；仅提取站点 API 候选，不请求 API、不播放媒体、不执行远程脚本。"
    except Exception as exc:
        result["inspection_status"] = "仓库检查失败"
        result["note"] = type(exc).__name__ + ": " + str(exc)[:160]
    return result

def discover(search=request_json, repo_inspector=inspect_github_repo):
    found = {}
    errors = []
    for category, query in QUERIES:
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
            "q": query, "sort": "updated", "order": "desc", "per_page": 15
        })
        try:
            data = search(url)
            for item in data.get("items", []):
                if not relevant(item, category):
                    continue
                full = item.get("full_name")
                if not full or full.lower() == "chen201209300-lgtm/tvbox-source-guardian":
                    continue
                candidate = rank_repo(item, category)
                previous = found.get(full)
                if previous is None or candidate["discovery_score"] > previous["discovery_score"]:
                    found[full] = candidate
        except Exception as exc:
            errors.append({"query": query, "error": type(exc).__name__ + ": " + str(exc)[:160]})
        time.sleep(1)

    candidates = [item for item in found.values()]
    for seed in SEEDS:
        candidates.append({
            "name": seed["name"], "description": seed["note"], "url": seed["url"],
            "default_branch": None, "license": "需核验", "stars": 0,
            "updated_at": None, "category": seed["category"], "discovery_score": 0,
            "status": "待审核", "review_required": True,
            "note": "人工维护的高相关候选；内容授权未认定。"
        })
    unique = {}
    for item in candidates:
        unique[item["url"]] = item
    candidates = list(unique.values())
    candidates.sort(key=lambda item: (
        item["discovery_score"], item["updated_at"] or "", item.get("stars") or 0
    ), reverse=True)

    inspected = 0
    for candidate in candidates:
        if inspected >= MAX_REPO_PROBES:
            break
        if not candidate.get("url", "").startswith("https://github.com/"):
            candidate["inspection"] = {
                "inspection_status": "目录/API 候选",
                "site_apis_tested": False, "media_playback_tested": False,
                "note": "此候选不是 GitHub 仓库；尚未请求其媒体 API。"
            }
            continue
        candidate["inspection"] = repo_inspector(candidate)
        inspected += 1

    api_count = sum(len(item.get("inspection", {}).get("site_api_candidates", [])) for item in candidates)
    script_count = sum(len(item.get("inspection", {}).get("script_refs", [])) for item in candidates)
    checked_files = sum(item.get("inspection", {}).get("config_files_checked", 0) for item in candidates)
    child_fetched = sum(sum(1 for child in item.get("inspection", {}).get("child_config_checks", []) if child.get("fetch_ok")) for item in candidates)
    valid_files = sum(item.get("inspection", {}).get("valid_config_files", 0) for item in candidates)
    return {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {
            "queries": len(QUERIES), "candidates": len(candidates),
            "repositories_inspected": inspected, "config_files_checked": checked_files,
            "valid_config_files": valid_files, "child_configs_fetched": child_fetched,
            "site_api_candidates_extracted": api_count, "remote_script_refs": script_count,
            "review_required": len(candidates), "auto_activated": 0
        },
        "policy": "候选仓库仅作静态配置检查。代码许可证不等于影视内容授权。提取出的站点 API 不会被请求、不会进入可用源列表；只有明确授权的 API 才进入深度检测。所有远程脚本/爬虫均不执行。",
        "candidates": candidates[:60], "errors": errors
    }

if __name__ == "__main__":
    result = discover()
    (ROOT / "discovery-candidates.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
