import json,time,urllib.request,urllib.error
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def check(item):
    start=time.monotonic()
    out={"name":item.get("name","未命名"),"url":item["url"],"kind":item.get("kind","json"),
         "category":item.get("category","公开目录接口"),"homepage":item.get("homepage",""),
         "fallback_url":item.get("fallback_url",""),"rights_note":item.get("rights_note","需逐项核验内容授权"),
         "http_ok":False,"json_ok":False,"structure_ok":False,"status":None,
         "elapsed_ms":None,"item_count":0,"note":""}
    try:
        req=urllib.request.Request(item["url"],headers={"User-Agent":"TVBox-Source-Guardian/1.2","Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=25) as r:
            body=r.read(5_000_001);out["status"]=r.status;out["http_ok"]=200<=r.status<400
            if len(body)>5_000_000:out["note"]="响应超过 5MB，未解析"
            else:
                try:
                    data=json.loads(body.decode("utf-8-sig"));out["json_ok"]=isinstance(data,(dict,list))
                    if item.get("kind")=="tvbox_config":
                        sites=data.get("sites") if isinstance(data,dict) else None
                        urls=data.get("urls") if isinstance(data,dict) else None
                        out["structure_ok"]=bool((isinstance(sites,list) and sites) or (isinstance(urls,list) and urls))
                        out["item_count"]=len(sites or urls) if out["structure_ok"] else 0
                        out["note"]=f"TVBox 单仓或多仓结构匹配，含 {out['item_count']} 个站点；未验证站点授权、播放成功或远程 spider/JAR 安全性" if out["structure_ok"] else "JSON 可解析，但没有有效的 sites 数组"
                    elif item.get("kind")=="nasa_media":
                        out["structure_ok"]=isinstance(data,dict) and isinstance(data.get("collection",{}).get("items"),list)
                        out["item_count"]=len(data.get("collection",{}).get("items",[])) if out["structure_ok"] else 0
                        out["note"]=f"接口结构正常，样本返回 {out['item_count']} 条；目录可用不代表每条内容均获授权或可播放" if out["structure_ok"] else "JSON 可解析，但未匹配预期接口结构"
                    elif item.get("kind")=="archive_search":
                        out["structure_ok"]=isinstance(data,dict) and isinstance(data.get("response",{}).get("docs"),list)
                        out["item_count"]=len(data.get("response",{}).get("docs",[])) if out["structure_ok"] else 0
                        out["note"]=f"接口结构正常，样本返回 {out['item_count']} 条；目录可用不代表每条内容均获授权或可播放" if out["structure_ok"] else "JSON 可解析，但未匹配预期接口结构"
                    else:
                        out["structure_ok"]=out["json_ok"]
                except Exception:out["note"]="HTTP 正常，但响应不是有效 JSON"
    except urllib.error.HTTPError as e:out["status"]=e.code;out["note"]=f"HTTP 错误：{e.code}"
    except Exception as e:out["note"]=f"{type(e).__name__}: {str(e)[:150]}"
    out["elapsed_ms"]=round((time.monotonic()-start)*1000)
    out["checked_at"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
    return out

def discover_public_media():
    # Only the official NASA catalog and its own media host are used.
    import subprocess
    from urllib.parse import urlparse
    found=[]
    try:
        url="https://images-api.nasa.gov/search?q=earth&media_type=video&page_size=10"
        with urllib.request.urlopen(url,timeout=20) as r:
            data=json.load(r)
        for item in data.get("collection",{}).get("items",[])[:5]:
            meta=item.get("data",[{}])[0]
            asset=item.get("href","")
            if urlparse(asset).hostname!="images-assets.nasa.gov" or not asset.startswith("https://"):continue
            try:
                with urllib.request.urlopen(asset,timeout=15) as r: links=json.load(r)
                media=next((x for x in links if isinstance(x,str) and x.startswith("https://") and urlparse(x).hostname=="images-assets.nasa.gov" and x.lower().endswith(".mp4")),None)
                if not media:continue
                result={"name":meta.get("title","NASA video"),"url":media,"kind":"public_video","http_ok":False,"structure_ok":False,"playback_ok":False,"note":"NASA official media; check item-specific rights and credits"}
                try:
                    p=subprocess.run(["ffmpeg","-nostdin","-v","error","-rw_timeout","10000000","-i",media,"-map","0:v:0","-t","3","-f","null","-"],capture_output=True,timeout=25)
                    result["playback_ok"]=p.returncode==0
                    result["http_ok"]=result["playback_ok"]
                    result["structure_ok"]=result["playback_ok"]
                    result["note"]+="; "+("3-second video decode passed" if result["playback_ok"] else "decode failed")
                except Exception as e:result["note"]+="; "+type(e).__name__
                found.append(result)
            except Exception:continue
    except Exception as e:print("NASA discovery:",type(e).__name__)
    return found

def main():
    config=json.loads((ROOT/"sources.json").read_text("utf-8"))
    items=config.get("sources",[])
    candidates=[]
    for item in items:
        candidates.append(item)
        if item.get("fallback_url"):
            candidates.append(dict(item,name=item["name"]+"（备用镜像）",url=item["fallback_url"],fallback_url=""))
    results=[check(x) for x in candidates]+discover_public_media()
    report={"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"results":results,
            "summary":{"total":len(results),"http_ok":sum(x["http_ok"] for x in results),
                       "json_ok":sum(x.get("json_ok",False) for x in results),"structure_ok":sum(x["structure_ok"] for x in results)}}
    (ROOT/"results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf-8")
    for x in results:print(x["name"],x.get("status"),x["structure_ok"],x["note"])
if __name__=="__main__":main()
