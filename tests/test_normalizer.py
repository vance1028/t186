"""normalizer 纯函数测试。"""
from core.normalizer import (
    clean_bank_account,
    clean_credit_code,
    normalize_amount,
    normalize_date,
    normalize_filename,
    to_halfwidth,
    trim_spaces,
)


def test_trim_spaces_collapses_and_strips():
    assert trim_spaces("  张 三   科技 ") == "张 三 科技"


def test_to_halfwidth_converts_fullwidth():
    assert to_halfwidth("（测试）") == "(测试)"
    assert to_halfwidth("ＡＢ１２") == "AB12"


def test_clean_credit_code_strips_and_uppercases():
    assert clean_credit_code(" 9111-0108 MA01abcDEF ") == "91110108MA01ABCDEF"


def test_clean_bank_account_removes_separators():
    assert clean_bank_account("6225 8801-2345/6789") == "6225880123456789"


def test_normalize_date_handles_multiple_formats():
    assert normalize_date("2026/06/21") == "2026-06-21"
    assert normalize_date("2026年6月21日") == "2026-06-21"
    assert normalize_date("20260621") == "2026-06-21"
    assert normalize_date("not a date") is None


def test_normalize_amount_parses_currency_strings():
    assert normalize_amount("500,000元") == 500000.0
    assert normalize_amount("￥1,234.56") == 1234.56
    assert normalize_amount("abc") is None


def test_normalize_filename_safe():
    # 全角冒号转半角、首尾空白去除、保留中文
    out = normalize_filename(" 申请表：v2 ")
    assert out == "申请表:v2"
    assert normalize_filename("正常文件名") == "正常文件名"
