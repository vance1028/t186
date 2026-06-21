"""校验模块：全部为纯函数，便于对小样例单独测试。

校验项：
1. 缺材料(必填材料类型是否齐全)
2. 必填字段为空(申请表)
3. 统一社会信用代码格式 + 校验位(GB 32100-2015)
4. 金额超限
5. 跨材料字段一致性(企业名称/信用代码/联系人/金额/银行账号)
6. 银行账号疑似错误(长度/格式)
7. 身份证缺正/反面

字段抽取：依据 rules.field_aliases 从文本里按 "键:值"/"键\t值" 模式取值。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.config import Rules
from core.models import (
    LEVEL_ERROR,
    LEVEL_INFO,
    LEVEL_WARNING,
    Issue,
    MaterialFile,
    Package,
    T_APPLICATION_FORM,
    T_BANK_ACCOUNT,
    T_BUSINESS_LICENSE,
    T_COMMITMENT_LETTER,
    T_LEGAL_PERSON_ID,
    T_PROJECT_DESCRIPTION,
)
from core.normalizer import (
    clean_bank_account,
    clean_credit_code,
    normalize_amount,
    normalize_company_name,
)

# GB 32100-2015 字符集(31 个)
_CRC_CHARSET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_CRC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]


# ---------------- 字段抽取(纯函数) ----------------

def _find_value_for_alias(line: str, alias: str) -> Optional[str]:
    r"""从单行按 "别名[:：]\s*值" 或 "别名\t值" 取值。"""
    a = alias
    for sep in (":：", "：", ":", "\t", " ", "： "):
        idx = line.find(a)
        if idx < 0:
            continue
        rest = line[idx + len(a):]
        m = re.match(r"\s*[:：\t]?\s*(.+?)\s*$", rest)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def extract_fields_from_text(text: str, rules: Rules) -> Dict[str, str]:
    """从文本中按字段别名抽取字段值。返回 {field_key: value}。"""
    if not text:
        return {}
    aliases: Dict[str, List[str]] = rules.get("field_aliases", default={}) or {}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    result: Dict[str, str] = {}
    for field, kw_list in aliases.items():
        for ln in lines:
            for alias in kw_list:
                if alias and alias in ln:
                    val = _find_value_for_alias(ln, alias)
                    if val and field not in result:
                        result[field] = val
                        break
            if field in result:
                break
    return result


def extract_package_fields_with(package: Package, rules: Rules) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for mtype, files in package.materials.items():
        if not files:
            continue
        rep = max(files, key=lambda f: len(f.text or ""))
        out[mtype] = extract_fields_from_text(rep.text or "", rules)
    return out


# ---------------- 信用代码校验(纯函数) ----------------

def credit_code_format_ok(code: str, rules: Rules) -> Tuple[bool, str]:
    """返回 (是否合法, 原因)。code 应已过 clean_credit_code。"""
    pattern = rules.get("credit_code", "pattern", default="")
    if not pattern:
        return True, ""
    if not re.match(pattern, code or ""):
        return False, "格式不匹配(应为18位，且字符集合法)"
    if rules.get("credit_code", "check_digit", default=False):
        if not _check_digit_ok(code):
            return False, "校验位错误"
    return True, ""


def _check_digit_ok(code: str) -> bool:
    if len(code) != 18:
        return False
    base = code[:17]
    check_char = code[17]
    try:
        total = sum(_CRC_WEIGHTS[i] * _CRC_CHARSET.index(base[i]) for i in range(17))
    except ValueError:
        return False
    c = (31 - (total % 31)) % 31
    return _CRC_CHARSET[c] == check_char


# ---------------- 金额校验 ----------------

def validate_amount(amount_raw, rules: Rules) -> List[Issue]:
    issues: List[Issue] = []
    if amount_raw is None or str(amount_raw).strip() == "":
        return issues
    amount = normalize_amount(amount_raw)
    if amount is None:
        issues.append(Issue(LEVEL_WARNING, "AMOUNT_INVALID", f"金额无法解析: {amount_raw}", field="amount"))
        return issues
    max_limit = rules.get("amount", "max_limit", default=10_000_000)
    try:
        max_limit = float(max_limit)
    except (TypeError, ValueError):
        max_limit = 10_000_000.0
    if amount > max_limit:
        issues.append(Issue(LEVEL_ERROR, "AMOUNT_EXCEED_LIMIT",
                            f"金额 {amount:,.2f} 超过上限 {max_limit:,.0f}", field="amount"))
    if amount < 0:
        issues.append(Issue(LEVEL_ERROR, "AMOUNT_NEGATIVE", "金额为负数", field="amount"))
    return issues


# ---------------- 银行账号校验 ----------------

def validate_bank_account(number_raw, rules: Rules) -> List[Issue]:
    issues: List[Issue] = []
    if number_raw is None or str(number_raw).strip() == "":
        return issues
    remove_sep = rules.get("bank_account", "remove_separators", default=True)
    number = clean_bank_account(str(number_raw), remove_sep)
    pattern = rules.get("bank_account", "number_pattern", default="")
    if pattern and not re.match(pattern, number):
        issues.append(Issue(LEVEL_WARNING, "BANK_ACCOUNT_FORMAT",
                            f"银行账号格式疑似错误: {number}", field="bank_account"))
    if number and not number.isdigit():
        issues.append(Issue(LEVEL_WARNING, "BANK_ACCOUNT_NOT_NUMERIC",
                            f"银行账号含非数字字符: {number}", field="bank_account"))
    return issues


# ---------------- 缺材料 / 身份证正反面 ----------------

def validate_missing_materials(materials: Dict[str, List[MaterialFile]], rules: Rules) -> List[Issue]:
    issues: List[Issue] = []
    for mtype, cfg in rules.material_types.items():
        required = cfg.get("required", False)
        if required and (mtype not in materials or not materials.get(mtype)):
            label = cfg.get("label", mtype)
            issues.append(Issue(LEVEL_ERROR, "MISSING_MATERIAL",
                                f"缺少材料: {label}", material_type=mtype))
    return issues


def validate_id_card_sides(files: List[MaterialFile]) -> List[Issue]:
    """法人身份证需正反面齐全。"""
    issues: List[Issue] = []
    if not files:
        return issues
    sides = {f.side for f in files if f.side}
    if "front" not in sides:
        issues.append(Issue(LEVEL_ERROR, "ID_CARD_MISSING_FRONT", "缺少身份证正面(人像面)", material_type=T_LEGAL_PERSON_ID))
    if "back" not in sides:
        issues.append(Issue(LEVEL_ERROR, "ID_CARD_MISSING_BACK", "缺少身份证反面(国徽面)", material_type=T_LEGAL_PERSON_ID))
    # 同一面多份
    front = [f for f in files if f.side == "front"]
    back = [f for f in files if f.side == "back"]
    if len(front) > 1:
        issues.append(Issue(LEVEL_WARNING, "ID_CARD_DUPLICATE_FRONT", f"身份证正面存在 {len(front)} 份，疑似重复上传", material_type=T_LEGAL_PERSON_ID))
    if len(back) > 1:
        issues.append(Issue(LEVEL_WARNING, "ID_CARD_DUPLICATE_BACK", f"身份证反面存在 {len(back)} 份，疑似重复上传", material_type=T_LEGAL_PERSON_ID))
    return issues


# ---------------- 跨字段一致性 ----------------

def _norm_name(s: str) -> str:
    return normalize_company_name(s)


def validate_cross_fields(fields_by_source: Dict[str, Dict[str, str]]) -> List[Issue]:
    """跨材料字段一致性校验。

    fields_by_source: {material_type: {field: value}}
    比较 company_name / credit_code / contact_person / amount / bank_account 在多个来源间是否一致。
    """
    issues: List[Issue] = []

    def collect(field: str) -> List[Tuple[str, str]]:
        out = []
        for src, flds in fields_by_source.items():
            v = flds.get(field)
            if v and str(v).strip():
                out.append((src, str(v).strip()))
        return out

    # 企业名称一致性(做宽松比较：去空白后相等)
    names = collect("company_name")
    if len(names) >= 2:
        normed = {(src, _norm_name(v)) for src, v in names}
        values = {nv for _, nv in normed}
        if len(values) > 1:
            detail = "; ".join(f"{src}={v}" for src, v in names)
            issues.append(Issue(LEVEL_ERROR, "COMPANY_NAME_MISMATCH",
                                f"企业名称不一致: {detail}", field="company_name"))

    # 信用代码一致性
    codes = collect("credit_code")
    if len(codes) >= 2:
        normed = {clean_credit_code(v) for _, v in codes}
        if len(normed) > 1:
            detail = "; ".join(f"{src}={v}" for src, v in codes)
            issues.append(Issue(LEVEL_ERROR, "CREDIT_CODE_MISMATCH",
                                f"统一社会信用代码不一致: {detail}", field="credit_code"))

    # 银行账号一致性
    accts = collect("bank_account")
    if len(accts) >= 2:
        normed = {clean_bank_account(v, True) for _, v in accts}
        if len(normed) > 1:
            detail = "; ".join(f"{src}={v}" for src, v in accts)
            issues.append(Issue(LEVEL_ERROR, "BANK_ACCOUNT_MISMATCH",
                                f"银行账号不一致: {detail}", field="bank_account"))

    # 联系人一致性(去除空白)
    contacts = collect("contact_person")
    if len(contacts) >= 2:
        normed = {v.strip() for _, v in contacts}
        if len(normed) > 1:
            detail = "; ".join(f"{src}={v}" for src, v in contacts)
            issues.append(Issue(LEVEL_WARNING, "CONTACT_PERSON_MISMATCH",
                                f"联系人不一致: {detail}", field="contact_person"))

    # 金额一致性(申请表 vs 项目说明)
    amounts = collect("amount")
    if len(amounts) >= 2:
        vals = []
        for src, v in amounts:
            a = normalize_amount(v)
            if a is not None:
                vals.append((src, a))
        if len(vals) >= 2:
            distinct = {a for _, a in vals}
            if len(distinct) > 1:
                detail = "; ".join(f"{src}={a:,.2f}" for src, a in vals)
                issues.append(Issue(LEVEL_WARNING, "AMOUNT_MISMATCH",
                                   f"金额不一致: {detail}", field="amount"))

    return issues


# ---------------- 必填字段非空 ----------------

def validate_required_fields(app_form_fields: Dict[str, str], rules: Rules) -> List[Issue]:
    issues: List[Issue] = []
    required_fields = ["company_name", "credit_code", "contact_person", "amount", "bank_account"]
    for f in required_fields:
        v = app_form_fields.get(f)
        if v is None or str(v).strip() == "":
            issues.append(Issue(LEVEL_WARNING, "FIELD_EMPTY",
                                f"申请表必填字段为空: {f}", material_type=T_APPLICATION_FORM, field=f))
    return issues


# ---------------- 组合校验 ----------------

def validate_package(package: Package, rules: Rules) -> List[Issue]:
    """对一个申报包执行全部校验，返回 Issue 列表(含文件级问题由调用方合并)。"""
    issues: List[Issue] = []
    issues.extend(validate_missing_materials(package.materials, rules))

    fields_by_source = extract_package_fields_with(package, rules)

    app_fields = fields_by_source.get(T_APPLICATION_FORM, {})
    issues.extend(validate_required_fields(app_fields, rules))

    # 信用代码格式
    code = clean_credit_code(app_fields.get("credit_code", ""))
    if code:
        ok, reason = credit_code_format_ok(code, rules)
        if not ok:
            issues.append(Issue(LEVEL_ERROR, "CREDIT_CODE_FORMAT",
                                f"统一社会信用代码格式不正确({reason}): {code}", field="credit_code"))

    # 金额超限
    issues.extend(validate_amount(app_fields.get("amount"), rules))

    # 银行账号
    bank_num = app_fields.get("bank_account") or fields_by_source.get(T_BANK_ACCOUNT, {}).get("bank_account")
    issues.extend(validate_bank_account(bank_num, rules))

    # 身份证正反面
    issues.extend(validate_id_card_sides(package.materials.get(T_LEGAL_PERSON_ID, [])))

    # 跨字段一致性
    issues.extend(validate_cross_fields(fields_by_source))

    # OCR 占位提示：仅对"需要文本做交叉校验"的文本型材料告警(身份证靠文件名识别，无需文本)
    text_bearing = {
        T_APPLICATION_FORM, T_BUSINESS_LICENSE, T_BANK_ACCOUNT,
        T_PROJECT_DESCRIPTION, T_COMMITMENT_LETTER,
    }
    for f in package.files:
        if f.ocr_used and not (f.text and f.text.strip()) and f.material_type in text_bearing:
            issues.append(Issue(LEVEL_WARNING, "OCR_PLACEHOLDER",
                                f"扫描件无可提取文本，已走 OCR 占位接口，需人工核验: {f.filename}",
                                material_type=f.material_type, filename=f.filename))

    # 低置信度识别告警
    for mtype, files in package.materials.items():
        for f in files:
            if 0 < f.confidence < 0.6:
                issues.append(Issue(LEVEL_INFO, "LOW_CONFIDENCE",
                                    f"材料类型识别置信度较低({f.confidence:.2f}): {f.filename}",
                                    material_type=mtype, filename=f.filename))

    return issues


def recompute_status(package: Package) -> None:
    package.status = package.compute_status()
