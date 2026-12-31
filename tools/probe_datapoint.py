"""只读探测：保存产品数据点定义并测试登录端点的返回格式。"""
import json
import sys
import requests

APP_ID = "1b7299db43b045288b43e4d39e4c97a4"
PK = "7f65d22016714defb440e89fc3576042"
BASE = "https://api.gizwits.com"
H = {"X-Gizwits-Application-Id": APP_ID, "User-Agent": "curl/8"}


def main():
    r = requests.get(BASE + "/app/datapoint", params={"product_key": PK}, headers=H, timeout=20)
    print("datapoint HTTP", r.status_code)
    d = r.json()
    with open("tools/datapoint.json", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    print({k: v for k, v in d.items() if k != "entities"})
    for e in d.get("entities", []):
        print("ENTITY", e.get("display_name"), e.get("name"), "attrs", len(e.get("attrs", [])))
        for a in e.get("attrs", []):
            extra = {k: v for k, v in a.items() if k not in ("id", "name", "data_type", "type", "desc", "display_name", "position")}
            print(" ", a.get("id"), a.get("name"), a.get("data_type"), a.get("type"), "desc=", a.get("desc"), extra or "")
    if "--login-probe" in sys.argv:
        # 用明显无效的占位账号探测登录接口的字段要求与响应格式，不涉及任何真实账号。
        for body in (
            {"phone": "00000000000", "password": "invalid-probe-password", "lang": "en"},
        ):
            rr = requests.post(BASE + "/app/login", headers={**H, "Content-Type": "application/json"}, json=body, timeout=20)
            print("login-probe HTTP", rr.status_code, rr.text[:500])


if __name__ == "__main__":
    main()
