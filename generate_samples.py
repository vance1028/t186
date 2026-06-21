#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成样例输入数据：跨社区、多格式(xlsx/docx/pdf/jpg)，故意埋入各类校验问题。

运行: python generate_samples.py
产出: input/ 目录下可直接被 automate.py 处理的样例。
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input"

CRC_CHARSET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
CRC_WEIGHTS = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]


def check_char(base17: str) -> str:
    total = sum(CRC_WEIGHTS[i] * CRC_CHARSET.index(c) for i, c in enumerate(base17))
    return CRC_CHARSET[(31 - (total % 31)) % 31]


def valid_code(base17: str) -> str:
    return base17 + check_char(base17)


def wrong_code(base17: str) -> str:
    """返回校验位错误的信用代码(保证 != 正确校验位)。"""
    correct = check_char(base17)
    wrong = "A" if correct != "A" else "B"
    return base17 + wrong


def make_xlsx(path: Path, rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "信息表"
    ws.append(["字段", "值"])
    for k, v in rows:
        ws.append([k, v])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(path))


def make_docx(path: Path, paragraphs):
    import docx
    doc = docx.Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


def make_pdf(path: Path, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("STSong-Light", 12)
    y = 800
    for ln in lines:
        c.drawString(60, y, ln)
        y -= 20
    c.save()


def make_image(path: Path):
    from PIL import Image, ImageDraw
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (400, 250), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 399, 249], outline="black", width=2)
    img.save(str(path))


def build_samples(dest) -> Path:
    """在 dest 目录下生成样例输入，返回 dest。可被测试复用。"""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    # === 社区A / 张三科技(应通过) + 项目说明 v1/v2 多版本 ===
    code_zhang = valid_code("91110108MA01ABCDE")
    zhang = dest / "社区A" / f"张三科技有限公司_{code_zhang}"
    make_xlsx(zhang / "申请表.xlsx", [
        ("企业名称", "张三科技有限公司"),
        ("统一社会信用代码", code_zhang),
        ("联系人", "张三"),
        ("申报金额", "500000"),
        ("银行账号", "6225880123456789"),
        ("开户行", "工商银行"),
    ])
    make_pdf(zhang / "营业执照.pdf", [
        "营业执照",
        f"企业名称：张三科技有限公司",
        f"统一社会信用代码：{code_zhang}",
    ])
    make_image(zhang / "法人身份证_正面.jpg")
    make_image(zhang / "法人身份证_反面.jpg")
    make_docx(zhang / "承诺书.docx", ["真实性承诺书", "本企业承诺所提交材料真实有效。"])
    make_docx(zhang / "项目说明.docx", [
        "项目说明",
        f"企业名称：张三科技有限公司",
        "申报金额：500000",
        "项目内容：智慧社区平台建设。",
    ])
    make_docx(zhang / "项目说明_v2.docx", [
        "项目说明(修订版)",
        f"企业名称：张三科技有限公司",
        "申报金额：500000",
        "项目内容：智慧社区平台建设(二期)。",
    ])
    make_xlsx(zhang / "银行账户信息.xlsx", [
        ("企业名称", "张三科技有限公司"),
        ("银行账号", "6225880123456789"),
        ("开户行", "工商银行"),
    ])

    # === 社区A / 李四贸易(缺承诺书、仅身份证正面、企业名称不一致) ===
    code_li = valid_code("91110109MA02GHJKL")
    li = dest / "社区A" / f"李四贸易有限公司_{code_li}"
    make_xlsx(li / "申请表.xlsx", [
        ("企业名称", "李四贸易有限公司"),
        ("统一社会信用代码", code_li),
        ("联系人", "李四"),
        ("申报金额", "800000"),
        ("银行账号", "6225880987654321"),
        ("开户行", "建设银行"),
    ])
    make_pdf(li / "营业执照.pdf", [
        "营业执照",
        "企业名称：李四贸易有限公司有限公司",  # 故意不一致
        f"统一社会信用代码：{code_li}",
    ])
    make_image(li / "法人身份证_正面.jpg")  # 缺反面
    make_docx(li / "项目说明.docx", [
        "项目说明",
        "企业名称：李四贸易有限公司",
        "申报金额：800000",
    ])
    make_xlsx(li / "银行账户信息.xlsx", [
        ("企业名称", "李四贸易有限公司"),
        ("银行账号", "6225880987654321"),
        ("开户行", "建设银行"),
    ])
    # 故意不生成承诺书 -> MISSING_MATERIAL

    # === 社区B / 王五科技(金额超限、信用代码校验位错误、扫描件营业执照走OCR占位) ===
    code_wang_base = "91110105MA03XYR99"
    code_wang_wrong = wrong_code(code_wang_base)  # 校验位故意错误
    wang = dest / "社区B" / f"王五科技合伙企业_{code_wang_wrong}"
    make_xlsx(wang / "申请表.xlsx", [
        ("企业名称", "王五科技合伙企业"),
        ("统一社会信用代码", code_wang_wrong),
        ("联系人", "王五"),
        ("申报金额", "20000000"),  # 超限
        ("银行账号", "622588055556666"),
        ("开户行", "农业银行"),
    ])
    make_image(wang / "营业执照.jpg")  # 扫描件，无可提取文本 -> OCR 占位
    make_image(wang / "法人身份证_正面.jpg")
    make_image(wang / "法人身份证_反面.jpg")
    make_docx(wang / "承诺书.docx", ["承诺书", "本企业承诺材料真实。"])
    make_docx(wang / "项目说明.docx", [
        "项目说明",
        "企业名称：王五科技合伙企业",
        "申报金额：20000000",
    ])
    make_xlsx(wang / "银行账户信息.xlsx", [
        ("企业名称", "王五科技合伙企业"),
        ("银行账号", "622588055556666"),
        ("开户行", "农业银行"),
    ])

    # === 杂乱文件：直接放在社区B 根目录，无企业信息 -> unknown ===
    stray = dest / "社区B"
    make_pdf(stray / "随手材料.pdf", ["这是一份无法归类的杂乱附件，没有企业信息。"])

    print(f"样例已生成于: {dest}")
    print(f"  社区A: 张三科技(应通过,含多版本)、李四贸易(缺材料/不一致/缺身份证反面)")
    print(f"  社区B: 王五科技(金额超限/信用码错误/扫描件)、1 个未知文件")
    return dest


def main():
    build_samples(INPUT)


if __name__ == "__main__":
    main()
