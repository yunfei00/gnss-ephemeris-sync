"""Windows native HTTP transport for integrated proxy authentication."""
import requests
from urllib.parse import urlsplit

def request(method, url, proxy, timeout, auth="auto", username="", password=""):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        req = win32com.client.Dispatch("WinHttp.WinHttpRequest.5.1")
        req.Open(method, url, False)
        connect, read = timeout if isinstance(timeout, tuple) else (timeout, timeout)
        req.SetTimeouts(int(connect*1000), int(connect*1000), int(read*1000), int(read*1000))
        # Option(6) is EnableRedirects; use indexed property setter.
        req._oleobj_.Invoke(6, 0, 4, 0, 6, False)
        req.SetProxy(2, proxy)
        req.SetAutoLogonPolicy(0 if auth in ("auto", "ntlm") else 2)
        if auth == "basic" and username:
            req.SetCredentials(username, password, 1)
        req.Send()
        response = requests.Response()
        response.status_code = int(req.Status)
        response.url = url
        response.reason = str(req.StatusText)
        for line in req.GetAllResponseHeaders().splitlines():
            if ":" in line:
                k,v = line.split(":",1)
                response.headers[k.strip()] = v.strip()
        response._content = bytes(req.ResponseBody) if method != "HEAD" else b""
        response._content_consumed = True
        return response
    finally:
        pythoncom.CoUninitialize()
