"""端到端流水线测试：dry-run 不落盘、归档目录正确、报告数量一致。"""
import json
from pathlib import Path

import generate_samples

CODE_ZHANG = generate_samples.valid_code("91110108MA01ABCDE")
CODE_LI = generate_samples.valid_code("91110109MA02GHJKL")
CODE_WANG = generate_samples.wrong_code("91110105MA03XYR99")
DATE = "20260621"


def test_dry_run_does_not_write_archive(sample_input, tmp_path, run_pipeline):
    out = tmp_path / "output_dry"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=True, date=DATE
    )
    rc = run_pipeline(args)
    assert rc == 0
    # 关键：dry-run 不复制文件、不生成 manifest
    date_dir = out / DATE
    assert not date_dir.exists(), "dry-run 不应生成归档目录"
    # 但应输出报告(dry-run 也输出计划与报告)
    assert (out / f"申报结果_{DATE}.json").exists()
    assert (out / f"申报汇总_{DATE}.xlsx").exists()


def test_archive_directory_structure(sample_input, tmp_path, run_pipeline):
    out = tmp_path / "output_real"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=False, date=DATE, overwrite=True
    )
    assert run_pipeline(args) == 0

    base = out / DATE
    assert (base / "manifest.json").exists()

    # 通过包归到 社区/企业目录
    zhang_dir = base / "社区A" / f"张三科技有限公司_{CODE_ZHANG}"
    assert zhang_dir.is_dir()
    names = sorted(p.name for p in zhang_dir.iterdir())
    # 按材料类型重命名 + 身份证正反面 + 多版本保留
    assert any(n.startswith("application_form") for n in names)
    assert any(n.startswith("legal_person_id_front") for n in names)
    assert any(n.startswith("legal_person_id_back") for n in names)
    assert sum(n.startswith("project_description") for n in names) == 2  # v1+v2

    # 严重问题包归到 needs_review/
    assert (base / "needs_review" / f"李四贸易有限公司_{CODE_LI}").is_dir()
    assert (base / "needs_review" / f"王五科技合伙企业_{CODE_WANG}").is_dir()

    # 未知文件归到 unknown/
    assert (base / "unknown" / "随手材料.pdf").exists()

    # 原始 input 未被破坏
    assert (sample_input / "社区A" / f"张三科技有限公司_{CODE_ZHANG}" / "申请表.xlsx").exists()


def test_report_count_consistency(sample_input, tmp_path, run_pipeline):
    out = tmp_path / "output_count"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=False, date=DATE, overwrite=True
    )
    assert run_pipeline(args) == 0

    manifest = json.loads((out / DATE / "manifest.json").read_text(encoding="utf-8"))
    result = json.loads((out / f"申报结果_{DATE}.json").read_text(encoding="utf-8"))

    # manifest 与 JSON 结果包数一致
    assert len(manifest["packages"]) == len(result["packages"]) == 3
    assert len(manifest["unknown_files"]) == len(result["unknown_files"]) == 1

    summary = result["summary"]
    # 数量与实际状态对得上
    statuses = [p["status"] for p in manifest["packages"]]
    assert summary["total_packages"] == len(statuses) == 3
    assert summary["passed"] == statuses.count("passed") == 1
    assert summary["needs_review"] == statuses.count("needs_review") == 2
    assert summary["unknown_files"] == 1
    # JSON 结果汇总与 manifest 派生一致
    assert summary["total_packages"] == result["summary"]["total_packages"]


def test_company_filter_processes_single(sample_input, tmp_path, run_pipeline):
    out = tmp_path / "output_filter"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=False, date=DATE, overwrite=True, company="张三"
    )
    assert run_pipeline(args) == 0
    manifest = json.loads((out / DATE / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["packages"]) == 1
    assert manifest["packages"][0]["company_name"] == "张三科技有限公司"


def test_resilient_to_bad_file(tmp_path, run_pipeline, rules):
    """单个异常文件不应中断整个批次。"""
    import shutil
    src = tmp_path / "input"
    # 复制一份样例
    import generate_samples as gs
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        gs.build_samples(src)
    # 放入一个无法解析的损坏文件(空内容的 pdf)
    bad = src / "社区A" / f"张三科技有限公司_{CODE_ZHANG}" / "损坏文件.pdf"
    bad.write_bytes(b"\x00\x01\x02not a real pdf")
    out = tmp_path / "output_bad"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        src, out, dry_run=False, date=DATE, overwrite=True
    )
    # 批次不应因单文件异常而退出非零
    assert run_pipeline(args) == 0


def test_date_arg_supports_dash_format(sample_input, tmp_path, run_pipeline):
    """--date YYYY-MM-DD 应自动归一化到 YYYYMMDD。"""
    from automate import _normalize_date_arg
    assert _normalize_date_arg("2026-06-21") == "20260621"
    assert _normalize_date_arg("20260621") == "20260621"
    assert _normalize_date_arg("2026/06/21") == "20260621"

    # 实际流水线中用 YYYY-MM-DD 日期，归档目录应是 YYYYMMDD 形式
    out = tmp_path / "output_date"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=False, date="2026-06-21", overwrite=True
    )
    assert run_pipeline(args) == 0
    assert (out / "20260621" / "manifest.json").exists()
    assert (out / "申报结果_20260621.json").exists()


def test_community_filter_also_filters_unknown(sample_input, tmp_path, run_pipeline):
    """按社区过滤时，unknown 文件也要按社区过滤，不能混入其他社区的。"""
    out = tmp_path / "output_comm"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        sample_input, out, dry_run=False, date=DATE, overwrite=True, community="社区B"
    )
    assert run_pipeline(args) == 0
    manifest = json.loads((out / DATE / "manifest.json").read_text(encoding="utf-8"))
    # 社区B下的企业只有王五
    assert {p["community"] for p in manifest["packages"]} == {"社区B"}
    # 随手材料.pdf 在社区A根目录下，社区过滤后应该只剩社区B的 unknown(如有)
    unknown_communities = {u.get("community", "") for u in manifest["unknown_files"]}
    assert "社区A" not in unknown_communities


def test_packaging_from_content_company_name(tmp_path, run_pipeline, rules):
    """附件散落在无企业名的目录时，从正文中抽取企业名用于归包。"""
    import io, contextlib, generate_samples as gs

    src = tmp_path / "input"
    with contextlib.redirect_stdout(io.StringIO()):
        gs.build_samples(src)

    # 在社区A下创建一个"乱放"的文件，没有企业目录，但内容含企业名
    bad_dir = src / "社区A" / "杂项"
    bad_dir.mkdir(parents=True, exist_ok=True)
    stray_docx = bad_dir / "杂项材料.txt"
    # 内容中含"企业名称：张三科技有限公司"与信用代码，应被归入张三
    stray_docx.write_text(
        "企业名称：张三科技有限公司\n"
        f"统一社会信用代码：{CODE_ZHANG}\n"
        "项目说明：这是个随意丢在杂项目录里的材料\n",
        encoding="utf-8",
    )

    out = tmp_path / "output_content"
    args = __import__("tests.conftest", fromlist=["make_args"]).make_args(
        src, out, dry_run=False, date=DATE, overwrite=True, company="张三"
    )
    assert run_pipeline(args) == 0
    manifest = json.loads((out / DATE / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["packages"]) == 1
    pkg = manifest["packages"][0]
    assert pkg["company_name"] == "张三科技有限公司"
    # 散落在杂项目录里的文件，应被归到张三名下
    filenames = [f["filename"] for f in pkg["files"]]
    assert "杂项材料.txt" in filenames
