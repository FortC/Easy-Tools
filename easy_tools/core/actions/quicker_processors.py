"""对标 Quicker 的高频文本与开发者处理器（纯函数、本机运行、无外部依赖）。"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from urllib.parse import quote, unquote

from .processors import register_processor

_URL_RE = re.compile(r"https?://[^\s<>\"'()\[\]{}，。；！？、]+", re.IGNORECASE)


@register_processor("text.url_encode", "URL 编码", "text",
                    "将中文或特殊字符编码为 URL 安全格式")
def _url_encode(text: str, args: dict) -> str:
    safe = str(args.get("safe", "/:?&=#%"))
    return quote(text or "", safe=safe)


@register_processor("text.url_decode", "URL 解码", "text",
                    "将 %XX 编码还原为可读网址或中文")
def _url_decode(text: str, args: dict) -> str:
    return unquote(text or "")


@register_processor("text.base64_encode", "Base64 编码", "text",
                    "将 UTF-8 文本编码为 Base64 字符串")
def _b64_encode(text: str, args: dict) -> str:
    return base64.b64encode((text or "").encode("utf-8")).decode("ascii")


@register_processor("text.base64_decode", "Base64 解码", "text",
                    "将 Base64 字符串还原为 UTF-8 文本")
def _b64_decode(text: str, args: dict) -> str:
    raw = "".join((text or "").split())
    pad = (-len(raw)) % 4
    data = base64.b64decode(raw + "=" * pad)
    return data.decode("utf-8", errors="replace")


@register_processor("text.json_format", "JSON 美化格式化", "text",
                    "按 2 空格缩进美化 JSON，支持中文不转义",
                    args={"indent": 2, "sort_keys": False})
def _json_format(text: str, args: dict) -> str:
    obj = json.loads((text or "").strip())
    indent = max(0, min(8, int(args.get("indent", 2))))
    sort_keys = bool(args.get("sort_keys", False))
    return json.dumps(obj, ensure_ascii=False, indent=indent, sort_keys=sort_keys)


@register_processor("text.json_minify", "JSON 压缩为单行", "text",
                    "移除 JSON 空白与换行，生成紧凑单行")
def _json_minify(text: str, args: dict) -> str:
    obj = json.loads((text or "").strip())
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


@register_processor("text.hash_summary", "计算 MD5 / SHA-256 摘要", "text",
                    "本机计算文本的 MD5 与 SHA-256 校验值")
def _hash_summary(text: str, args: dict) -> str:
    data = (text or "").encode("utf-8")
    md5 = hashlib.md5(data).hexdigest()
    sha256 = hashlib.sha256(data).hexdigest()
    return f"MD5: {md5}\nSHA-256: {sha256}"


@register_processor("text.sort_lines", "按行排序", "text",
                    "对多行文本按字典序排序，可选倒序与去空行",
                    args={"reverse": False, "drop_empty": True})
def _sort_lines(text: str, args: dict) -> str:
    lines = (text or "").splitlines()
    if bool(args.get("drop_empty", True)):
        lines = [ln for ln in lines if ln.strip()]
    lines.sort(reverse=bool(args.get("reverse", False)))
    return "\n".join(lines)


@register_processor("text.line_numbers", "添加行号", "text",
                    "为每行前添加序号前缀，例如 1. ",
                    args={"start": 1, "sep": ". "})
def _line_numbers(text: str, args: dict) -> str:
    start = int(args.get("start", 1))
    sep = str(args.get("sep", ". "))
    lines = (text or "").splitlines()
    return "\n".join(f"{start + i}{sep}{ln}" for i, ln in enumerate(lines))


@register_processor("text.word_count", "字数与行数统计", "text",
                    "统计字符数、非空字符、中文汉字、英文单词与行数")
def _word_count(text: str, args: dict) -> str:
    s = text or ""
    lines = s.splitlines() if s else []
    non_ws = sum(1 for ch in s if not ch.isspace())
    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
    words = len(re.findall(r"[A-Za-z0-9_]+", s))
    return (
        f"总字符数：{len(s)}\n"
        f"非空白字符：{non_ws}\n"
        f"中文汉字：{cjk}\n"
        f"英文/数字词：{words}\n"
        f"总行数：{len(lines)}"
    )


@register_processor("text.extract_urls", "提取全部网址链接", "text",
                    "从任意文本中提取并去重全部 http/https 链接")
def _extract_urls(text: str, args: dict) -> str:
    seen = []
    seen_set = set()
    for match in _URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(".,;:!?)]}")
        if url and url not in seen_set:
            seen_set.add(url)
            seen.append(url)
    return "\n".join(seen)
