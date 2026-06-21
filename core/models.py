"""核心数据模型：所有模块共享的数据结构，支持 JSON 序列化以便生成 manifest/报告。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

# ---- 常量：材料类型键(与 rules.yaml 对应) ----
T_APPLICATION_FORM = "application_form"
T_BUSINESS_LICENSE = "business_license"
T_LEGAL_PERSON_ID = "legal_person_id"
T_COMMITMENT_LETTER = "commitment_letter"
T_PROJECT_DESCRIPTION = "project_description"
T_BANK_ACCOUNT = "bank_account"

ALL_MATERIAL_TYPES = [
    T_APPLICATION_FORM,
    T_BUSINESS_LICENSE,
    T_LEGAL_PERSON_ID,
    T_COMMITMENT_LETTER,
    T_PROJECT_DESCRIPTION,
    T_BANK_ACCOUNT,
]

# ---- 问题等级 ----
LEVEL_ERROR = "error"      # 严重 -> needs_review
LEVEL_WARNING = "warning"  # 待补正 -> pending
LEVEL_INFO = "info"        # 提示

# ---- 申报包状态 ----
STATUS_PASSED = "passed"          # 通过
STATUS_PENDING = "pending"        # 待补正
STATUS_NEEDS_REVIEW = "needs_review"  # 需人工复核


@dataclass
class Issue:
    level: str
    code: str
    message: str
    material_type: Optional[str] = None
    field: Optional[str] = None
    filename: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def worst_level(levels: List[str]) -> Optional[str]:
    """返回最严重的等级。"""
    if LEVEL_ERROR in levels:
        return LEVEL_ERROR
    if LEVEL_WARNING in levels:
        return LEVEL_WARNING
    if LEVEL_INFO in levels:
        return LEVEL_INFO
    return None


@dataclass
class MaterialFile:
    path: str
    rel_path: str           # 相对 input 根目录
    filename: str
    stem: str
    ext: str
    size: int
    community: str = ""     # 由顶层目录推断
    company_hint: str = ""  # 由路径/文件名推断的企业名
    credit_code_hint: str = ""
    material_type: Optional[str] = None
    confidence: float = 0.0
    text: str = ""
    ocr_used: bool = False
    version_hint: Optional[str] = None
    side: Optional[str] = None   # 身份证: front / back
    issues: List[Issue] = field(default_factory=list)
    recognized_by: str = ""     # filename / text / ocr / content

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("text", None)  # manifest 不落全量文本，避免体积过大
        d["issues"] = [i.to_dict() if isinstance(i, Issue) else i for i in self.issues]
        d["text_length"] = len(self.text or "")
        return d


@dataclass
class Package:
    package_id: str
    company_name: str
    credit_code: str
    community: str
    files: List[MaterialFile] = field(default_factory=list)
    materials: Dict[str, List[MaterialFile]] = field(default_factory=dict)
    extracted_fields: Dict[str, Any] = field(default_factory=dict)
    validation_issues: List[Issue] = field(default_factory=list)
    status: str = STATUS_NEEDS_REVIEW
    archive_path: Optional[str] = None
    history: List[Dict[str, Any]] = field(default_factory=list)  # 历史版本
    selected_mtime: Optional[str] = None
    processing_time: Optional[str] = None

    @property
    def all_issues(self) -> List[Issue]:
        """合并文件级与包级校验问题。"""
        out: List[Issue] = []
        for f in self.files:
            out.extend(f.issues)
        out.extend(self.validation_issues)
        return out

    def compute_status(self) -> str:
        levels = [i.level for i in self.all_issues]
        worst = worst_level(levels)
        if worst == LEVEL_ERROR:
            return STATUS_NEEDS_REVIEW
        if worst == LEVEL_WARNING:
            return STATUS_PENDING
        return STATUS_PASSED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "package_id": self.package_id,
            "company_name": self.company_name,
            "credit_code": self.credit_code,
            "community": self.community,
            "status": self.status,
            "archive_path": self.archive_path,
            "selected_mtime": self.selected_mtime,
            "processing_time": self.processing_time,
            "materials": {
                k: [f.to_dict() for f in v] for k, v in self.materials.items()
            },
            "files": [f.to_dict() for f in self.files],
            "extracted_fields": self.extracted_fields,
            "validation_issues": [i.to_dict() for i in self.validation_issues],
            "history": self.history,
        }


@dataclass
class BatchSummary:
    date: str
    total_packages: int = 0
    passed: int = 0
    pending: int = 0
    needs_review: int = 0
    unknown_files: int = 0
    total_files_scanned: int = 0
    error_count: int = 0
    dry_run: bool = False
    processed_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
