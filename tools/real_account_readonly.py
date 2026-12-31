"""只用你自己的机智云账号做只读探测。

用法（在仓库根目录下的 cmd/PowerShell/终端中运行）：

    python tools\\real_account_readonly.py
    .venv\\Scripts\\python.exe tools\\real_account_readonly.py

行为：
* 用 getpass 在终端里读取密码，不回显、不落到命令行历史、不写文件；
* App 的验证码登录内部其实是固定密码 "123456" 调 userLogin（见 login.html 的
  registerUser/userLogin 调用）；所以密码提示处直接回车即尝试 123456；
* 只调用登录、绑定列表、设备详情、最近数据这四个只读接口；
* 不调用 /app/control，不发送任何控制指令；
* 不在屏幕上打印 token、uid、passcode 或密码，只打印设备概况。
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.util
import ssl
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "custom_components" / "colet_milk"


def _load_api():
    """加载集成里的 const.py / api.py，但不执行需要 Home Assistant 的 __init__.py。"""
    name = "_gizwits_readonly_probe"
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules[name] = pkg
    modules = {}
    for sub in ("const", "api"):
        spec = importlib.util.spec_from_file_location(f"{name}.{sub}", PKG_DIR / f"{sub}.py")
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载 {PKG_DIR / (sub + '.py')}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        modules[sub] = module
    return modules["api"], modules["const"]


def _fmt_timestamp(value) -> str:
    try:
        ts = int(value)
    except (TypeError, ValueError):
        return "（无）"
    if ts <= 0:
        return "（无）"
    dt = datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=8)))
    return f"{ts}（{dt:%Y-%m-%d %H:%M:%S} 北京时间）"


async def _run(region: str) -> int:
    api, const = _load_api()
    try:
        import aiohttp
    except ImportError:
        print("当前 Python 没有安装 aiohttp。请改用：.venv\\Scripts\\python.exe tools\\real_account_readonly.py")
        return 2

    print("本脚本只做只读查询，不会发送任何控制指令，也不会保存密码或登录 token。")
    username = input("卡伦特/机智云 App 的登录账号（手机号或邮箱）: ").strip()
    if not username:
        print("未输入账号，已取消。")
        return 2
    password = getpass.getpass(
        "密码（输入时不显示；App 验证码登录的账号直接回车＝尝试默认密码 123456）: "
    ) or const.DEFAULT_APP_PASSWORD

    # This venv ships an aiodns/pycares pair that is not compatible with each
    # other; use aiohttp's threaded resolver so the probe never imports aiodns.
    tls_context = ssl.create_default_context()
    # api.gizwits.com currently only completes a handshake with legacy TLS 1.2
    # ciphers that the uv-managed Python 3.12 / OpenSSL 3.5 leaves out of its
    # default client list. Keep certificate and hostname verification enabled.
    tls_context.maximum_version = ssl.TLSVersion.TLSv1_2
    tls_context.set_ciphers("DEFAULT:@SECLEVEL=2")
    connector = aiohttp.TCPConnector(
        resolver=aiohttp.ThreadedResolver(), ssl=tls_context
    )
    async with aiohttp.ClientSession(connector=connector) as session:
        client = api.GizwitsClient(session, username, password, region)
        try:
            await client.async_login()
        except api.GizwitsAuthError as err:
            print(f"登录失败：{err}")
            print("请检查账号和密码。App 用验证码登录的账号：账号填手机号，密码直接回车或填 123456（App 内部固定的初始密码）。海外账号可加 --region us 或 --region eu。")
            return 1
        except api.GizwitsError as err:
            print(f"登录请求失败：{err}")
            return 1
        print("登录成功。")

        try:
            devices = await client.async_get_bindings()
        except api.GizwitsError as err:
            print(f"读取绑定列表失败：{err}")
            return 1

        print(f"绑定设备数：{len(devices)}")
        if not devices:
            print("这个账号下没有绑定设备。如果 App 里能看到你家冲奶机，可能 App 用的不是这个机智云账号。")
            return 0

        found_supported = False
        for index, device in enumerate(devices, 1):
            did = str(device.get("did") or "")
            product_key = str(device.get("product_key") or "")
            mac = str(device.get("mac") or "")
            if product_key == const.PRODUCT_KEY:
                found_supported = True
            print(f"\n[{index}] 产品名: {device.get('product_name')!r} | 设备别名: {device.get('dev_alias')!r}")
            print(f"    product_key: {product_key}")
            print(f"    did: …{did[-6:] if len(did) > 6 else did} | MAC: {mac or '（无）'} | 绑定列表 is_online: {device.get('is_online')}")

            try:
                detail = await client.async_get_device(did)
                print(
                    "    详情 is_online: {} | mcu_soft_version: {} | wifi_soft_version: {}".format(
                        detail.get("is_online"),
                        detail.get("mcu_soft_version"),
                        detail.get("wifi_soft_version"),
                    )
                )
            except api.GizwitsError as err:
                print(f"    读取详情失败：{err}")

            try:
                latest = await client.async_get_latest(did)
                attrs = latest.get("attr") if isinstance(latest.get("attr"), dict) else {}
                print(f"    最近上报 updated_at: {_fmt_timestamp(latest.get('updated_at'))}")
                print(f"    attr 字段: {sorted(attrs)}")
                if product_key == const.PRODUCT_KEY and attrs:
                    keys = (
                        "errorCode", "TempLevel", "Brew", "hot", "drain", "yield", "mixed",
                        "tempCheck", "Bottleplace", "boxPlace", "watertank", "mix", "iswater",
                    )
                    print("    " + " ".join(f"{key}={attrs.get(key)}" for key in keys))
            except api.GizwitsError as err:
                print(f"    读取最近数据失败：{err}")

        print()
        if not found_supported:
            print("提示：列表里没有 product_key 为 …6042 的卡伦特冲奶机。如果列表里有你家设备，请把它那行 product_key 发给我，我再判断能不能适配。")
        else:
            print("提示：以上只读结果可用于确认哪一台是家里的机器、它是否在线以及最新数据是否在更新。不要把 MAC 当成密码之类的东西，它只是局域网标识。")
        return 0


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="用自己的机智云账号做只读设备探测（不发送控制指令，不保存凭据）")
    parser.add_argument("--region", choices=("cn", "us", "eu"), default="cn", help="数据中心，默认 cn（中国大陆账号）")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(_run(args.region)))
    except KeyboardInterrupt:
        print("\n已取消。")
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
