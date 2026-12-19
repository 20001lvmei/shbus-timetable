# -*- coding: utf-8 -*-
"""
MaaS 中转（给 GitHub Actions 跑）
=================================
这台主机连 api.shmaas.net 的 TLS 被掐断，但 GitHub Actions runner 能出网。
所以让 runner 起一个极小的 HTTP 中转 + cloudflared 隧道，把地址写进站点的 cache/relay_url.txt。

    POST /<maas路径>   ->  转发到 https://api.shmaas.net/<maas路径>（保留 JSON body 和 X-Saic-CityCode）
    GET  /health       ->  ok

只依赖 Python 标准库。可选环境变量 RELAY_KEY：设置后要求请求头 X-Relay-Key 匹配（默认不设）。
"""
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://api.shmaas.net"
PORT = int(os.environ.get("RELAY_PORT", "8787"))
KEY = os.environ.get("RELAY_KEY", "").strip()
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0].rstrip("/") == "/health":
            self._send(200, "ok", "text/plain; charset=utf-8")
        else:
            self._send(404, '{"ok":false,"error":"not found"}')

    def do_POST(self):
        if KEY and self.headers.get("X-Relay-Key", "") != KEY:
            self._send(403, '{"ok":false,"error":"forbidden"}')
            return
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(n) if n > 0 else b"{}"
            path = self.path.split("?")[0].rstrip("/")
            req = urllib.request.Request(
                UPSTREAM + path,
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-Saic-CityCode": self.headers.get("X-Saic-CityCode", "310100"),
                    "User-Agent": UA,
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as r:
                self._send(r.status, r.read())
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
            except Exception:
                raw = b"{}"
            self._send(e.code, raw or b"{}")
        except Exception as e:  # noqa: BLE001
            self._send(502, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("relay on :%d  key=%s" % (PORT, "on" if KEY else "off"), flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
