"""报告生成：Excel 汇总表 + Markdown 明细 + 机器可读 JSON。

数量一致性：三份报告均由同一份 manifest + packages 派生，
不重复统计，保证与实际归档/manifest 对得上。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from core.config import Rules
from core.models import BatchSummary, Package
from utils.logger import get_logger

log = get_logger("reporter")

_STATUS_CN = {
    "passed": "通过",
    "pending": "待补正",
    "needs_review": "需人工复核",
}
_LEVEL_CN = {"error": "严重", "warning": "待补正", "info": "提示"}


def _issue_counts(pkg: Package) -> Dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for i in pkg.all_issues:
        counts[i.level] = counts.get(i.level, 0) + 1
    return counts


def write_excel_summary(
    packages: List[Package],
    summary: BatchSummary,
    rules: Rules,
    output_path: str | Path,
) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "申报汇总"

    headers = [
        "序号", "社区", "企业名称", "统一社会信用代码", "状态",
        "严重问题数", "待补正数", "提示数", "缺失材料", "归档路径",
    ]
    header_fill = PatternFill("solid", fgColor="4472C4")
    header_font = Font(color="FFFFFF", bold=True)
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")

    status_fill = {
        "passed": PatternFill("solid", fgColor="C6EFCE"),
        "pending": PatternFill("solid", fgColor="FFEB9C"),
        "needs_review": PatternFill("solid", fgColor="FFC7CE"),
    }

    for idx, pkg in enumerate(sorted(packages, key=lambda p: (p.community, p.company_name)), 1):
        counts = _issue_counts(pkg)
        missing = [i.message for i in pkg.all_issues if i.code == "MISSING_MATERIAL"]
        row = [
            idx, pkg.community, pkg.company_name, pkg.credit_code,
            _STATUS_CN.get(pkg.status, pkg.status),
            counts["error"], counts["warning"], counts["info"],
            "；".join(missing) if missing else "",
            pkg.archive_path or "",
        ]
        ws.append(row)
        r = ws.max_row
        fill = status_fill.get(pkg.status)
        if fill:
            ws.cell(row=r, column=5).fill = fill

    # 汇总行
    ws.append([])
    ws.append([
        "汇总", "", "", "",
        f"通过{summary.passed}/待补正{summary.pending}/需复核{summary.needs_review}",
        summary.error_count, "", "",
        f"未知文件{summary.unknown_files}", f"总申报包{summary.total_packages}",
    ])
    widths = [6, 14, 28, 24, 12, 10, 10, 8, 40, 50]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "A2"

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    log.info("Excel 汇总表已生成: %s", output_path)


def write_markdown_detail(
    packages: List[Package],
    summary: BatchSummary,
    rules: Rules,
    output_path: str | Path,
) -> None:
    lines: List[str] = []
    lines.append(f"# 申报材料处理明细报告")
    lines.append("")
    lines.append(f"- 处理日期：{summary.date}")
    lines.append(f"- 生成时间：{summary.processed_at}")
    lines.append(f"- 模式：{'dry-run(未落盘)' if summary.dry_run else '正式归档'}")
    lines.append(f"- 申报包总数：{summary.total_packages}")
    lines.append(f"- 通过：{summary.passed} | 待补正：{summary.pending} | 需人工复核：{summary.needs_review}")
    lines.append(f"- 未知文件数：{summary.unknown_files}")
    lines.append("")
    lines.append("## 汇总")
    lines.append("| 指标 | 数量 |")
    lines.append("| --- | --- |")
    lines.append(f"| 申报包总数 | {summary.total_packages} |")
    lines.append(f"| 通过 | {summary.passed} |")
    lines.append(f"| 待补正 | {summary.pending} |")
    lines.append(f"| 需人工复核 | {summary.needs_review} |")
    lines.append(f"| 未知文件 | {summary.unknown_files} |")
    lines.append("")

    lines.append("## 申报包明细")
    for pkg in sorted(packages, key=lambda p: (p.community, p.company_name)):
        lines.append(f"### {pkg.community} / {pkg.company_name} ({pkg.credit_code or '无信用代码'})")
        lines.append(f"- 状态：**{_STATUS_CN.get(pkg.status, pkg.status)}**")
        lines.append(f"- 归档路径：`{pkg.archive_path or '未归档(dry-run)'}`")
        counts = _issue_counts(pkg)
        lines.append(f"- 问题统计：严重 {counts['error']}，待补正 {counts['warning']}，提示 {counts['info']}")

        # 文件清单
        lines.append("")
        lines.append("#### 文件清单")
        lines.append("| 材料类型 | 文件名 | 置信度 | 正反面 | 说明 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for f in pkg.files:
            mt = rules.material_types.get(f.material_type, {}).get("label", f.material_type) if f.material_type else "未识别"
            side = f.side or ""
            note = f"{f.recognized_by}" + ("(OCR占位)" if f.ocr_used else "")
            lines.append(f"| {mt} | {f.filename} | {f.confidence:.2f} | {side} | {note} |")

        # 缺失/不一致/未识别
        issues = pkg.all_issues
        if issues:
            lines.append("")
            lines.append("#### 问题与建议")
            for i in issues:
                level = _LEVEL_CN.get(i.level, i.level)
                lines.append(f"- **[{level}] {i.code}**：{i.message}")
                suggestion = _suggest(i.code)
                if suggestion:
                    lines.append(f"  - 建议：{suggestion}")
        else:
            lines.append("")
            lines.append("#### 问题与建议")
            lines.append("- 无问题，材料齐全且字段一致。")
        lines.append("")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    log.info("Markdown 明细报告已生成: %s", output_path)


def _suggest(code: str) -> str:
    suggests = {
        "MISSING_MATERIAL": "补充对应缺失材料后重新提交。",
        "FIELD_EMPTY": "在申请表中补全该字段。",
        "CREDIT_CODE_FORMAT": "核对统一社会信用代码，确认是否录入错误。",
        "AMOUNT_EXCEED_LIMIT": "核对申报金额，超限需附情况说明。",
        "COMPANY_NAME_MISMATCH": "核对各材料中企业名称是否一致(含全称/简称)。",
        "CREDIT_CODE_MISMATCH": "核对各材料中统一社会信用代码是否一致。",
        "BANK_ACCOUNT_MISMATCH": "核对银行账号，确认是否填错账户。",
        "BANK_ACCOUNT_FORMAT": "核对银行账号位数与格式。",
        "ID_CARD_MISSING_FRONT": "补传身份证正面(人像面)。",
        "ID_CARD_MISSING_BACK": "补传身份证反面(国徽面)。",
        "DUPLICATE_MATERIAL": "确认是否为重复上传；保留最新，其余作为历史。",
        "VERSIONED_MATERIAL": "多版本材料已按版本保留最新，历史版本已留存。",
        "OCR_PLACEHOLDER": "扫描件无法自动识别，需人工核验或更换清晰电子件。",
        "LOW_CONFIDENCE": "材料类型识别不确定，建议人工确认。",
        "AMOUNT_MISMATCH": "核对申请表与项目说明中金额是否一致。",
        "CONTACT_PERSON_MISMATCH": "核对各材料中联系人姓名是否一致。",
        "ID_CARD_DUPLICATE_FRONT": "删除重复的身份证正面，仅保留清晰有效版本。",
        "ID_CARD_DUPLICATE_BACK": "删除重复的身份证反面，仅保留清晰有效版本。",
        "AMOUNT_INVALID": "金额字段含非数字字符，请填写纯数字金额。",
        "BANK_ACCOUNT_NOT_NUMERIC": "银行账号中含有非数字字符，请核对。",
    }
    return suggests.get(code, "")


def write_json_result(
    manifest: Dict,
    summary: BatchSummary,
    output_path: str | Path,
) -> None:
    result = {
        "summary": summary.to_dict(),
        "packages": manifest.get("packages", []),
        "unknown_files": manifest.get("unknown_files", []),
        "generated_at": manifest.get("generated_at"),
        "date": manifest.get("date"),
        "dry_run": manifest.get("dry_run", False),
    }
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log.info("JSON 结果已生成: %s", output_path)


def generate_all(
    packages: List[Package],
    manifest: Dict,
    summary: BatchSummary,
    rules: Rules,
    output_root: str | Path,
    date_str: str,
) -> Dict[str, str]:
    """生成全部三份报告到 output_root，返回路径字典。"""
    out = Path(output_root)
    paths = {
        "excel": str(out / f"申报汇总_{date_str}.xlsx"),
        "markdown": str(out / f"申报明细_{date_str}.md"),
        "json": str(out / f"申报结果_{date_str}.json"),
    }
    write_excel_summary(packages, summary, rules, paths["excel"])
    write_markdown_detail(packages, summary, rules, paths["markdown"])
    write_json_result(manifest, summary, paths["json"])
    return paths
