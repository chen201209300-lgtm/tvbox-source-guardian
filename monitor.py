import json,time,urllib.request,urllib.error
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def check(item):
    url=item["url"];start=time.monotonic()
    out={"name":item.get("name","未命名"),"url":url,"http_ok":False,"json_ok":False,"status":None,"elapsed_ms":None,"note":""}
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"TVBox-Source-Guardian/1.0","Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=15) as r:
            body=r.read(2_000_001);out["status"]=r.status;out["http_ok"]=200<=r.status<400
            if len(body)>2_000_000:out["note"]="响应超过 2MB，未解析"
            else:
                try:
                    data=json.loads(body.decode("utf-8-sig"));out["json_ok"]=isinstance(data,(dict,list));out["note"]="JSON 可解析；不代表播放成功或已获授权" if out["json_ok"] else "JSON 根节点类型异常"
                except Exception:out["note"]="HTTP 正常，但不是有效 JSON"
    except urllib.error.HTTPError as e:out["status"]=e.code;out["note"]=f"HTTP 错误：{e.code}"
    except Exception as e:out["note"]=f"{type(e).__name__}: {str(e)[:150]}"
    out["elapsed_ms"]=round((time.monotonic()-start)*1000);out["checked_at"]=datetime.now(timezone.utc).isoformat(timespec="seconds");return out
def main():
    config=json.loads((ROOT/"sources.json").read_text("utf-8"));results=[check(x) for x in config.get("sources",[])]
    report={"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"results":results}
    (ROOT/"results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf-8")
    for x in results:print(x["name"],x["status"],x["note"])
if __name__=="__main__":main()
