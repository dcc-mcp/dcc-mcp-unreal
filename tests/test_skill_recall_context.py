"""Regression gate ensuring every shipped SKILL.md declares RecallContext metadata."""

from __future__ import annotations

from pathlib import Path

import yaml
from dcc_mcp_core import parse_skill_md

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT_SKILLS_DIR = REPO_ROOT / "skills"
PACKAGED_SKILLS_DIR = REPO_ROOT / "src" / "dcc_mcp_unreal" / "skills"

EXPECTED_ROOT_SKILLS = {"reference-to-dcc"}
EXPECTED_PACKAGED_SKILLS = {
    "unreal-actors",
    "unreal-ai",
    "unreal-assets",
    "unreal-automation",
    "unreal-automotive-rain-film",
    "unreal-blueprints",
    "unreal-build-package",
    "unreal-canvas",
    "unreal-chaos",
    "unreal-cinematics",
    "unreal-fab-assets",
    "unreal-geometry-script",
    "unreal-geospatial-pcg-table",
    "unreal-hair",
    "unreal-level",
    "unreal-modeling",
    "unreal-materials",
    "unreal-metasound",
    "unreal-niagara",
    "unreal-official-mcp",
    "unreal-pcg",
    "unreal-pcg-graph",
    "unreal-pcg-pathfinding",
    "unreal-pie",
    "unreal-playtest-agent",
    "unreal-procedural",
    "unreal-project-config",
    "unreal-runtime",
    "unreal-umg",
}

RECALL_CONTEXT_FIELDS = ("app_type", "domain", "workflow_stage", "task_category")
VALID_TASK_CATEGORIES = frozenset({"query", "mutate", "export", "import", "diagnose", "verify", "automate"})


def _parse_frontmatter(skill_md: Path) -> dict:
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---"), skill_md
    end = text.find("\n---", 3)
    assert end != -1, skill_md
    data = yaml.safe_load(text[3:end])
    assert isinstance(data, dict), skill_md
    return data


def test_all_skills_declare_complete_recall_context() -> None:
    root_dirs = sorted(p.parent for p in ROOT_SKILLS_DIR.glob("*/SKILL.md"))
    packaged_dirs = sorted(p.parent for p in PACKAGED_SKILLS_DIR.glob("*/SKILL.md"))

    assert {p.name for p in root_dirs} == EXPECTED_ROOT_SKILLS
    assert {p.name for p in packaged_dirs} == EXPECTED_PACKAGED_SKILLS

    skill_dirs = root_dirs + packaged_dirs
    assert len(skill_dirs) == 30

    for skill_dir in skill_dirs:
        skill_md = skill_dir / "SKILL.md"
        frontmatter = _parse_frontmatter(skill_md)
        dcc_mcp = frontmatter.get("metadata", {}).get("dcc-mcp", {})
        raw_recall = dcc_mcp.get("recall-context")
        assert isinstance(raw_recall, dict), (skill_md, "missing metadata.dcc-mcp.recall-context")

        expected_app_type = "any" if skill_dir.parent == ROOT_SKILLS_DIR else "unreal"
        for field in RECALL_CONTEXT_FIELDS:
            value = raw_recall.get(field)
            assert isinstance(value, str) and value.strip(), (skill_md, field, raw_recall)
        assert raw_recall["app_type"] == expected_app_type, (skill_md, raw_recall)
        assert raw_recall["task_category"] in VALID_TASK_CATEGORIES, (skill_md, raw_recall)

        parsed = parse_skill_md(str(skill_dir))
        assert parsed is not None, skill_dir
        assert parsed.validate() == [], (skill_dir, parsed.validate())
        parsed_recall = parsed.metadata.get("dcc-mcp.recall-context")
        assert isinstance(parsed_recall, dict), (skill_dir, parsed.metadata)
        for field in RECALL_CONTEXT_FIELDS:
            value = parsed_recall.get(field)
            assert isinstance(value, str) and value.strip(), (skill_dir, field, parsed_recall)
            assert value == raw_recall[field], (skill_dir, field, value, raw_recall[field])
