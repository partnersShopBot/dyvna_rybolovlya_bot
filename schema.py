import json, os, urllib.request, urllib.parse, urllib.error
ACC, TOK = os.environ["CF_ACCOUNT_ID"], os.environ["CF_API_TOKEN"]; BASE = f"https://api.cloudflare.com/client/v4/accounts/{ACC}/ai"
def g(u):
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"Authorization": f"Bearer {TOK}", "User-Agent": "divna/1.0"}), timeout=60).read())
    except urllib.error.HTTPError as e: return {"ошибка": e.code, "текст": e.read()[:200].decode("utf-8", "replace")}
rows = g(f"{BASE}/models/search?per_page=100").get("result") or []
for m in rows:
    pr = {p["property_id"]: p["value"] for p in m.get("properties", [])}
    print("МОДЕЛЬ", m["name"], "|", (m.get("task") or {}).get("name"), "| vision", pr.get("vision"), "| beta", pr.get("beta"), "| deprecated", pr.get("planned_deprecation_date"), "|", json.dumps(pr.get("price"))[:260])
for n in ("@cf/moondream/moondream3.1-9B-A2B", "@cf/black-forest-labs/flux-2-klein-4b"): print("СХЕМА", n, json.dumps(g(f"{BASE}/models/schema?model={urllib.parse.quote(n, safe='')}").get("result"), ensure_ascii=False)[:7000])
