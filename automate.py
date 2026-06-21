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
    p.add_argument("--date", default=None, help="归档日期 YYYYMMDD(默认今天)")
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


def _filter_packages(packages, communities, company):
    if communities:
        cset = {c.strip() for c in communities.split(",") if c.strip()}
        packages = [p for p in packages if p.community in cset]
    if company:
        kw = company.strip()
        packages = [p for p in packages if kw in p.company_name or kw in p.credit_code]
    return packages


def run(args) -> int:
    log = setup_logging(args.log_level)
    date_str = args.date or datetime.now().strftime("%Y%m%d")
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

    # 4. 过滤
    packages = _filter_packages(packages, args.community, args.company)
    log.info("过滤后申报包 %d", len(packages))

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
