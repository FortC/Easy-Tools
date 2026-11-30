"""模糊搜索（含中文拼音首字母）与内联安全数学计算器（纯 Python，无第三方依赖）。"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Optional

# GB2312 一级常用汉字拼音首字母边界表（按 GBK 编码区位升序排列）。
# 覆盖 3,755 个一级常用汉字，零外部依赖，适合在动作面板中即时响应拼音首字母检索。
_GBK_INITIAL_BOUNDS = (
    (0xB0A1, "a"), (0xB0C5, "b"), (0xB2C1, "c"), (0xB4EE, "d"),
    (0xB6EA, "e"), (0xB7A2, "f"), (0xB8C1, "g"), (0xB9FE, "h"),
    (0xBBF7, "j"), (0xBFA6, "k"), (0xC0AC, "l"), (0xC2E8, "m"),
    (0xC4C3, "n"), (0xC5B6, "o"), (0xC5BE, "p"), (0xC6DA, "q"),
    (0xC8BB, "r"), (0xC8F6, "s"), (0xCBFA, "t"), (0xCDDA, "w"),
    (0xCEF4, "x"), (0xD1B9, "y"), (0xD4D1, "z"),
)

# 补充常用但落在二级字表或多音常见字首字母
_EXTRA_INITIALS = {
    "黏": "n", "嗯": "n", "喔": "o", "啰": "l", "撸": "l",
    "炫": "x", "酷": "k", "键": "j", "截": "j", "贴": "t",
    "图": "t", "筛": "s", "转": "z", "置": "z", "顶": "d",
    "窗": "c", "搜": "s", "译": "y", "码": "m", "格": "g",
    "式": "s", "剪": "j", "历": "l", "史": "s", "隐": "y",
    "私": "s", "更": "g", "新": "x", "灰": "h", "度": "d",
}


def char_pinyin_initial(ch: str) -> str:
    """返回单个字符的拼音首字母（ASCII 字母/数字保留小写，中文取首字母）。"""
    if not ch:
        return ""
    if ch in _EXTRA_INITIALS:
        return _EXTRA_INITIALS[ch]
    if ch.isascii():
        return ch.lower() if ch.isalnum() else ""
    try:
        raw = ch.encode("gbk")
    except UnicodeEncodeError:
        return ""
    if len(raw) != 2:
        return ""
    code = (raw[0] << 8) | raw[1]
    if code < 0xB0A1 or code > 0xD7F9:
        return ""
    # 二分查最后一个 <= code 的边界
    lo, hi = 0, len(_GBK_INITIAL_BOUNDS) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if _GBK_INITIAL_BOUNDS[mid][0] <= code:
            lo = mid + 1
        else:
            hi = mid - 1
    return _GBK_INITIAL_BOUNDS[hi][1] if hi >= 0 else ""


def pinyin_initials(text: str) -> str:
    """将文本转换为连续拼音首字母串（例如 '记事本' -> 'jsb', 'AI 提问' -> 'aitw'）。"""
    return "".join(char_pinyin_initial(ch) for ch in (text or ""))


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return True
    it = iter(haystack)
    return all(ch in it for ch in needle)


def fuzzy_score(query: str, *fields: str) -> int:
    """计算查询与多字段的匹配分（0 表示不匹配，越高越相关）。

    支持：
    - 精确前缀 / 子串匹配（中英文不区分大小写）
    - 中文拼音首字母前缀 / 子串 / 子序列匹配（如 `jsb` -> 记事本，`jttw` -> 截图提问）
    - 空格分隔的多关键词同时命中
    """
    q = (query or "").strip().lower()
    if not q:
        return 1
    tokens = [tok for tok in q.split() if tok]
    if not tokens:
        return 1

    norm_fields = [str(f or "").lower() for f in fields if f]
    py_fields = [pinyin_initials(f) for f in norm_fields]
    joined_text = " ".join(norm_fields)
    joined_py = " ".join(py_fields)

    total_score = 0
    for tok in tokens:
        best = 0
        for idx, text in enumerate(norm_fields):
            weight = 2 if idx == 0 else 1
            if text == tok:
                best = max(best, 100 * weight)
            elif text.startswith(tok):
                best = max(best, 80 * weight)
            elif tok in text:
                best = max(best, 60 * weight)
            elif tok.isascii() and tok.isalnum():
                py = py_fields[idx]
                if py == tok:
                    best = max(best, 75 * weight)
                elif py.startswith(tok):
                    best = max(best, 55 * weight)
                elif tok in py:
                    best = max(best, 40 * weight)
                elif len(tok) >= 2 and _is_subsequence(tok, py):
                    best = max(best, 22 * weight)
        if best == 0:
            if tok in joined_text:
                best = 20
            elif tok.isascii() and tok.isalnum() and len(tok) >= 2 and _is_subsequence(tok, joined_py):
                best = 12
        if best == 0:
            return 0
        total_score += best
    return total_score


# ---------------------------------------------------------------------- 安全计算器
_MATH_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log10,
    "ln": math.log,
    "ceil": math.ceil,
    "floor": math.floor,
    "min": min,
    "max": max,
}
_SAFE_CONSTS = {"pi": math.pi, "e": math.e}
_EXPR_HINT = re.compile(r"[+\-*/%^()]")


def _eval_ast(node: ast.AST, depth: int = 0) -> float:
    if depth > 24:
        raise ValueError("表达式嵌套过深")
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, depth + 1)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        key = node.id.lower()
        if key in _SAFE_CONSTS:
            return _SAFE_CONSTS[key]
        raise ValueError("不支持的变量")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
        return float(_UNARY_OPERATORS[type(node.op)](_eval_ast(node.operand, depth + 1)))
    if isinstance(node, ast.BinOp) and type(node.op) in _MATH_OPERATORS:
        left = _eval_ast(node.left, depth + 1)
        right = _eval_ast(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("幂指数过大")
        return float(_MATH_OPERATORS[type(node.op)](left, right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _SAFE_FUNCS.get(node.func.id.lower())
        if fn is None or node.keywords or not 1 <= len(node.args) <= 4:
            raise ValueError("不支持的函数")
        args = [_eval_ast(arg, depth + 1) for arg in node.args]
        return float(fn(*args))
    raise ValueError("不支持的表达式")


def format_math_result(value: float) -> str:
    if not math.isfinite(value):
        raise ValueError("结果超出数值范围")
    if abs(value - round(value)) < 1e-10 and abs(value) < 1e15:
        return str(int(round(value)))
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return text or "0"


def eval_quick_math(raw: str) -> Optional[str]:
    """安全求值数学算式；不是合法算式时返回 None，绝不使用 eval()。

    支持：
    - 面板搜索框以 `=` 开头强制计算（如 `= 1024 * 8`、`= sqrt(144)`）
    - 不以 `=` 开头时，必须包含运算符（如 `128*3.5`、`(100+20)/3`），
      避免普通纯数字搜索词误触发计算器。
    """
    text = (raw or "").strip()
    if not text or len(text) > 120:
        return None
    forced = text.startswith("=")
    if forced:
        text = text[1:].strip()
    if not text:
        return None
    # 兼容中文全角符号与常用乘除号、幂符号
    expr = (text.replace("（", "(").replace("）", ")")
                .replace("×", "*").replace("÷", "/")
                .replace("，", ",").replace("^", "**"))
    if not forced and not _EXPR_HINT.search(expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        val = _eval_ast(tree)
        return format_math_result(val)
    except Exception:
        return None
