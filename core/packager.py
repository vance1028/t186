"""申报包打包：按企业(统一社会信用代码优先)把附件归并为申报包，
处理重复上传、同材料多版本、附件放错层级；同一企业多次提交按版本号/更新时间选最新并保留历史。
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.config import Rules
from core.models import (
    LEVEL_INFO,
    LEVEL_WARNING,
    Issue,
    MaterialFile,
    Package,
)
from core.normalizer import clean_credit_code, normalize_company_name
from utils.logger import get_logger

log = get_logger("packager")

_CREDIT_CODE_RE = re.compile(r"[0-9A-HJ-NPQRTUWXY]{18}", re.IGNORECASE)
# 版本号提取：v2 / 版本2 / 修订3 / version2 / v2.1
_VERSION_RE = re.compile(r"(?:v|版本|version|修订)\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_DATE_FOLDER_RE = re.compile(r"(20\d{6})")


def extract_credit_code(*texts: str) -> str:
    """从多个文本(路径/文件名/内容)里找 18 位信用代码。"""
    for t in texts:
        if not t:
            continue
        m = _CREDIT_CODE_RE.search(t)
        if m:
            return clean_credit_code(m.group(0))
    return ""


def extract_version_hint(*texts: str) -> Optional[str]:
    """提取版本号(字符串)。"""
    for t in texts:
        if not t:
            continue
        m = _VERSION_RE.search(t)
        if m:
            return m.group(1)
    return ""


def infer_company_from_path(rel_path: str) -> str:
    """从相对路径里推断企业名(取社区下第一层目录，去掉信用代码尾缀)。

    若文件直接放在社区根目录(无企业目录)，返回空串 -> 归入 unknown。
    """
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    if len(parts) < 3:
        return ""  # 社区根目录下散文件，无企业目录
    candidate = parts[1]  # 社区下第一层目录即企业目录
    if "_" in candidate:
        name = candidate.split("_", 1)[0].strip()
        if name and not _CREDIT_CODE_RE.fullmatch(name):
            return name
    return candidate


def _file_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _version_sort_key(version_str: str) -> Tuple[int, ...]:
    """把 '2.1' -> (2,1)，用于比较大小。"""
    if not version_str:
        return (-1,)
    return tuple(int(x) for x in version_str.split("."))


def enrich_hints(mf: MaterialFile, rules: Rules = None) -> None:
    """补全 company_hint / credit_code_hint / version_hint。
    优先顺序：
    1. 信用代码：路径/文件名/正文(正则 + 字段抽取)
    2. 企业名：路径推断 > 正文按字段别名抽取
    """
    mf.credit_code_hint = extract_credit_code(mf.rel_path, mf.filename, mf.text)

    if not mf.company_hint:
        mf.company_hint = infer_company_from_path(mf.rel_path)
    # 正文里通过字段别名抽取企业名称(兜底)
    if not mf.company_hint and mf.text and rules is not None:
        try:
            from core.validator import extract_fields_from_text
            flds = extract_fields_from_text(mf.text, rules)
            name = flds.get("company_name") or flds.get("legal_person") or ""
            if name:
                mf.company_hint = normalize_company_name(name)
        except Exception as e:
            log.debug("正文抽取企业名失败 %s: %s", mf.filename, e)
    # 正文里再试信用代码抽取（通过字段别名）
    if not mf.credit_code_hint and mf.text and rules is not None:
        try:
            from core.validator import extract_fields_from_text
            flds = extract_fields_from_text(mf.text, rules)
            if flds.get("credit_code"):
                mf.credit_code_hint = clean_credit_code(flds["credit_code"])
        except Exception as e:
            log.debug("正文抽取信用代码失败 %s: %s", mf.filename, e)

    mf.version_hint = extract_version_hint(mf.rel_path, mf.filename)


def package_key(mf: MaterialFile) -> str:
    """分组键：信用代码优先，否则企业名。都没有返回空串(将进 unknown)。"""
    if mf.credit_code_hint:
        return f"CRC:{mf.credit_code_hint}"
    if mf.company_hint:
        return f"NAME:{normalize_company_name(mf.company_hint)}"
    return ""


def group_into_packages(files: List[MaterialFile], rules: Rules) -> Tuple[List[Package], List[MaterialFile]]:
    """把文件按企业归并成申报包；无法归类的返回到 unknown 列表。"""
    groups: Dict[str, List[MaterialFile]] = {}
    unknown: List[MaterialFile] = []
    for mf in files:
        enrich_hints(mf, rules)
        # 社区取自顶层目录
        parts = [p for p in mf.rel_path.replace("\\", "/").split("/") if p]
        mf.community = parts[0] if parts else ""
        key = package_key(mf)
        if not key:
            unknown.append(mf)
            continue
        groups.setdefault(key, []).append(mf)

    packages: List[Package] = []
    for key, grp in groups.items():
        package = build_package(key, grp, rules)
        packages.append(package)
    return packages, unknown


def build_package(key: str, files: List[MaterialFile], rules: Rules) -> Package:
    """根据同一企业的文件构建申报包(含版本/历史处理)。"""
    # 选定字段来源：信用代码优先
    credit_code = ""
    company_name = ""
    if key.startswith("CRC:"):
        credit_code = key[4:]
        for f in files:
            if f.company_hint:
                company_name = f.company_hint
                break
    else:
        company_name = files[0].company_hint if files else ""
        for f in files:
            if f.credit_code_hint:
                credit_code = f.credit_code_hint
                break

    community = files[0].community if files else ""

    # 同材料多版本：保留全部，标记选中(最新)
    materials: Dict[str, List[MaterialFile]] = {}
    for f in files:
        if not f.material_type:
            continue
        materials.setdefault(f.material_type, []).append(f)

    # 历史：检测多次提交(依据版本号或不同 mtime 分桶)
    history = _build_history(files, rules)

    pkg = Package(
        package_id=f"{community}_{credit_code or company_name}".strip("_"),
        company_name=normalize_company_name(company_name),
        credit_code=credit_code,
        community=community,
        files=files,
        materials=materials,
        history=history,
        selected_mtime=_latest_mtime(files),
    )
    # 重复上传告警(同类型多份且非身份证正反面)
    _flag_duplicates(pkg, rules)
    return pkg


def _build_history(files: List[MaterialFile], rules: Rules) -> List[Dict]:
    """按版本号/更新时间构建历史记录(保留全部，标注是否为选中版本)。"""
    select_by = rules.get("versioning", "select_by", default="version_or_mtime")

    def sort_key(f: MaterialFile):
        v = _version_sort_key(f.version_hint or "") if f.version_hint else (-1,)
        return (v, _file_mtime(f.path))

    ordered = sorted(files, key=sort_key, reverse=True)
    history = []
    for idx, f in enumerate(ordered):
        history.append({
            "filename": f.filename,
            "rel_path": f.rel_path,
            "version": f.version_hint,
            "mtime": datetime.fromtimestamp(_file_mtime(f.path)).strftime("%Y-%m-%d %H:%M:%S") if _file_mtime(f.path) else "",
            "selected": idx == 0,
        })
    return history


def _latest_mtime(files: List[MaterialFile]) -> str:
    mt = max((_file_mtime(f.path) for f in files), default=0)
    if not mt:
        return ""
    return datetime.fromtimestamp(mt).strftime("%Y-%m-%d %H:%M:%S")


def _flag_duplicates(pkg: Package, rules: Rules) -> None:
    """同一材料多份(非身份证正反面)：有版本号视为多版本(INFO)，否则疑似重复上传(WARNING)。"""
    for mtype, flist in pkg.materials.items():
        if mtype == "legal_person_id":
            continue  # 正反面属正常
        if len(flist) > 1:
            has_version = any(f.version_hint for f in flist)
            level = LEVEL_INFO if has_version else LEVEL_WARNING
            code = "VERSIONED_MATERIAL" if has_version else "DUPLICATE_MATERIAL"
            note = "已按版本保留最新，其余作为历史" if has_version else "疑似重复上传，保留最新"
            for f in flist[1:]:
                f.issues.append(Issue(
                    level, code,
                    f"同一材料存在 {len(flist)} 份，{note}",
                    material_type=mtype, filename=f.filename,
                ))


def select_representative(files: List[MaterialFile]) -> Optional[MaterialFile]:
    """同一材料多版本中选代表(版本号最大/最新修改时间)。"""
    if not files:
        return None
    return sorted(files, key=lambda f: (_version_sort_key(f.version_hint or "") if f.version_hint else (-1,), _file_mtime(f.path)), reverse=True)[0]
