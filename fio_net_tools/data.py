"""ネットとデータを触る基礎体力: HTTP リクエスト・JSON を掘る・host:port の生死・エンコード・CSV を覗く。

外部依存ゼロ（stdlib のみ）。フィオ（自律エージェント）の道具から切り出した物。
"""
from __future__ import annotations
from ._failure import 失敗 as _道具の失敗

import base64
import csv as _csv
import hashlib
import io
import json as _json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from ._registry import register_tool

_UA = "fio-net-tools-mcp (+local agent)"


# ──────────────────────────────────────────────────────────
# 1) http_request — 汎用 HTTP クライアント（API を叩く土台）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="http_request",
    description=(
        "任意の HTTP リクエストを送る汎用クライアント（stdlib urllib）。GET/POST/PUT/"
        "DELETE/PATCH、任意ヘッダ、body（生文字列）または json（dict を JSON 本文化）に対応。"
        "返り値はステータス・最終URL・主要ヘッダ・本文（長い場合は先頭を返し総バイト数を明記）。"
        "REST API や webhook を叩く時の基礎。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "リクエスト先 URL（http/https）。"},
            "method": {"type": "string", "description": "GET/POST/PUT/DELETE/PATCH。省略時 GET。"},
            "headers": {"type": "object", "description": "追加ヘッダの dict。任意。"},
            "body": {"type": "string", "description": "生の本文文字列。任意。"},
            "json": {"type": "object", "description": "JSON 本文にする dict（Content-Type 自動）。任意。"},
            "timeout": {"type": "integer", "description": "秒。省略時 30。"},
            "max_bytes": {"type": "integer", "description": "本文の取得上限バイト。省略時 200000。"},
        },
        "required": ["url"],
    },
)
def http_request(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    body: str = "",
    json: dict | None = None,
    timeout: int = 30,
    max_bytes: int = 200000,
) -> str:
    method = (method or "GET").upper()
    if not (url or "").lower().startswith(("http://", "https://")):
        return f"url は http(s) で始めてください: {url!r}"
    hdrs = {"User-Agent": _UA}
    if headers:
        hdrs.update({str(k): str(v) for k, v in headers.items()})

    data = None
    if json is not None:
        data = _json.dumps(json, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif body:
        data = body.encode("utf-8")

    try:
        timeout = max(1, min(int(timeout), 120))
    except (TypeError, ValueError):
        timeout = 30
    try:
        max_bytes = max(1000, min(int(max_bytes), 2_000_000))
    except (TypeError, ValueError):
        max_bytes = 200000

    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            status = resp.status
            final_url = resp.geturl()
            resp_headers = dict(resp.headers.items())
    except urllib.error.HTTPError as e:  # 4xx/5xx は本文が有用なので拾う
        raw = e.read(max_bytes + 1) if hasattr(e, "read") else b""
        status = e.code
        final_url = url
        resp_headers = dict(e.headers.items()) if e.headers else {}
    except Exception as e:
        return _道具の失敗(f"リクエスト失敗 [{method} {url}]: {type(e).__name__}: {e}")

    ms = int((time.monotonic() - t0) * 1000)
    truncated = len(raw) > max_bytes
    text = raw[:max_bytes].decode("utf-8", errors="replace")
    show_hdrs = {k: resp_headers[k] for k in
                 ("Content-Type", "Content-Length", "Location", "Server")
                 if k in resp_headers}
    out = [
        f"HTTP {status}  {method} {final_url}  ({ms}ms)",
        f"headers: {show_hdrs}",
        "body:" + ("（先頭のみ・全 %d+ バイト）" % max_bytes if truncated else ""),
        text,
    ]
    return "\n".join(out)


# ──────────────────────────────────────────────────────────
# 2) json_query — JSON を path で掘る（jq-lite）
# ──────────────────────────────────────────────────────────
def _dig(obj, path: str):
    """'a.b[0].c' 形式で JSON を辿る。見つからなければ KeyError/IndexError を投げる。"""
    cur = obj
    # a.b[0].c → ['a','b','0','c'] に正規化
    tokens: list[str] = []
    for part in path.split("."):
        while "[" in part:
            head, _, rest = part.partition("[")
            if head:
                tokens.append(head)
            idx, _, part = rest.partition("]")
            tokens.append(idx.strip())
        if part:
            tokens.append(part)
    for tok in tokens:
        if tok == "":
            continue
        if isinstance(cur, list):
            cur = cur[int(tok)]
        elif isinstance(cur, dict):
            cur = cur[tok]
        else:
            raise KeyError(f"{tok!r} の手前が dict/list ではありません")
    return cur


@register_tool(
    name="json_query",
    description=(
        "JSON 文字列から path 指定で値を抜き出す（jq-lite）。path は 'data.items[0].name' の"
        "ようなドット + [索引] 記法。paths に複数渡すと各々を抜く。path 省略時は構造の概要"
        "（トップのキー一覧や配列長）を返す。API レスポンスの必要な一片だけ取り出す用途。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "json_text": {"type": "string", "description": "対象の JSON 文字列。"},
            "path": {"type": "string", "description": "抜き出す path（例: a.b[0].c）。任意。"},
            "paths": {"type": "array", "items": {"type": "string"},
                      "description": "複数 path をまとめて抜く。任意。"},
        },
        "required": ["json_text"],
    },
)
def json_query(json_text: str, path: str = "", paths: list | None = None) -> str:
    try:
        obj = _json.loads(json_text)
    except Exception as e:
        return _道具の失敗(f"JSON パース失敗: {type(e).__name__}: {e}")

    wanted = list(paths or [])
    if path:
        wanted.insert(0, path)

    if not wanted:
        # 概要を返す
        if isinstance(obj, dict):
            return "トップは dict。キー: " + ", ".join(list(obj.keys())[:50])
        if isinstance(obj, list):
            return f"トップは list（長さ {len(obj)}）。先頭要素の型: {type(obj[0]).__name__ if obj else '空'}"
        return f"トップはスカラー: {obj!r}"

    out = []
    for p in wanted:
        try:
            val = _dig(obj, p)
            rendered = _json.dumps(val, ensure_ascii=False, indent=2) if isinstance(val, (dict, list)) else repr(val)
            if len(rendered) > 4000:
                rendered = rendered[:4000] + f"\n…（全 {len(rendered)} 字）"
            out.append(f"{p} = {rendered}")
        except (KeyError, IndexError, ValueError) as e:
            out.append(f"{p} → 取得不可: {type(e).__name__}: {e}")
    return "\n".join(out)


# ──────────────────────────────────────────────────────────
# 3) tcp_check — host:port の生死と遅延（サーバ運用の基礎）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="tcp_check",
    description=(
        "指定した host:port に TCP 接続できるか（＝そのポートで何かが待ち受けているか）を"
        "確かめ、接続できたら往復の遅延をミリ秒で返す。サーバやサービスが上がっているかの"
        "生死確認に使う。Web の応答は http_request。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "host": {"type": "string", "description": "ホスト名または IP。"},
            "port": {"type": "integer", "description": "ポート番号。"},
            "timeout": {"type": "number", "description": "秒。省略時 5。"},
        },
        "required": ["host", "port"],
    },
)
def tcp_check(host: str, port: int, timeout: float = 5.0) -> str:
    try:
        port = int(port)
        timeout = max(0.2, min(float(timeout), 30.0))
    except (TypeError, ValueError):
        return _道具の失敗("port は整数、timeout は数値で指定してください。")
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            ms = (time.monotonic() - t0) * 1000
            return f"OPEN  {host}:{port}  接続成功（{ms:.1f}ms）— 何かが待ち受けています。"
    except socket.timeout:
        return f"TIMEOUT  {host}:{port}  {timeout}s 以内に応答なし（閉/フィルタ/到達不可）。"
    except OSError as e:
        return f"CLOSED  {host}:{port}  接続不可: {e.strerror or e}"


# ──────────────────────────────────────────────────────────
# 4) encode_decode — base64/hex/url/ハッシュ（開発の常備薬）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="encode_decode",
    description=(
        "文字列を base64/hex/URL でエンコード・デコード、または md5/sha1/sha256 の"
        "ハッシュを計算する。op で操作を選ぶ。トークンやハッシュを人手で確かめる時の常備薬。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "対象文字列。"},
            "op": {
                "type": "string",
                "description": ("base64_encode/base64_decode/hex_encode/hex_decode/"
                                "url_encode/url_decode/md5/sha1/sha256 のいずれか。"),
            },
        },
        "required": ["text", "op"],
    },
)
def encode_decode(text: str, op: str) -> str:
    op = (op or "").lower()
    b = text.encode("utf-8")
    try:
        if op == "base64_encode":
            return base64.b64encode(b).decode("ascii")
        if op == "base64_decode":
            return base64.b64decode(text).decode("utf-8", errors="replace")
        if op == "hex_encode":
            return b.hex()
        if op == "hex_decode":
            return bytes.fromhex(text.strip()).decode("utf-8", errors="replace")
        if op == "url_encode":
            return urllib.parse.quote(text)
        if op == "url_decode":
            return urllib.parse.unquote(text)
        if op in ("md5", "sha1", "sha256"):
            return f"{op}: {hashlib.new(op, b).hexdigest()}"
    except Exception as e:
        return _道具の失敗(f"{op} 失敗: {type(e).__name__}: {e}")
    return _道具の失敗(f"未知の op: {op!r}。"
            "base64_encode/base64_decode/hex_encode/hex_decode/url_encode/url_decode/"
            "md5/sha1/sha256 から選んでください。", 種類="入力")


# ──────────────────────────────────────────────────────────
# 5) csv_preview — CSV の構造をつかむ
# ──────────────────────────────────────────────────────────
#: CSV の文字コードを当てる順。**stdlib だけで**（このファイルの掟）。
#: ★ 2026-08-30 実測: `encoding="utf-8", errors="replace"` 決め打ちだったので、
#:   日本語 Windows の Excel が既定で吐く cp932 の CSV が丸ごと U+FFFD へ化けて
#:   いた（`列: ���� | �Z��` / `�R�c���Y | �����s`）。**失敗が「読めた本文」の
#:   顔で返る**ので、読み手には化けたのか元からその文字なのか区別が付かない。
#:   同じファイルを文字コードの判定つきの読み手に渡すと `文字コード: cp932` と判って読める。
#:   当てた符号は出力に載せる（＝「何として読んだか」を言う）。
_CSV符号の候補 = ("utf-8-sig", "cp932", "euc-jp", "utf-16")


def _decode_csv(生: bytes) -> tuple[str, str]:
    """CSV のバイト列を復号し (本文, 使った符号名) を返す。

    どれでも読めなければ最後に utf-8 の置換復号へ倒し、**倒したことを名前で言う**
    （黙って化けさせない）。
    """
    for 符号 in _CSV符号の候補:
        try:
            return 生.decode(符号), 符号
        except (UnicodeDecodeError, LookupError):
            continue
    return 生.decode("utf-8", errors="replace"), "utf-8(置換・判定失敗)"


@register_tool(
    name="csv_preview",
    description=(
        "CSV/TSV ファイルの列名と先頭数行を、区切り文字を自動判定して表で返す。行数・列数の"
        "概要もつく。表計算データの中身を素早く確かめる用途。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "CSV/TSV ファイルの絶対パス。"},
            "max_rows": {"type": "integer", "description": "表示する先頭行数。省略時 10。"},
        },
        "required": ["path"],
    },
)
def csv_preview(path: str, max_rows: int = 10) -> str:
    import os
    if not os.path.exists(path):
        return _道具の失敗(f"ファイルが見つかりません: {path}", 種類="入力")
    try:
        max_rows = max(1, min(int(max_rows), 200))
    except (TypeError, ValueError):
        max_rows = 10
    try:
        with open(path, "rb") as f:
            生 = f.read()
        text, 符号 = _decode_csv(生)
        sample = text[:8192]
        try:
            dialect = _csv.Sniffer().sniff(sample, delimiters=",\t;|")
        except _csv.Error:
            dialect = _csv.excel
        reader = _csv.reader(io.StringIO(text, newline=""), dialect)
        rows = []
        total = 0
        header = None
        for i, row in enumerate(reader):
            total += 1
            if i == 0:
                header = row
            elif len(rows) < max_rows:
                rows.append(row)
    except Exception as e:
        return _道具の失敗(f"読み取り失敗: {type(e).__name__}: {e}")

    if header is None:
        return "空のファイルです。"
    delim = {",": "カンマ", "\t": "タブ", ";": "セミコロン", "|": "パイプ"}.get(
        getattr(dialect, "delimiter", ","), repr(getattr(dialect, "delimiter", ",")))
    out = [f"{total} 行 × {len(header)} 列（区切り: {delim} / 文字コード: {符号}）",
           "列: " + " | ".join(header), "-" * 40]
    for r in rows:
        out.append(" | ".join(r))
    return "\n".join(out)
