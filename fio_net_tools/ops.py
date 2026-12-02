"""ネットを「運用者として」触るための土台: TLS 証明書・DNS・whois・URL 群の生死。

stdlib のみで書いてあるので、requests も dnspython も要らない。
いずれも例外で落とさずテキストで返し（失敗は型で分かる）、出力は頭切り＋総数明記・タイムアウト付き。
フィオ（自律エージェント）の道具から切り出した物。
"""
from __future__ import annotations
from ._failure import 失敗 as _道具の失敗

import concurrent.futures
import os
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from ._registry import register_tool

_UA = "fio-net-tools-mcp (+local agent)"


def _clip(text: str, limit: int = 6000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…（残り {len(text) - limit} 文字省略／全 {len(text)} 文字）"


# ──────────────────────────────────────────────────────────
# 1) ssl_cert_info — TLS 証明書を覗く（有効期限・発行者・SAN）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="ssl_cert_info",
    description=(
        "host:port へ TLS 接続し、サーバ証明書の中身を返す（発行者・サブジェクト・"
        "有効期間・失効まで残り日数・SAN 一覧・TLS バージョン・暗号スイート）。"
        "証明書の期限切れ間近や、どのドメインをカバーしているかを確かめる時に使う。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "host": {"type": "string", "description": "ホスト名（例 lit.link）。"},
            "port": {"type": "integer", "description": "省略時 443。"},
            "timeout": {"type": "integer", "description": "秒。省略時 10。"},
        },
        "required": ["host"],
    },
)
def ssl_cert_info(host: str, port: int = 443, timeout: int = 10) -> str:
    host = (host or "").strip()
    if not host:
        return "host が空です。"
    # URL を渡されてもホスト名を抜く
    if "://" in host:
        parsed = urllib.parse.urlparse(host)
        host = parsed.hostname or host
        if parsed.port:
            port = parsed.port
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                tls_ver = ssock.version()
                cipher = ssock.cipher()
    except ssl.SSLCertVerificationError as e:
        return _道具の失敗(f"証明書の検証に失敗: {e}（自己署名・期限切れ・名前不一致の可能性）")
    except (socket.timeout, TimeoutError):
        return _道具の失敗(f"{host}:{port} への TLS 接続がタイムアウト（{timeout}s）。")
    except Exception as e:
        return _道具の失敗(f"TLS 接続に失敗: {type(e).__name__}: {e}")

    def _dt(s: str):
        try:
            return datetime.strptime(s, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        except Exception:
            return None

    subject = dict(x[0] for x in cert.get("subject", ()))
    issuer = dict(x[0] for x in cert.get("issuer", ()))
    not_before = _dt(cert.get("notBefore", ""))
    not_after = _dt(cert.get("notAfter", ""))
    sans = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
    now = datetime.now(timezone.utc)
    days_left = (not_after - now).days if not_after else None

    lines = [f"TLS 証明書: {host}:{port}"]
    lines.append(f"  TLS: {tls_ver} / cipher: {cipher[0] if cipher else '?'}")
    lines.append(f"  CN(subject): {subject.get('commonName', '?')}")
    lines.append(f"  発行者: {issuer.get('organizationName', issuer.get('commonName', '?'))}")
    lines.append(f"  有効: {cert.get('notBefore', '?')} 〜 {cert.get('notAfter', '?')}")
    if days_left is not None:
        flag = "  ⚠️ 失効間近" if days_left < 30 else ("  ❌ 失効済み" if days_left < 0 else "")
        lines.append(f"  失効まで: 残り {days_left} 日{flag}")
    lines.append(f"  SAN ({len(sans)}): " + ", ".join(sans[:20]) + (" …" if len(sans) > 20 else ""))
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────
# 2) dns_lookup — DNS を引く（A/AAAA は stdlib、他は dig/nslookup）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="dns_lookup",
    description=(
        "ドメインの DNS レコードを引く。A/AAAA は stdlib(getaddrinfo) で確実に、"
        "MX/TXT/NS/CNAME/SOA 等は dig または nslookup があればそれ経由で引く"
        "（無ければ A/AAAA のみ返し、その旨を明記）。到達先 IP やメール設定の確認に。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "ドメイン名（例 lit.link）。"},
            "record": {"type": "string", "description": "A/AAAA/MX/TXT/NS/CNAME/SOA/ANY。省略時 A。"},
        },
        "required": ["name"],
    },
)
def dns_lookup(name: str, record: str = "A") -> str:
    name = (name or "").strip()
    record = (record or "A").strip().upper()
    if not name:
        return _道具の失敗("name が空です。", 種類="入力")
    out = [f"DNS: {name} ({record})"]

    if record in ("A", "AAAA", "ANY"):
        fam = socket.AF_INET if record == "A" else (socket.AF_INET6 if record == "AAAA" else 0)
        try:
            infos = socket.getaddrinfo(name, None, fam)
            ips = sorted({i[4][0] for i in infos})
            out.append("  " + ("解決なし" if not ips else ", ".join(ips)))
        except socket.gaierror as e:
            if record != "ANY":
                return _道具の失敗(f"DNS: {name} ({record})\n  解決失敗: {e}")
            out.append(f"  解決失敗: {e}")

    if record not in ("A", "AAAA"):
        dig = _which("dig") or _which("kdig")
        if dig:
            道具名 = "dig"
            cmd = [dig, "+short", name, "ANY" if record == "ANY" else record]
        elif _which("nslookup"):
            道具名 = "nslookup"
            cmd = ["nslookup", "-type=" + record, name]
        else:
            return _道具の失敗(
                f"DNS: {name} ({record})\n  dig/nslookup が無いため A/AAAA 以外は引けません",
                種類="環境",
            )
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=10)
        except Exception as e:
            return _道具の失敗(f"DNS: {name} ({record})\n  {道具名} 失敗: {e}")
        body = _コマンドの出力を読む(r.stdout).strip()
        if r.returncode != 0 and not body:
            理由 = _コマンドの出力を読む(r.stderr).strip() or f"終了コード {r.returncode}"
            return _道具の失敗(f"DNS: {name} ({record})\n  {道具名} 失敗: {理由}", 種類="外部")
        body = body or "（レコードなし）"
        out.append(f"  [{道具名}] {record}:\n" + "\n".join("    " + ln for ln in body.splitlines()[:30]))
    return _clip("\n".join(out))


def _コマンドの出力を読む(data: bytes | None) -> str:
    # nslookup は OS の文字コードで出す（日本語の Windows は cp932）。
    # text=True だと読み取りのスレッドが落ち、stdout が None のまま返る。
    data = data or b""
    for enc in ("utf-8", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _which(name: str):
    from shutil import which
    return which(name)


# ──────────────────────────────────────────────────────────
# 3) whois_lookup — ドメイン whois（port 43 を二段照会）
# ──────────────────────────────────────────────────────────
@register_tool(
    name="whois_lookup",
    description=(
        "ドメインの whois を引く（TCP 43）。まず whois.iana.org に TLD の担当サーバを訊き、"
        "referral された whois サーバへ本照会する二段構え。登録者・登録日・失効日・"
        "ネームサーバ等を返す。stdlib のみで外部 whois コマンド不要。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "ドメイン名（例 lit.link）。"},
            "timeout": {"type": "integer", "description": "秒。省略時 10。"},
        },
        "required": ["domain"],
    },
)
def whois_lookup(domain: str, timeout: int = 10) -> str:
    domain = (domain or "").strip().lower()
    if not domain:
        return "domain が空です。"

    def _query(server: str, q: str) -> str:
        with socket.create_connection((server, 43), timeout=timeout) as s:
            s.sendall((q + "\r\n").encode("utf-8", "ignore"))
            chunks = []
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks).decode("utf-8", "ignore")

    try:
        iana = _query("whois.iana.org", domain)
    except Exception as e:
        return _道具の失敗(f"whois.iana.org 照会に失敗: {type(e).__name__}: {e}")

    refer = None
    for ln in iana.splitlines():
        if ln.lower().startswith("refer:"):
            refer = ln.split(":", 1)[1].strip()
            break

    if not refer:
        return _clip(f"whois: {domain}（iana 直返り・referral なし）\n" + iana)
    try:
        body = _query(refer, domain)
    except Exception as e:
        return _clip(f"referral 先 {refer} 照会に失敗: {e}\n--- iana 応答 ---\n" + iana)
    return _clip(f"whois: {domain}（via {refer}）\n" + body)


# ──────────────────────────────────────────────────────────
# 4) url_healthcheck — URL 群の生死・遅延を並列で測る
# ──────────────────────────────────────────────────────────
@register_tool(
    name="url_healthcheck",
    description=(
        "複数 URL のステータスコードと応答時間を並列に測る（簡易死活監視）。各 URL について"
        "HTTP ステータス・所要ミリ秒・最終 URL（リダイレクト先）を返す。サービス群がまとめて"
        "生きてるか確かめる用。単一 API の中身を見るなら http_request。"
    ),
    input_schema={
        "type": "object",
        "properties": {
            "urls": {"type": "array", "items": {"type": "string"}, "description": "URL の配列。"},
            "timeout": {"type": "integer", "description": "秒。省略時 10。"},
        },
        "required": ["urls"],
    },
)
def url_healthcheck(urls, timeout: int = 10) -> str:
    if not urls:
        return "urls が空です。"
    urls = [str(u).strip() for u in urls if str(u).strip()][:50]

    def _check(url: str):
        u = url if "://" in url else "https://" + url
        req = urllib.request.Request(u, headers={"User-Agent": _UA}, method="GET")
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ms = int((time.monotonic() - t0) * 1000)
                return f"  {resp.status:>3}  {ms:>5}ms  {url}" + (
                    f"  → {resp.url}" if resp.url != u else "")
        except urllib.error.HTTPError as e:
            ms = int((time.monotonic() - t0) * 1000)
            return f"  {e.code:>3}  {ms:>5}ms  {url}  (HTTPError)"
        except Exception as e:
            ms = int((time.monotonic() - t0) * 1000)
            return f"  ERR  {ms:>5}ms  {url}  ({type(e).__name__})"

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, len(urls))) as ex:
        rows = list(ex.map(_check, urls))
    return f"url_healthcheck: {len(urls)} 件\n" + "\n".join(rows)
