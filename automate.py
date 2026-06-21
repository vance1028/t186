#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""街道办申报材料自动化处理入口。

用法示例:
  python automate.py --input input --output output --date 2026-06-21 --dry-run
  python automate.py --input input --output output --community 社区A --log-level DEBUG
  python automate.py --input input --output output --company 张三科技 --overwrite
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.archiver import archive_packages, build_summary
from core.config import load_rules
from core.extractor import extract_text, maybe_ocr_fallback
from core.models import LEVEL_ERROR, now_iso
from core.normalizer import normalize_date
from core.ocr import PlaceholderOcrEngine, TesseractOcrEngine, set_ocr_engine
from core.packager import group_into_packages
from core.recognizer import Recognizer
from core.reporter import generate_all
from core.scanner import scan_input
from core.validator import recompute_status, validate_package
from utils.logger import get_logger, setup_logging


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="街道办企业申报材料自动化处理")
    p.add_argument("--input", default="input", help="输入目录(默认 input)")
    p.add_argument("--output", default="output", help="输出目录(默认 output)")
    p.add_argument("--date", default=None, help="归档日期 YYYYMMDD 或 YYYY-MM-DD(默认今天)")
    p.add_argument("--dry-run", action="store_true", help="只输出计划和报告，不实际复制文件")
    p.add_argument("--community", default=None, help="仅处理指定社区(可逗号分隔多个)")
    p.add_argument("--company", default=None, help="仅处理指定企业(名称或信用代码子串)")
    overwrite = p.add_mutually_exclusive_group()
    overwrite.add_argument("--overwrite", action="store_true", help="覆盖已存在归档")
    overwrite.add_argument("--skip", action="store_true", help="跳过已存在归档(默认)")
    p.add_argument("--log-level", default="INFO", help="日志级别(DEBUG/INFO/WARNING/ERROR)")
    p.add_argument("--config", default=None, help="规则配置文件路径(默认 config/rules.yaml)")
    p.add_argument("--ocr-engine", default="placeholder", choices=["placeholder", "tesseract"], help="OCR 引擎")
    return p.parse_args(argv)


def _init_ocr(engine_name: str):
    if engine_name == "tesseract":
        set_ocr_engine(TesseractOcrEngine())
    else:
        set_ocr_engine(PlaceholderOcrEngine())


def _normalize_date_arg(raw: str | None) -> str:
    """把 --date 参数(YYYYMMDD 或 YYYY-MM-DD)统一为 YYYYMMDD；为空则取今天。"""
    if not raw:
        return datetime.now().strftime("%Y%m%d")
    stripped = str(raw).strip()
    # 已是 8 位纯数字则直接返回
    if stripped.isdigit() and len(stripped) == 8:
        return stripped
    # 否则走 normalizer 统一到 YYYY-MM-DD，再去符号
    nd = normalize_date(stripped)
    if nd:
        return nd.replace("-", "")
    # 解析失败回退：原样去符号
    import re as _re
    return _re.sub(r"\D", "", stripped) or datetime.now().strftime("%Y%m%d")


def _filter_packages(packages, communities, company):
    if communities:
        cset = {c.strip() for c in communities.split(",") if c.strip()}
        packages = [p for p in packages if p.community in cset]
    if company:
        kw = company.strip()
        packages = [p for p in packages if kw in p.company_name or kw in p.credit_code]
    return packages


def _filter_unknown(unknown, communities, company, packages_kept, rules):
    """unknown 文件按同一范围过滤：
    - 社区过滤：文件所在顶层目录是否匹配
    - 企业过滤：若文件可识别到企业名/信用代码，与保留包做比对
    注意：unknown 文件本来就没有企业归属，因此 --company 过滤时如果文件本身无法推断出企业，则保守保留，
    只过滤那些能明确归到非目标企业的。
    """
    from core.normalizer import normalize_company_name
    from core.packager import extract_credit_code

    if communities:
        cset = {c.strip() for c in communities.split(",") if c.strip()}
        unknown = [u for u in unknown if u.community in cset]

    if company:
        kw = company.strip()
        kept_company_names = {normalize_company_name(p.company_name) for p in packages_kept}
        kept_codes = {p.credit_code for p in packages_kept if p.credit_code}

        def _keep(u) -> bool:
            hint_name = normalize_company_name(u.company_hint or "")
            hint_code = u.credit_code_hint or extract_credit_code(u.text or "", u.filename, u.rel_path)
            # 如果能明确推断出企业/代码，且不在保留集合，且关键字也不匹配，则过滤
            if hint_name or hint_code:
                if hint_name in kept_company_names or hint_code in kept_codes:
                    return True
                if hint_name and kw in hint_name:
                    return True
                if hint_code and kw in hint_code:
                    return True
                if hint_name or hint_code:
                    return False  # 有归属但不属于保留集合
            return True  # 无法归属的 unknown 保守保留

        unknown = [u for u in unknown if _keep(u)]

    return unknown


def run(args) -> int:
    log = setup_logging(args.log_level)
    date_str = _normalize_date_arg(args.date)
    log.info("=" * 60)
    log.info("申报材料处理启动 date=%s dry_run=%s input=%s output=%s",
             date_str, args.dry_run, args.input, args.output)

    rules = load_rules(args.config, force=True)
    _init_ocr(args.ocr_engine)

    # 1. 扫描
    raw_files = scan_input(args.input)
    if not raw_files:
        log.warning("输入目录无文件，结束。")
        return 0
    total_files_scanned = len(raw_files)

    # 2. 抽取文本 + 识别(逐文件，异常不中断)
    recognizer = Recognizer(rules)
    for mf in raw_files:
        try:
            text, ocr_used = extract_text(mf.path)
            if not text.strip():
                text, ocr_used = maybe_ocr_fallback(mf.path)
            mf.text = text
            mf.ocr_used = ocr_used
            recognizer.recognize(mf)
        except Exception as e:
            log.warning("文件处理异常 %s: %s", mf.filename, e)

    # 3. 分组成包
    packages, unknown = group_into_packages(raw_files, rules)
    log.info("分组完成: 申报包 %d, 未知文件 %d", len(packages), len(unknown))

    # 4. 过滤(申报包与 unknown 按同一范围过滤)
    packages = _filter_packages(packages, args.community, args.company)
    unknown = _filter_unknown(unknown, args.community, args.company, packages, rules)
    log.info("过滤后申报包 %d, 未知文件 %d", len(packages), len(unknown))

    # 5. 校验 + 状态
    for pkg in packages:
        try:
            issues = validate_package(pkg, rules)
            pkg.validation_issues = issues
            recompute_status(pkg)
        except Exception as e:
            log.error("校验异常 %s: %s", pkg.package_id, e)

    # 6. 归档
    on_exists = "overwrite" if args.overwrite else "skip"
    manifest = archive_packages(
        packages, unknown, args.output, date_str, rules,
        dry_run=args.dry_run, on_exists=on_exists,
    )

    # 7. 汇总 + 报告
    summary = build_summary(manifest, total_files_scanned, args.dry_run, date_str)
    report_paths = generate_all(packages, manifest, summary, rules, args.output, date_str)

    # 8. 打印统计
    _print_summary(summary, report_paths)
    return 0


def _print_summary(summary, report_paths):
    log = get_logger("summary")
    log.info("-" * 60)
    log.info("处理总数: %d", summary.total_packages)
    log.info("通过: %d", summary.passed)
    log.info("待补正: %d", summary.pending)
    log.info("需人工复核: %d", summary.needs_review)
    log.info("未知文件: %d", summary.unknown_files)
    log.info("扫描文件总数: %d", summary.total_files_scanned)
    if summary.dry_run:
        log.info("(dry-run 模式: 未实际复制文件/未生成 manifest)")
    log.info("报告: Excel=%s", report_paths["excel"])
    log.info("报告: Markdown=%s", report_paths["markdown"])
    log.info("报告: JSON=%s", report_paths["json"])
    log.info("处理完成: %s", summary.processed_at)


if __name__ == "__main__":
    args = parse_args()
    sys.exit(run(args))
