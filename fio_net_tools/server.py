"""MCP サーバー（stdio）。登録された道具を、入力スキーマのまま出す。

失敗の返り（typed failure の `失敗`）は `isError=True` で返す。字面では分けない。
"""
from __future__ import annotations

import asyncio
import inspect

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import _registry
from ._failure import 失敗か
from . import data, ops  # noqa: F401  道具を登録する

server = Server("fio-net-tools")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [types.Tool(name=n, description=d, inputSchema=s) for n, (d, s, _f) in _registry.TOOLS.items()]


def _引数を絞る(func, arguments: dict) -> dict:
    """関数が受けない鍵を落とす（スキーマの外の鍵で TypeError にしない）。"""
    sig = inspect.signature(func)
    if any(p.kind is p.VAR_KEYWORD for p in sig.parameters.values()):
        return dict(arguments)
    return {k: v for k, v in arguments.items() if k in sig.parameters}


async def 呼ぶ(name: str, arguments: dict | None):
    if name not in _registry.TOOLS:
        raise ValueError(f"知らない道具: {name}")
    _d, _s, func = _registry.TOOLS[name]
    kwargs = _引数を絞る(func, arguments or {})
    if inspect.iscoroutinefunction(func):
        return await func(**kwargs)
    return await asyncio.to_thread(func, **kwargs)


@server.call_tool()
async def call_tool(name: str, arguments: dict | None) -> types.CallToolResult:
    r = await 呼ぶ(name, arguments)
    return types.CallToolResult(content=[types.TextContent(type="text", text=str(r))], isError=失敗か(r))


async def _run() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
