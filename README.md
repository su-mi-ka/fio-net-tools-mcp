# fio-net-tools-mcp

ネットとデータを触る小道具を、MCP サーバーとして出します。標準ライブラリだけで動きます（`mcp` を除く）。

Network and data utilities as an MCP server (stdio). Standard library only, apart from the `mcp` package.

自律エージェント「フィオ」の道具から切り出した物です。

| 道具 | すること |
|---|---|
| `ssl_cert_info` | host:port の証明書（発行者・期限・SAN・TLS の版） |
| `dns_lookup` | DNS を引く（A/AAAA は標準ライブラリ、ほかは dig / nslookup があれば） |
| `whois_lookup` | whois（IANA に担当を訊いてから本照会・TCP 43） |
| `url_healthcheck` | 複数 URL の状態と応答時間を並列に |
| `http_request` | 任意の HTTP リクエスト（ヘッダ・本文・JSON） |
| `json_query` | JSON を `a.b[0].c` の形で掘る |
| `tcp_check` | host:port に繋がるかと遅延 |
| `encode_decode` | base64 / hex / URL と md5 / sha1 / sha256 |
| `csv_preview` | CSV / TSV の列と先頭の行 |

- 失敗は `isError: true` で返します。返りの字面ではなく型で失敗を分けています（[fio-typed-failure](https://github.com/su-mi-ka/fio-typed-failure) と同じ物を同梱）。
- `http_request` は外へ書き込む要求（POST など）も送れます。使う側で宛先を確かめてください。
- 相手の持ち物でない機体を探る道具（ポートを掃く等）は入れていません。

## 起動

```
pip install .
fio-net-tools-mcp          # stdio の MCP サーバー
```

MCP クライアントの設定例は `mcp.example.json` にあります。

## テスト

```
pip install -e .[dev]
pytest
```

テストは手元の口（127.0.0.1）だけを叩きます。外のネットには出ません。

## License

MIT
