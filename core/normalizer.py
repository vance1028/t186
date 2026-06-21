"""安全自动修正：纯函数集合。

原则：只做不影响业务字段的安全修正——
- 去除首尾/多余空格
- 文件名规范化(全角→半角符号、去非法字符)
- 日期格式标准化为 YYYY-MM-DD
- 统一社会信用代码去分隔符、统一大写
- 银行账号去分隔符

绝不擅自修改企业名称、金额、账号本身等业务字段的"值"，仅做格式规整。
所有函数均为纯函数，便于对小样例单独测试。
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# 全角空格、各类空白
_WS = re.compile(r"[\s\u3000]+")
# 信用代码/银行账号中可能的分隔符
_SEP = re.compile(r"[\s\-_/\\]")
# 日期候选
_DATE_PATTERNS = [
    (re.compile(r"(\d{4})[/.\-年](\d{1,2})[/.\-月](\d{1,2})日?"), None),
    (re.compile(r"(\d{4})(\d{2})(\d{2})"), None),
]
# 全角->半角(常见标点)
_FULLWIDTH_MAP = str.maketrans(
    "（）【】，。；：？！“”‘’／　",
    "()[],.;:?!\"\"''/ ",
)


def trim_spaces(value: str) -> str:
    """去除首尾空白并折叠连续空白为单个空格。"""
    if value is None:
        return ""
    return _WS.sub(" ", str(value)).strip()


def to_halfwidth(value: str) -> str:
    """全角符号转半角。"""
    if value is None:
        return ""
    s = unicodedata.normalize("NFKC", str(value))
    return s.translate(_FULLWIDTH_MAP)


def normalize_filename(stem: str) -> str:
    """文件名主体规范化：全角→半角、折叠空白、去首尾点。保留中文。"""
    if stem is None:
        return ""
    s = to_halfwidth(stem)
    s = _WS.sub(" ", s).strip()
    s = s.rstrip(".")
    return s


def clean_credit_code(code: str) -> str:
    """统一社会信用代码清理：去分隔符、去空白、统一大写。不改业务内容。"""
    if code is None:
        return ""
    s = _SEP.sub("", str(code))
    s = s.upper()
    return s.strip()


def clean_bank_account(number: str, remove_separators: bool = True) -> str:
    """银行账号清理：按配置去除空格/横线等分隔符。"""
    if number is None:
        return ""
    s = str(number)
    if remove_separators:
        s = _SEP.sub("", s)
    return s.strip()


def normalize_date(value: str) -> Optional[str]:
    """尝试把多种日期写法标准化为 YYYY-MM-DD。无法识别返回 None。"""
    if not value:
        return None
    s = trim_spaces(str(value))
    for pat, _ in _DATE_PATTERNS:
        m = pat.search(s)
        if m:
            try:
                y, mo, d = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
                if 1900 <= y <= 2100 and 1 <= mo <= 12 and 1 <= d <= 31:
                    return f"{y:04d}-{mo:02d}-{d:02d}"
            except (ValueError, IndexError):
                continue
    return None


def normalize_amount(value) -> Optional[float]:
    """把金额字符串规整为 float(仅解析，不改语义)。失败返回 None。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = trim_spaces(str(value))
    s = s.replace(",", "").replace("，", "")
    s = re.sub(r"[元￥¥$]", "", s)
    try:
        return float(s)
    except ValueError:
        return None


def normalize_company_name(value: str) -> str:
    """企业名称：仅去首尾空白，不做任何会改变语义的替换(业务字段保护)。"""
    if value is None:
        return ""
    return trim_spaces(str(value))
