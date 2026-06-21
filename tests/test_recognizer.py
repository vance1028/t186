"""recognizer 材料类型与身份证正反面识别测试。"""
from core.models import MaterialFile
from core.recognizer import Recognizer, detect_side, recognize_type


def _mf(filename, text=""):
    from utils.paths import split_ext
    stem, ext = split_ext(filename)
    return MaterialFile(
        path=filename, rel_path=f"社区A/企业_{filename}", filename=filename,
        stem=stem, ext=ext, size=0, text=text,
    )


def test_recognize_application_form_by_filename(rules):
    mtype, conf, source = recognize_type("申请表.xlsx", "xlsx", "", rules)
    assert mtype == "application_form"
    assert source == "filename"
    assert conf >= 0.9


def test_recognize_business_license_by_text(rules):
    mtype, conf, source = recognize_type("scan001.pdf", "pdf", "营业执照 统一社会信用代码", rules)
    assert mtype == "business_license"
    assert source == "text"


def test_recognize_bank_account_by_filename(rules):
    mtype, _, _ = recognize_type("银行账户信息.xlsx", "xlsx", "", rules)
    assert mtype == "bank_account"


def test_recognize_returns_none_for_unknown(rules):
    mtype, _, _ = recognize_type("随手材料.pdf", "pdf", "杂乱附件无关键词", rules)
    assert mtype is None


def test_detect_side_front_back(rules):
    assert detect_side("法人身份证_正面.jpg", "", rules) == "front"
    assert detect_side("法人身份证_反面.jpg", "", rules) == "back"
    assert detect_side("法人身份证.jpg", "", rules) is None


def test_recognizer_sets_type_and_side(rules):
    r = Recognizer(rules)
    mf = _mf("法人身份证_正面.jpg")
    r.recognize(mf)
    assert mf.material_type == "legal_person_id"
    assert mf.side == "front"


def test_recognize_commitment_and_project(rules):
    assert recognize_type("承诺书.docx", "docx", "", rules)[0] == "commitment_letter"
    assert recognize_type("项目说明.docx", "docx", "", rules)[0] == "project_description"


def test_extension_filter_penalizes_off_types(rules):
    # 扩展名不匹配时，即使文本有关键词，置信度也应显著低于扩展名匹配
    # 用一个典型"不在白名单"的扩展名 .xyz 测试降级（但仍能识别出最佳匹配）
    mtype_nomatch, conf_nomatch, src_nomatch = recognize_type(
        "说明.xyz", "xyz", "营业执照复印件说明", rules
    )
    # xyz 不在任何白名单 -> 退化为文本命中，置信度低
    assert conf_nomatch < 0.6 or mtype_nomatch is None
    # 同文件名+文本，换成 pdf 扩展名时置信度更高
    mtype_match, conf_match, _ = recognize_type(
        "说明.pdf", "pdf", "营业执照复印件说明", rules
    )
    # pdf 在白名单 -> 置信度应显著高于非白名单
    if mtype_nomatch and mtype_match:
        assert conf_match > conf_nomatch


def test_recognize_business_license_more_formats(rules):
    # business_license 扩展名白名单: pdf, jpg, jpeg, png, bmp, tiff, docx, doc
    for ext in ("pdf", "jpg", "jpeg", "png", "docx"):
        mtype, conf, src = recognize_type("营业执照.jpg", ext, "", rules)
        assert mtype == "business_license"
        # 所有测试用扩展名都在白名单里，置信度都应高
        assert conf >= 0.8
        assert src == "filename"

    # 不在白名单的扩展名 bmp(现在在白名单) -> 用 tiff(在白名单)再用一个不在白名单的测试
    mtype, conf, src = recognize_type("营业执照.xyz", "xyz", "", rules)
    # 文件名命中但扩展名不在白名单 -> 降级但仍识别
    assert mtype == "business_license"
    assert 0.4 < conf < 0.7


def test_recognize_application_form_pdf_version(rules):
    # 用户导出成 PDF 版本的申请表也能识别
    mtype, conf, src = recognize_type("项目申请表.pdf", "pdf", "", rules)
    assert mtype == "application_form"
    assert src == "filename"


def test_recognize_text_bank_account_xlsx(rules):
    mtype, _, _ = recognize_type("对公账户.xlsx", "xlsx", "", rules)
    assert mtype == "bank_account"
