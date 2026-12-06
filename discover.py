#!/usr/bin/env python3
"""Discover candidate repositories and open media catalogues.
Discovery is deliberately separate from the authorized active-source registry:
public visibility is not proof of redistribution or playback rights.
"""
import json, urllib.parse, urllib.request, urllib.error, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "TVBox-Source-Guardian-Discovery/1.0"
QUERIES = [
    ("tvbox", "tvbox config in:name,description,readme"),
    ("free_iptv", "free-to-air IPTV playlist in:name,description,readme"),
    ("open_media", "public domain video API in:name,description,readme"),
    ("creative_commons", "creative commons streaming video catalog in:name,description,readme"),
]
BLOCK_TERMS = ("paid iptv", "premium", "xtream login", "crack", "破解", "盗版", "付费会员", "绕过 drm")

def request_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read(2_000_000).decode("utf-8"))

def rank_repo(item, category):
    name = item.get("full_name", "")
    desc = item.get("description") or ""
    text = (name + " " + desc).lower()
    license = (item.get("license") or {}).get("spdx_id")
    blocked = any(term in text for term in BLOCK_TERMS)
    score = 0
    if license and license not in ("NOASSERTION", "OTHER"):
        score += 2
    if item.get("pushed_at", "")[:4] >= str(datetime.now(timezone.utc).year - 1):
        score += 1
    if category in ("free_iptv", "open_media", "creative_commons"):
        score += 2
    if blocked:
        score = 0
    return {
        "name": name, "description": desc, "url": item.get("html_url"),
        "default_branch": item.get("default_branch"), "license": license or "未声明",
        "stars": item.get("stargazers_count", 0), "updated_at": item.get("pushed_at"),
        "category": category, "discovery_score": score,
        "status": "待审核", "review_required": True,
        "note": "仅完成仓库元数据发现；尚未验证内容授权、配置安全性或实际播放能力。"
    }

def discover(search=request_json):
    found = {}
    for category, query in QUERIES:
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
            "q": query, "sort": "updated", "order": "desc", "per_page": 15
        })
        try:
            data = search(url)
            for item in data.get("items", []):
                full = item.get("full_name")
                if not full:
                    continue
                candidate = rank_repo(item, category)
                previous = found.get(full)
                if previous is None or candidate["discovery_score"] > previous["discovery_score"]:
                    found[full] = candidate
        except Exception as exc:
            # Keep partial discovery results and record the failed query.
            found.setdefault("_errors", []).append({"category": category, "error": type(exc).__name__ + ": " + str(exc)[:160]})
        time.sleep(0.25)
    candidates = [x for k, x in found.items() if k != "_errors"]
    candidates.sort(key=lambda x: (x["discovery_score"], x["updated_at"] or "", x["stars"]), reverse=True)
    return {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {"queries": len(QUERIES), "candidates": len(candidates),
                    "review_required": len(candidates), "auto_activated": 0},
        "policy": "发现不等于授权。候选仓库不自动执行远程脚本、不自动探测其站点 API、不进入 usable-sources.json；审核授权后才可登记到 sources.json。",
        "candidates": candidates[:60], "errors": found.get("_errors", [])
    }

if __name__ == "__main__":
    result = discover()
    (ROOT / "discovery-candidates.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
