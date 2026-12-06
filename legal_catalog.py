#!/usr/bin/env python3
"""Build a small, rights-filtered public video catalog from Internet Archive.

Only items carrying an explicit allow-listed public-domain / Creative Commons
license and a remotely probeable MP4 are exported. This is not a TVBox third-party
scraper and never tests or republishes unknown IPTV/VOD endpoints.
"""
import json
import os
import re
import socket
import ipaddress
import urllib.parse
import urllib.request
import subprocess
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UA = "TVBox-Source-Guardian-Legal-Catalog/1.0"
BASE = "https://archive.org"
MAX_ITEMS = 24
TRUSTED_COLLECTIONS = {"prelinger"}
MAX_FILE_BYTES = 1_500_000_000
LICENSES = {
    "https://creativecommons.org/licenses/publicdomain/": "Prelinger Public Domain Dedication",
    "https://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
    "https://creativecommons.org/publicdomain/mark/1.0/": "Public Domain Mark 1.0",
    "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
    "https://creativecommons.org/licenses/by/3.0/": "CC BY 3.0",
    "https://creativecommons.org/licenses/by/2.5/": "CC BY 2.5",
    "https://creativecommons.org/licenses/by/2.0/": "CC BY 2.0",
    "https://creativecommons.org/licenses/by/1.0/": "CC BY 1.0",
    "https://creativecommons.org/licenses/by-sa/4.0/": "CC BY-SA 4.0",
    "https://creativecommons.org/licenses/by-sa/3.0/": "CC BY-SA 3.0",
    "https://creativecommons.org/licenses/by-sa/2.5/": "CC BY-SA 2.5",
    "https://creativecommons.org/licenses/by-sa/2.0/": "CC BY-SA 2.0",
}

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def public_archive_url(url):
    p = urllib.parse.urlparse(str(url or ""))
    if p.scheme != "https" or not p.hostname or not (p.hostname == "archive.org" or p.hostname.endswith(".archive.org")):
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)
        return bool(infos) and all(ipaddress.ip_address(x[4][0]).is_global for x in infos)
    except Exception:
        return False

class ArchiveRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public_archive_url(newurl):
            raise ValueError("Internet Archive 重定向目标不在允许的公网域名范围")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def open_archive(url, headers=None, timeout=18):
    if not public_archive_url(url):
        raise ValueError("仅允许访问 archive.org 公网 API 和媒体域名")
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    return urllib.request.build_opener(ArchiveRedirect()).open(req, timeout=timeout)

def get_json(url):
    with open_archive(url, {"Accept": "application/json", "Cache-Control": "no-cache"}) as r:
        body = r.read(4_000_000)
    return json.loads(body.decode("utf-8-sig"))

def canonical_license(value):
    raw = str(value or "").strip().lower()
    raw = raw.replace("http://creativecommons.org/", "https://creativecommons.org/")
    return raw if raw in LICENSES else ""

def pick_mp4(files):
    candidates = []
    for f in files if isinstance(files, list) else []:
        if not isinstance(f, dict):
            continue
        name = str(f.get("name") or "")
        low = name.lower()
        if not low.endswith(".mp4") or any(x in low for x in ("sample", "preview", "thumb", "__ia_thumb")):
            continue
        if str(f.get("private", "false")).lower() in ("true", "1"):
            continue
        try:
            size = int(f.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        if size and size > MAX_FILE_BYTES:
            continue
        candidates.append((size, f))
    if not candidates:
        return None
    # Prefer a reasonably sized MP4; metadata-only/very large files were filtered above.
    candidates.sort(key=lambda pair: (pair[0] == 0, pair[0] if pair[0] else MAX_FILE_BYTES))
    return candidates[0][1]

def build_item(identifier, search_doc, metadata_get=get_json, media_probe=None):
    md = metadata_get(BASE + "/metadata/" + urllib.parse.quote(identifier, safe=""))
    meta = md.get("metadata") or {}
    collections = meta.get("collection") or []
    if isinstance(collections, str):
        collections = [collections]
    if not TRUSTED_COLLECTIONS.intersection({str(x).lower() for x in collections}):
        return None
    license_url = canonical_license(meta.get("licenseurl") or search_doc.get("licenseurl"))
    if not license_url:
        return None
    title_check = str(meta.get("title") or search_doc.get("title") or "").lower()
    if any(term in title_check for term in ("kbs", "tv drama", "episode", "full episode", "highlights", "album")):
        return None
    chosen = pick_mp4(md.get("files"))
    if not chosen:
        return None
    filename = str(chosen["name"])
    media_url = BASE + "/download/" + urllib.parse.quote(identifier, safe="") + "/" + urllib.parse.quote(filename, safe="/")
    if not public_archive_url(media_url):
        return None
    if media_probe is None:
        media_probe = probe_media
    probe = media_probe(media_url)
    if not probe.get("ok"):
        return None
    title = str(meta.get("title") or search_doc.get("title") or identifier).strip()[:220]
    description = re.sub(r"<[^>]+>", " ", str(meta.get("description") or ""))[:500]
    return {
        "id": identifier, "title": title, "description": description,
        "creator": str(meta.get("creator") or "")[:160],
        "year": str(meta.get("year") or search_doc.get("year") or "")[:12],
        "license": LICENSES[license_url], "license_url": license_url,
        "rights_status": "explicit_allowlisted_license",
        "media_url": probe.get("final_url") or media_url,
        "page_url": BASE + "/details/" + urllib.parse.quote(identifier, safe=""),
        "file": filename, "format": str(chosen.get("format") or "MP4"),
        "bytes": int(chosen.get("size") or 0),
        "stream_probe_ok": True, "probe_method": probe.get("method", "HTTP range + ffprobe"),
        "device_playback": "not_verified"
    }

def probe_media(url):
    try:
        with open_archive(url, {"Range": "bytes=0-4095", "Accept": "video/mp4,*/*"}, timeout=15) as r:
            chunk = r.read(4096)
            final_url = r.geturl()
            ctype = r.headers.get("Content-Type", "").lower()
            if r.status not in (200, 206) or not chunk or not public_archive_url(final_url):
                return {"ok": False, "reason": "HTTP range probe failed"}
        if shutil.which("ffprobe"):
            p = subprocess.run(
                ["ffprobe", "-v", "error", "-rw_timeout", "10000000",
                 "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
                 final_url],
                capture_output=True, text=True, timeout=18
            )
            if p.returncode != 0 or not p.stdout.strip():
                return {"ok": False, "reason": "ffprobe could not read media"}
            return {"ok": True, "final_url": final_url, "method": "HTTP range + ffprobe"}
        if "video" not in ctype and not final_url.lower().split("?")[0].endswith(".mp4"):
            return {"ok": False, "reason": "response is not identified as video"}
        return {"ok": True, "final_url": final_url, "method": "HTTP range only; ffprobe unavailable"}
    except Exception as exc:
        return {"ok": False, "reason": type(exc).__name__ + ": " + str(exc)[:140]}

def search_docs(search_get=get_json):
    """Search only the curated Prelinger collection; never trust uploader license fields alone."""
    query = "collection:prelinger AND mediatype:movies AND licenseurl:http*publicdomain*"
    params = urllib.parse.urlencode({
        "q": query, "fl[]": ["identifier", "title", "licenseurl", "year", "collection"],
        "rows": 500, "page": 1, "output": "json"
    }, doseq=True)
    payload = search_get(BASE + "/advancedsearch.php?" + params)
    docs = []
    for row in payload.get("response", {}).get("docs", []):
        ident = row.get("identifier")
        collections = row.get("collection") or []
        if isinstance(collections, str):
            collections = [collections]
        if ident and "prelinger" in {str(x).lower() for x in collections} and canonical_license(row.get("licenseurl")):
            docs.append(row)
    return docs

def build_catalog(search=search_docs, item_builder=build_item):
    items, errors = [], []
    try:
        docs = search()
    except Exception as exc:
        docs, errors = [], [type(exc).__name__ + ": " + str(exc)[:180]]
    for row in docs:
        if len(items) >= MAX_ITEMS:
            break
        try:
            item = item_builder(row["identifier"], row)
            if item:
                items.append(item)
        except Exception as exc:
            errors.append(row.get("identifier", "unknown") + ": " + type(exc).__name__ + ": " + str(exc)[:120])
    # Stable order and dedupe.
    unique = {x["id"]: x for x in items}
    return {
        "schema_version": 1, "generated_at": now(),
        "provider": "Internet Archive", "provider_url": BASE,
        "summary": {"items": len(unique), "rights_allowlisted": len(unique),
                    "stream_probe_passed": len(unique), "device_playback_verified": 0},
        "policy": "仅收录 Internet Archive 官方 Prelinger 策展馆藏、条目级明确 CC0 / Public Domain Mark / CC BY / CC BY-SA 许可及 MP4 云端媒体探测均通过的项目。Internet Archive 上传者可自行声明许可，因此未经可信馆藏来源验证的自声明许可一律不导出。每个项目仍应查看原始详情页和权利声明；云端探测不代表影视仓设备端播放成功。",
        "items": list(unique.values()), "errors": errors[:30]
    }

def write_outputs(catalog):
    (ROOT / "legal-media.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), "utf-8")
    lines = ["#EXTM3U"]
    for item in catalog["items"]:
        title = item["title"].replace("\r", " ").replace("\n", " ").replace(",", " ").replace(chr(34), "")
        lines += [f'# Source: {item["page_url"]}',
                  f'# License: {item["license"]} ({item["license_url"]})',
                  f'# Attribution: {item.get("creator") or "Prelinger Archives"}',
                  f'#EXTINF:-1 group-title="开放授权影片" tvg-name="{title}",{title}',
                  item["media_url"]]
    (ROOT / "legal-media.m3u").write_text("\n".join(lines) + "\n", "utf-8")

def main():
    catalog = build_catalog()
    write_outputs(catalog)
    print(json.dumps({"summary": catalog["summary"], "errors": catalog["errors"][:5]}, ensure_ascii=False))

if __name__ == "__main__":
    main()
