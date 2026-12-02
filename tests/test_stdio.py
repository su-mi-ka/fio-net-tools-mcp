# -*- coding: utf-8 -*-
"""本物の MCP クライアントで stdio のサーバーを起こし、道具の一覧と一回の呼び出しを通す。"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def test_stdioで一覧と呼び出しが通る():
    async def run():
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
        params = StdioServerParameters(command=sys.executable, args=["-X", "utf8", "-m", "fio_net_tools"], env=env, cwd=str(ROOT))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = sorted(t.name for t in (await s.list_tools()).tools)
                res = await s.call_tool("encode_decode", {"text": "abc", "op": "sha256"})
                return names, res
    names, res = asyncio.run(asyncio.wait_for(run(), 60))
    assert names == sorted(['ssl_cert_info', 'dns_lookup', 'whois_lookup', 'url_healthcheck', 'http_request', 'json_query', 'tcp_check', 'encode_decode', 'csv_preview'])
    assert res.isError is False
    assert 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad' in res.content[0].text
