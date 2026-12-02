# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import http.server
import json
import socket
import threading

import pytest

from fio_net_tools import server
from fio_net_tools._registry import TOOLS

NAMES = {"ssl_cert_info", "dns_lookup", "whois_lookup", "url_healthcheck",
         "http_request", "json_query", "tcp_check", "encode_decode", "csv_preview"}


def _call(name, args):
    return asyncio.run(server.call_tool(name, args))


def test_道具が九つ登録される():
    assert set(TOOLS) == NAMES
    assert {t.name for t in asyncio.run(server.list_tools())} == NAMES


@pytest.fixture
def http_srv():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"ok": True, "path": self.path}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_http_requestで手元の口を叩く(http_srv):
    r = _call("http_request", {"url": http_srv + "/a"})
    assert r.isError is False and '"ok": true' in r.content[0].text and "200" in r.content[0].text


def test_url_healthcheck(http_srv):
    r = _call("url_healthcheck", {"urls": [http_srv + "/x"]})
    assert r.isError is False and "200" in r.content[0].text


def test_tcp_checkは開いている口と閉じた口を分ける():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    try:
        r = _call("tcp_check", {"host": "127.0.0.1", "port": port})
        assert r.isError is False and str(port) in r.content[0].text
    finally:
        s.close()
    t = socket.socket()
    t.bind(("127.0.0.1", 0))
    closed = t.getsockname()[1]
    t.close()
    r = _call("tcp_check", {"host": "127.0.0.1", "port": closed, "timeout": 1})
    assert r.content[0].text


def test_json_query():
    r = _call("json_query", {"json_text": '{"a": {"b": [10, 20]}}', "path": "a.b[1]"})
    assert r.isError is False and "20" in r.content[0].text


def test_encode_decodeの往復():
    r = _call("encode_decode", {"text": "フィオ", "op": "base64_encode"})
    enc = r.content[0].text.strip().splitlines()[-1].strip()
    r2 = _call("encode_decode", {"text": enc, "op": "base64_decode"})
    assert "フィオ" in r2.content[0].text


def test_csv_preview(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("名前,数\nりんご,3\nみかん,5\n", encoding="utf-8")
    r = _call("csv_preview", {"path": str(p)})
    assert r.isError is False and "りんご" in r.content[0].text


def test_スキーマの外の鍵は落とす():
    r = _call("json_query", {"json_text": '{"a": 1}', "path": "a", "知らない鍵": 1})
    assert r.isError is False and "1" in r.content[0].text


def test_失敗はisErrorで返る():
    assert _call("json_query", {"json_text": "{壊", "path": "a"}).isError is True
    r = _call("encode_decode", {"text": "x", "op": "何か"})
    assert r.isError is True and "未知の op" in r.content[0].text


def test_localhostのDNS():
    r = _call("dns_lookup", {"name": "localhost", "record": "A"})
    assert r.content[0].text
