"""道具の登録口（フィオの register_tool と同じ書き方を受ける薄い写し）。

名前・説明・入力スキーマ・関数だけを持つ。フィオの索引用のメタ（分類・別名など）は受けて捨てる。
"""
from __future__ import annotations

TOOLS: dict[str, tuple[str, dict, object]] = {}


def register_tool(*, name: str, description: str, input_schema: dict, **_meta):
    def deco(func):
        if name in TOOLS:
            raise ValueError(f"同じ名前の道具が二つ: {name}")
        TOOLS[name] = (description, input_schema, func)
        return func
    return deco
