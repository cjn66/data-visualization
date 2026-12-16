"""仅在本机提供高德地图页面，代 JS API 给指定的地图请求附加安全密钥。"""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
import tomllib
from urllib.parse import parse_qsl, urlsplit

import requests


MAP_PAGE = Path(__file__).with_name("amap_map.html")
UPSTREAM = "https://restapi.amap.com"
ALLOWED_PATH = re.compile(
    r"/v3/log/init|/v[35]/(?:place/(?:text|around|detail)|direction/(?:walking|driving)|assistant/coordinate/convert)"
)


def load_credentials(root):
    """从同一来源成对读取配置。未配置时仍可使用本地功能。"""
    names = ("AMAP_JS_KEY", "AMAP_SECURITY_JS_CODE")
    config = os.environ
    if not any(os.environ.get(name) for name in names):
        try:
            config = tomllib.loads((root / ".streamlit" / "secrets.toml").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return None
    values = tuple(str(config.get(name, "")).strip() for name in names)
    if all(re.fullmatch(r"[0-9a-fA-F]{32}", value) for value in values):
        return values
    return None


class MapHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # JS API 会把 Web 端 Key 放在查询参数中，关闭默认的完整 URL 日志。
        pass

    def reply(self, status, data=b"", content_type="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, OSError):
            pass

    def do_GET(self):
        self.handle_map()

    def do_POST(self):
        self.handle_map()

    def handle_map(self):
        service = self.server
        if self.headers.get("Host") != service.host:
            return self.reply(403)
        parts = urlsplit(self.path)
        if parts.path == service.prefix + "/map" and self.command == "GET":
            html = MAP_PAGE.read_text(encoding="utf-8").replace("__AMAP_JS_KEY__", service.web_key)
            return self.reply(200, html.encode("utf-8"), "text/html; charset=utf-8")
        api_prefix = service.prefix + "/_AMapService"
        endpoint = parts.path.removeprefix(api_prefix)
        if not parts.path.startswith(api_prefix) or not ALLOWED_PATH.fullmatch(endpoint):
            return self.reply(404)
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return self.reply(403)
        size = self.headers.get("Content-Length", "0")
        if not size.isdecimal() or int(size) > 65536:
            return self.reply(400)
        body = self.rfile.read(int(size)) if self.command == "POST" else b""
        params = parse_qsl(parts.query, keep_blank_values=True)
        params.extend(parse_qsl(body.decode("utf-8", errors="replace"), keep_blank_values=True))
        keys = [value for name, value in params if name.lower() == "key"]
        # 高德坐标转换插件会在同一条请求中两次提供应用 Key。
        if set(keys) != {service.web_key} or any(name.lower() == "jscode" for name, _ in params):
            return self.reply(403)
        try:
            result = requests.request(
                self.command, UPSTREAM + endpoint + "?" + parts.query,
                params={"jscode": service.security_code}, data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": f"http://{service.host}/"},
                allow_redirects=False, timeout=(6, 15),
            )
        except requests.RequestException:
            return self.reply(502)
        if result.status_code != 200 or service.security_code.encode() in result.content:
            return self.reply(502)
        return self.reply(200, result.content, result.headers.get("Content-Type", "application/json"))


class MapService(ThreadingHTTPServer):
    def __init__(self, credentials):
        self.web_key, self.security_code = credentials
        self.prefix = "/" + secrets.token_urlsafe(24)
        super().__init__(("127.0.0.1", 0), MapHandler)
        self.host = f"127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, name="amap-local", daemon=True).start()

    def close(self):
        self.shutdown()
        self.server_close()

    def map_url(self, stops):
        params = [{"name": place.name, "point": place.coordinate} for place in stops]
        encoded = base64.urlsafe_b64encode(json.dumps(params, ensure_ascii=False).encode()).decode()
        return f"http://{self.host}{self.prefix}/map#{encoded}"
