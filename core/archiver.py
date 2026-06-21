"""归档：按 output/YYYYMMDD/社区/企业名称_信用代码/ 生成规范目录，
复制原始文件并按材料类型重命名，保留原文件不动；未知文件入 unknown/，
严重问题包入 needs_review/；生成 manifest.json；支持 dry-run 不落盘与 overwrite/skip。
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from core.config import Rules
from core.models import (
    STATUS_NEEDS_REVIEW,
    BatchSummary,
    MaterialFile,
    Package,
    now_iso,
)
from core.normalizer import normalize_filename
from utils.logger import get_logger
from utils.paths import sanitize_name

log = get_logger("archiver")

MANIFEST_NAME = "manifest.json"


def _date_dir(output_root: Path, date_str: str) -> Path:
    return Path(output_root) / date_str


def _package_dir(output_root: Path, date_str: str, pkg: Package) -> Path:
    base = _date_dir(output_root, date_str)
    if pkg.status == STATUS_NEEDS_REVIEW:
        return base / "needs_review" / _pkg_dir_name(pkg)
    community = sanitize_name(pkg.community) or "未分类"
    return base / community / _pkg_dir_name(pkg)


def _pkg_dir_name(pkg: Package) -> str:
    name = sanitize_name(pkg.company_name or "未知企业")
    code = pkg.credit_code or ""
    if code:
        return f"{name}_{code}"
    return name


def _build_target_name(f: MaterialFile, index: int, rules: Rules) -> str:
    tmpl = rules.get("archive", "rename_template", default="{material_type}_{index}{ext}")
    ext = f.ext
    if f.material_type == "legal_person_id" and f.side:
        base = tmpl.format(material_type=f.material_type, index=f.side, ext="")
        return f"{base}.{ext}" if ext else base
    base = tmpl.format(material_type=f.material_type or "unknown", index=index, ext="")
    return f"{base}.{ext}" if ext else base


def archive_packages(
    packages: List[Package],
    unknown_files: List[MaterialFile],
    output_root: str | Path,
    date_str: str,
    rules: Rules,
    dry_run: bool = False,
    on_exists: str = "skip",
) -> Dict:
    """执行归档。返回 manifest 字典(无论是否 dry-run 都返回计划内容)。"""
    out_root = Path(output_root)
    manifest = {
        "generated_at": now_iso(),
        "date": date_str,
        "dry_run": dry_run,
        "packages": [],
        "unknown_files": [],
    }

    for pkg in packages:
        try:
            _archive_one_package(pkg, out_root, date_str, rules, dry_run, on_exists)
            manifest["packages"].append(pkg.to_dict())
        except Exception as e:
            log.error("归档失败 %s: %s", pkg.package_id, e)
            pkg.archive_path = None

    for f in unknown_files:
        try:
            dest = _archive_unknown(f, out_root, date_str, rules, dry_run, on_exists)
            manifest["unknown_files"].append({
                "rel_path": f.rel_path,
                "filename": f.filename,
                "archive_path": dest,
            })
        except Exception as e:
            log.error("未知文件归档失败 %s: %s", f.filename, e)

    if not dry_run:
        _write_manifest(manifest, _date_dir(out_root, date_str))
    return manifest


def _purge_stale_pkg_dirs(date_dir: Path, pkg_dir_name: str, keep: Path) -> None:
    """清理 date_dir 下所有与 pkg_dir_name 同名的旧归档目录(状态变更场景)，保留 keep。"""
    if not date_dir.exists():
        return
    for root, dirs, _ in os.walk(date_dir):
        for d in list(dirs):
            if d == pkg_dir_name:
                cand = Path(root) / d
                try:
                    if cand.resolve(strict=False) != keep.resolve(strict=False):
                        shutil.rmtree(cand, ignore_errors=True)
                        log.info("已清理旧归档位置: %s", cand)
                except Exception as e:
                    log.debug("清理旧目录失败 %s: %s", cand, e)


def _archive_one_package(pkg, out_root, date_str, rules, dry_run, on_exists):
    target_dir = _package_dir(out_root, date_str, pkg)
    pkg.archive_path = target_dir.as_posix()

    if dry_run:
        log.info("[dry-run] 计划归档 -> %s (%s, %d 文件)", target_dir, pkg.status, len(pkg.files))
        return

    # overwrite 模式下，清理可能存在于其他位置的旧归档(状态变更导致路径变化)
    if on_exists == "overwrite":
        _purge_stale_pkg_dirs(_date_dir(out_root, date_str), _pkg_dir_name(pkg), target_dir)

    if target_dir.exists():
        if on_exists == "skip":
            log.info("目标已存在，跳过: %s", target_dir)
            return
        # overwrite: 清空后重建
        shutil.rmtree(target_dir, ignore_errors=True)
    target_dir.mkdir(parents=True, exist_ok=True)

    # 同类型多份按序号命名
    type_counter: Dict[str, int] = {}
    for f in pkg.files:
        if not f.material_type:
            # 包内仍未知：放包目录下 unknown 子目录
            _copy_file(f.path, target_dir / "unknown" / sanitize_name(f.filename), on_exists)
            continue
        mtype = f.material_type
        type_counter[mtype] = type_counter.get(mtype, 0) + 1
        idx = type_counter[mtype]
        new_name = _build_target_name(f, idx, rules)
        dest = target_dir / new_name
        _copy_file(f.path, dest, on_exists)
    log.info("已归档 %s -> %s", pkg.package_id, target_dir)


def _archive_unknown(f, out_root, date_str, rules, dry_run, on_exists):
    unknown_dir = _date_dir(out_root, date_str) / rules.get("archive", "unknown_dir", default="unknown")
    dest = unknown_dir / sanitize_name(normalize_filename(f.stem) + (f"." + f.ext if f.ext else ""))
    if dry_run:
        log.info("[dry-run] 计划未知文件 -> %s", dest)
        return dest.as_posix()
    unknown_dir.mkdir(parents=True, exist_ok=True)
    _copy_file(f.path, dest, on_exists)
    return dest.as_posix()


def _copy_file(src, dest, on_exists):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and on_exists == "skip":
        # 跳过已存在
        return
    shutil.copy2(str(src), str(dest))


def _write_manifest(manifest: Dict, date_dir: Path) -> None:
    date_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = date_dir / MANIFEST_NAME
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    log.info("manifest 已写入: %s", manifest_path)


def build_summary(manifest: Dict, total_files_scanned: int, dry_run: bool, date_str: str) -> BatchSummary:
    """从 manifest 统计汇总，确保报告数量与实际归档一致。"""
    packages = manifest.get("packages", [])
    unknown = manifest.get("unknown_files", [])
    summary = BatchSummary(
        date=date_str,
        total_packages=len(packages),
        unknown_files=len(unknown),
        total_files_scanned=total_files_scanned,
        dry_run=dry_run,
        processed_at=now_iso(),
    )
    for pkg in packages:
        st = pkg.get("status")
        if st == "passed":
            summary.passed += 1
        elif st == "pending":
            summary.pending += 1
        elif st == "needs_review":
            summary.needs_review += 1
        summary.error_count += sum(1 for i in pkg.get("validation_issues", []) if i.get("level") == "error")
    return summary
