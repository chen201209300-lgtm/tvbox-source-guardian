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
    {"name":"TVboxorg/TVbox","url":"https://github.com/TVboxorg/TVbox","category":"tvbox","note":"社区 TVBox 配置聚合与接口可用性目录；第三方接口授权需逐项核验。"},
    {"name":"jiji262/awesome-tvbox","url":"https://github.com/jiji262/awesome-tvbox","category":"tvbox","note":"TVBox / 影视仓生态索引；公开链接不等于播放授权。"},
    {"name":"iptv-org/iptv","url":"https://github.com/iptv-org/iptv","category":"free_iptv","note":"公开直播频道目录；频道转播权与地区限制仍需核验。"},
    {"name":"Guovin/iptv-api","url":"https://github.com/Guovin/iptv-api","category":"free_iptv","note":"直播源自动采集与测速工具；只适合研究其合法来源策略。"},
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
            # Keep partial discovery results and record the failed query.
            found.setdefault("_errors", []).append({"category": category, "error": type(exc).__name__ + ": " + str(exc)[:160]})
        time.sleep(0.25)
    candidates = [x for k, x in found.items() if k != "_errors"]
    for seed in SEEDS:
        candidates.append({
            "name": seed["name"], "description": seed["note"], "url": seed["url"],
            "default_branch": None, "license": "需核验", "stars": None,
            "updated_at": None, "category": seed["category"], "discovery_score": 0,
            "status": "待审核", "review_required": True,
            "note": "人工维护的高相关候选；未自动探测，也未认定内容授权。"
        })
    # De-duplicate curated seeds and API search results by canonical URL/name.
    unique = {}
    for item in candidates:
        unique[item["url"]] = item
    candidates = list(unique.values())
    candidates.sort(key=lambda x: (x["discovery_score"], x["updated_at"] or "", x["stars"]), reverse=True)
    return {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {"queries": len(QUERIES), "candidates": len(candidates),
                    "review_required": len(candidates), "auto_activated": 0, "curated_seeds": len(SEEDS)},
        "policy": "发现不等于授权。候选仓库不自动执行远程脚本、不自动探测其站点 API、不进入 usable-sources.json；审核授权后才可登记到 sources.json。",
        "candidates": candidates[:60], "errors": found.get("_errors", [])
    }

if __name__ == "__main__":
    result = discover()
    (ROOT / "discovery-candidates.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
