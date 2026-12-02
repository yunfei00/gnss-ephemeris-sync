from urllib.parse import urlsplit, urljoin

import requests
import threading
import truststore
import ssl
import sys
from app.proxy import candidates
from requests.adapters import HTTPAdapter

class SystemCAAdapter(HTTPAdapter):
    def __init__(self):
        self.context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        kwargs['ssl_context'] = self.context
        return super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy, **kwargs):
        kwargs['ssl_context'] = self.context
        return super().proxy_manager_for(proxy, **kwargs)



def origin(url):
    p = urlsplit(url)
    return (p.scheme.lower(), p.hostname, p.port or (443 if p.scheme == "https" else 80))


class TLSClient:
    def __init__(self, base_url="", verify=True, settings=None, log=print):
        self.settings = settings
        self.log = log
        self.selected = None
        self.base_url = base_url
        self.verify = verify
        self._local = threading.local()
        self._sessions = []
        self._lock = threading.Lock()

    def _session(self):
        if not hasattr(self._local, 'session'):
            self._local.session = requests.Session()
            if self.settings is not None:
                self._local.session.trust_env = False
            if self.verify is True:
                self._local.session.mount('https://', SystemCAAdapter())
            with self._lock:
                self._sessions.append(self._local.session)
        return self._local.session

    def close(self):
        for session in self._sessions:
            session.close()
        self._sessions.clear()

    def request(self, method, url, **kwargs):
        for _ in range(31):
            same = bool(self.base_url) and origin(url) == origin(self.base_url)
            if self.verify is not True and not same:
                raise requests.exceptions.SSLError("自定义 SSL 策略禁止跨服务器或协议访问")
            response = self._route(method, url, **kwargs)
            if not response.is_redirect:
                return response
            target = urljoin(url, response.headers["Location"])
            response.close()
            url = target
        raise requests.exceptions.TooManyRedirects("重定向次数过多")

    def _route(self, method, url, **kwargs):
        if self.settings is None:
            return self._session().request(method, url, verify=self.verify, allow_redirects=False, **kwargs)
        options = list(candidates(self.settings, url))
        if self.selected in options:
            options.remove(self.selected)
            options.insert(0, self.selected)
        failures = []
        for source, proxies in options:
            proxy = proxies.get(urlsplit(url).scheme) or proxies.get("all")
            if source != "direct" and not proxy:
                continue
            try:
                auth = self.settings.proxy_auth
                if proxy and sys.platform == "win32" and self.verify is True and auth in ("auto", "ntlm") and source != "env":
                    from app.winhttp import request
                    response = request(method, url, urlsplit(proxy).netloc, kwargs.get("timeout", (8,30)), auth)
                else:
                    if auth == "ntlm" and proxy:
                        raise RuntimeError("NTLM requires Windows native transport and system CA")
                    if auth == "basic" and source == "custom":
                        import keyring
                        from urllib.parse import quote
                        user = self.settings.proxy_user
                        password = keyring.get_password("gnss-ephemeris-sync:"+proxy, user)
                        if password is None:
                            raise RuntimeError("Proxy credential missing")
                        p = urlsplit(proxy)
                        proxy = f"{p.scheme}://{quote(user,safe='')}:{quote(password,safe='')}@{p.netloc}"
                    response = self._session().request(method, url, proxies={"http":proxy,"https":proxy} if proxy else {}, verify=self.verify, allow_redirects=False, **kwargs)
                if response.status_code == 407:
                    response.close()
                    raise RuntimeError("407 proxy authentication required")
                self.selected = (source, proxies)
                self.log("网络连接: "+source)
                return response
            except requests.exceptions.SSLError:
                raise
            except Exception as exc:
                failures.append(source+": "+type(exc).__name__)
                self.log("代理连接失败: "+failures[-1])
        raise RuntimeError("无可用代理: "+", ".join(failures))
