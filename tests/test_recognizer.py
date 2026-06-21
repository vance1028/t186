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


def test_extension_filter_prevents_misclassification(rules):
    # 营业执照关键词在文本里，但扩展名 docx 不在 business_license 允许列表 -> 不应识别为营业执照
    mtype, _, _ = recognize_type("说明.docx", "docx", "营业执照复印件说明", rules)
    assert mtype != "business_license"
