"""道具の返りを「成功」と「失敗」に型で分ける（2026-10-29）。

★ 出どころ: 教わったプログラミングのノート（04 回）。
  「例外を捕まえて文字列で返すと、上位は『受け取れた』を『成功した』と記録する」。
  フィオの道具は ``except Exception as e: return f"... 失敗: {e}"`` の形が二百か所を超え、
  失敗が成功と同じ str の形で上がっていた。上位（結果を記録する側・突き合わせる側）は本文の字面から
  失敗を推測するしかなく、推測は報告より鋭くなれない。

★ 形: ``失敗`` は **str の子**。今まで str を受けていた所（連結・スライス・ログ・
  記憶への沈殿）は一文字も変わらずに通る。変わるのは、上位が ``isinstance(返り, 失敗)``
  で**字面を読まずに**失敗と分かるようになることだけ。

★ 種類（同じノートの 07 回「応答がない」と「実行されなかった」は別の情報）:
  - ``環境``     … この機体に部品が無い（モジュール・実行ファイル・OS の機能）
  - ``入力``     … 渡した引数が読めない・形が違う。直して呼び直せば通りうる
  - ``外部``     … 相手（ネット・別プロセス・API）に届かない・断られた
  - ``時間切れ`` … 返事が来なかった。**実行されなかったとは限らない**（二度やると困る操作に注意）
  - ``内部``     … それ以外（道具自身の不具合の可能性）
  - ``中身``     … 読めた形で返ったが本文が無い・化けている（画像だけの PDF 等）
  - ``中断``     … 途中で止められた。どこまで効いたかは分からない

  種類は、捕まえた例外の型から決める。``失敗(...)`` を except の中で作れば、
  例外を渡さなくても ``sys.exc_info()`` から拾う。

⚠ 型は文字列の加工で落ちる（``失敗 + "…"`` は素の str）。判定は道具が返った直後に一度だけ行う。
"""
from __future__ import annotations

import asyncio
import subprocess
import sys

__all__ = ["失敗", "失敗か", "種類を決める", "添え書き"]

種類の一覧 = ("環境", "入力", "外部", "時間切れ", "内部", "中身", "中断")
# 中身（2026-10-31）… 読めた形で返ったが本文が無い・化けている（画像だけのPDF等）。読み方を変える
# 中断（2026-11-06）… 途中で止められた。どこまで効いたかは分からない

_時間切れの型: tuple[type, ...] = (TimeoutError, asyncio.TimeoutError, subprocess.TimeoutExpired)
_環境の型: tuple[type, ...] = (ImportError, NotImplementedError)
_入力の型: tuple[type, ...] = (ValueError, TypeError, KeyError, IndexError, LookupError)


def _名で判る(e: BaseException) -> str | None:
    """httpx 等を import せずに型名で分ける（道具ごとに依存が違うので）。"""
    名 = {c.__name__ for c in type(e).__mro__}
    if 名 & {"TimeoutException", "ReadTimeout", "ConnectTimeout", "Timeout"}:
        return "時間切れ"
    if 名 & {"HTTPStatusError", "HTTPError", "RequestError", "ConnectError",
            "ConnectionError", "URLError", "SSLError", "ClientError", "TransportError"}:
        return "外部"
    if 名 & {"PatternError", "error", "ParseError", "ExpatError"}:   # re.error・xml の解析
        return "入力"
    # 2026-10-30 ブラウザ(playwright)は型名が素の Error で、相手側の失敗を net::ERR_ の文で言う
    # （SSL・名前解決・接続拒否）。内部へ落とすと「同じ呼び方を繰り返さない」と誤って札が付く。
    if "net::ERR_" in str(e):
        return "外部"
    return None


def 種類を決める(e: BaseException | None) -> str:
    if e is None:
        return "内部"
    if isinstance(e, _時間切れの型):
        return "時間切れ"
    by_name = _名で判る(e)
    if by_name:
        return by_name
    if isinstance(e, _環境の型):
        return "環境"
    if isinstance(e, FileNotFoundError):
        # 実行ファイルが無い（WinError 2 を伴う subprocess）なら環境、それ以外は入力（道の誤り）
        return "環境" if getattr(e, "winerror", None) in (2, 3, 193) and not getattr(e, "filename", None) else "入力"
    if isinstance(e, PermissionError):
        return "外部"
    if isinstance(e, (ConnectionError, OSError)):
        return "外部"
    if isinstance(e, _入力の型):
        return "入力"
    return "内部"


class 失敗(str):
    """失敗の返り。str としてはそのまま本文、属性で種類と元の例外を持つ。"""

    種類: str
    例外型: str

    def __new__(cls, 本文: object = "", *, 例外: BaseException | None = None,
                種類: str | None = None) -> "失敗":
        self = super().__new__(cls, str(本文))
        if 例外 is None:
            例外 = sys.exc_info()[1]          # except の中で作られた時は捕まえた例外を拾う
        if 種類 is not None and 種類 not in 種類の一覧:
            種類 = "内部"
        self.種類 = 種類 or 種類を決める(例外)
        self.例外型 = type(例外).__name__ if 例外 is not None else ""
        return self

    def __repr__(self) -> str:   # ログで型が見えるように
        return f"失敗[{self.種類}]({str.__repr__(self)})"

    def __reduce__(self):        # pickle / copy で型と種類を保つ
        return (_戻す, (str(self), self.種類, self.例外型))


def _戻す(本文: str, 種類: str, 例外型: str) -> 失敗:
    v = 失敗(本文, 種類=種類)
    v.例外型 = 例外型
    return v


def 失敗か(v: object) -> bool:
    """型で失敗か。★ 名前と __module__ で見る（2026-10-31）——このモジュールを reload すると
    失敗の型が作り直され、前の代の型で作られた返り（他の道具が握っている型）が isinstance から外れる。"""
    return any(c.__name__ == "失敗" and c.__module__ == __name__ for c in type(v).__mro__)


def 添え書き(v: object) -> str:
    """器へ渡す返りの末尾に足す一行。種類ごとに次の一手を変える。失敗でなければ空。"""
    if not 失敗か(v):
        return ""
    if v.種類 == "時間切れ":
        return ("〔失敗・時間切れ〕返事が来なかっただけで、実行されなかったとは限らない。"
                "書く・送る・押す操作なら、やり直す前に結果を見て確かめる。")
    if v.種類 == "環境":
        return ("〔失敗・環境〕この機体に部品が無い。同じ引数で呼び直しても通らない。"
                "代わりが要るなら、この機体に合う別の道具を使う。")
    if v.種類 == "入力":
        return "〔失敗・入力〕引数が合っていない。直して呼び直せば通りうる。"
    if v.種類 == "外部":
        return "〔失敗・外部〕相手に届かないか断られた。相手の側が起きているかを先に見る。"
    if v.種類 == "中断":
        return ("〔失敗・中断〕途中で止められた。どこまで効いたかは分からない。"
                "書く・送る・押す操作なら、やり直す前に結果を見て確かめる。")
    if v.種類 == "中身":
        return ("〔失敗・中身〕ファイルは開けたが本文が無いか化けている。同じ道具で読み直さず、"
                "読み方を変える（OCR・別のエンジン・絵として見る）。")
    return "〔失敗・内部〕道具の中で落ちた。同じ呼び方を繰り返さない。"
