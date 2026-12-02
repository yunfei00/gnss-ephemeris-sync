"""Independent proxy sources; never modify machine settings."""
import os
import sys
from urllib.parse import urlsplit
from urllib.request import getproxies_environment, proxy_bypass_environment

def system_proxies():
    if sys.platform != "win32":
        return {}
    from urllib.request import getproxies_registry
    return getproxies_registry()

def normalize(value):
    value = value.strip()
    if not value:
        return ""
    value = value if "://" in value else "http://" + value
    p = urlsplit(value)
    if p.scheme not in ("http", "https") or not p.hostname or not p.port or p.username or p.password or p.path not in ("", "/") or p.query or p.fragment:
        raise ValueError("代理地址必须为 HTTP(S) 主机:端口，不得包含凭据")
    return value

def candidates(settings, url):
    mode = settings.proxy_mode
    if mode not in ("auto", "custom", "system", "env", "direct"):
        raise ValueError("未知代理模式")
    if mode in ("auto", "custom") and settings.proxy_url:
        p = normalize(settings.proxy_url)
        yield "custom", {"http": p, "https": p}
    if mode in ("auto", "system") and sys.platform == "win32":
        yield "system", system_proxies()
    if mode in ("auto", "env"):
        p = getproxies_environment()
        if p and not proxy_bypass_environment(urlsplit(url).hostname, p):
            yield "env", {k:v for k,v in p.items() if k in ("http","https","all")}
    if mode == "direct" or (mode == "auto" and settings.allow_direct):
        yield "direct", {}
