"""validator 校验纯函数测试。"""
import generate_samples

from core.models import MaterialFile, Issue
from core.normalizer import clean_credit_code
from core.validator import (
    credit_code_format_ok,
    extract_fields_from_text,
    validate_amount,
    validate_bank_account,
    validate_cross_fields,
    validate_id_card_sides,
    validate_missing_materials,
)


def _codes():
    valid = generate_samples.valid_code("91110108MA01ABCDE")
    wrong = generate_samples.wrong_code("91110105MA03XYR99")
    return valid, wrong


def test_credit_code_valid(rules):
    valid, _ = _codes()
    ok, reason = credit_code_format_ok(valid, rules)
    assert ok, reason


def test_credit_code_wrong_check_digit(rules):
    _, wrong = _codes()
    ok, reason = credit_code_format_ok(wrong, rules)
    assert not ok
    assert "校验位" in reason


def test_credit_code_wrong_length(rules):
    ok, _ = credit_code_format_ok("91110108MA01ABC", rules)
    assert not ok


def test_amount_within_limit_no_issue(rules):
    assert validate_amount("500000", rules) == []


def test_amount_exceed_limit_is_error(rules):
    issues = validate_amount("20000000", rules)
    assert any(i.code == "AMOUNT_EXCEED_LIMIT" and i.level == "error" for i in issues)


def test_amount_negative_is_error(rules):
    issues = validate_amount("-100", rules)
    assert any(i.code == "AMOUNT_NEGATIVE" for i in issues)


def test_bank_account_valid_no_issue(rules):
    assert validate_bank_account("6225880123456789", rules) == []


def test_bank_account_non_numeric_warns(rules):
    issues = validate_bank_account("62a2b5", rules)
    assert any(i.code == "BANK_ACCOUNT_NOT_NUMERIC" for i in issues)


def test_missing_materials_all_present(rules):
    materials = {mt: [MaterialFile(path="x", rel_path="x", filename="x", stem="x", ext="x", size=0)]
                 for mt in rules.material_types}
    assert validate_missing_materials(materials, rules) == []


def test_missing_materials_flag(rules):
    materials = {mt: [MaterialFile(path="x", rel_path="x", filename="x", stem="x", ext="x", size=0)]
                 for mt in rules.material_types if mt != "commitment_letter"}
    issues = validate_missing_materials(materials, rules)
    assert any(i.code == "MISSING_MATERIAL" and i.level == "error" for i in issues)


def _idfile(name, side=None):
    return MaterialFile(path=name, rel_path=name, filename=name, stem=name, ext="jpg",
                        size=0, material_type="legal_person_id", side=side)


def test_id_card_both_sides_ok(rules):
    files = [_idfile("正面.jpg", "front"), _idfile("反面.jpg", "back")]
    assert validate_id_card_sides(files) == []


def test_id_card_missing_back(rules):
    files = [_idfile("正面.jpg", "front")]
    issues = validate_id_card_sides(files)
    assert any(i.code == "ID_CARD_MISSING_BACK" and i.level == "error" for i in issues)


def test_cross_fields_consistent_no_issue(rules):
    src = {
        "application_form": {"company_name": "甲公司", "credit_code": "C1", "bank_account": "6225"},
        "business_license": {"company_name": "甲公司", "credit_code": "C1"},
        "bank_account": {"bank_account": "6225"},
    }
    assert validate_cross_fields(src) == []


def test_cross_fields_company_name_mismatch(rules):
    src = {
        "application_form": {"company_name": "甲公司"},
        "business_license": {"company_name": "乙公司"},
    }
    issues = validate_cross_fields(src)
    assert any(i.code == "COMPANY_NAME_MISMATCH" and i.level == "error" for i in issues)


def test_cross_fields_credit_code_mismatch(rules):
    src = {
        "application_form": {"credit_code": "91110108MA01ABCDEN"},
        "business_license": {"credit_code": "91110108MA01ABCDEZ"},
    }
    issues = validate_cross_fields(src)
    assert any(i.code == "CREDIT_CODE_MISMATCH" for i in issues)


def test_cross_fields_bank_account_mismatch(rules):
    src = {
        "application_form": {"bank_account": "6225"},
        "bank_account": {"bank_account": "6226"},
    }
    issues = validate_cross_fields(src)
    assert any(i.code == "BANK_ACCOUNT_MISMATCH" for i in issues)


def test_extract_fields_from_text(rules):
    text = "企业名称：张三科技有限公司\n统一社会信用代码：91110108MA01ABCDEN\n申报金额：500000"
    fields = extract_fields_from_text(text, rules)
    assert fields.get("company_name") == "张三科技有限公司"
    assert fields.get("credit_code") == "91110108MA01ABCDEN"
    assert fields.get("amount") == "500000"


def test_cross_fields_contact_person_mismatch(rules):
    src = {
        "application_form": {"contact_person": "王小明"},
        "project_description": {"contact_person": "李大壮"},
    }
    issues = validate_cross_fields(src)
    assert any(i.code == "CONTACT_PERSON_MISMATCH" for i in issues)


def test_cross_fields_contact_person_consistent(rules):
    src = {
        "application_form": {"contact_person": " 王小明 "},
        "bank_account": {"contact_person": "王小明"},
    }
    issues = validate_cross_fields(src)
    assert not any(i.code == "CONTACT_PERSON_MISMATCH" for i in issues)
