from devdriver import evidence, jsonv


def manifest(*items: dict[str, jsonv.JSON]) -> jsonv.JSON:
    return {"items": list(items)}


def shot(path: str, viewport: str) -> dict[str, jsonv.JSON]:
    return {"kind": "screenshot", "path": path, "viewport": viewport, "note": ""}


def test_classify() -> None:
    assert evidence.classify(["src/devicedesk/web/templates/plan.html"]) == "ui"
    assert evidence.classify(["src/devicedesk/layout/data/layout.yaml"]) == "ui"
    assert evidence.classify(["layout/drawings/hall.svg", "README.md"]) == "ui"
    assert evidence.classify(["src/devicedesk/booking/_rules.py"]) == "code"
    assert evidence.classify(["docs/process/evidence.md", ".claude/skills/x/SKILL.md"]) == "docs"
    assert evidence.classify([".claude/skills/verify-devicedesk/references/a.html"]) == "docs"
    assert evidence.classify(["verification/verify-devicedesk/references/a.html"]) == "docs"
    assert evidence.classify(["verification/verify-devicedesk/references/x.json"]) == "docs"
    assert evidence.classify([]) == "code"


def test_docs_need_no_evidence() -> None:
    assert evidence.problems(None, "docs", set()) == []


def test_ui_needs_both_viewports() -> None:
    found = evidence.problems(manifest(shot("a.png", "desktop")), "ui", {"a.png"})
    assert len(found) == 1
    assert "phone" in found[0]


def test_complete_ui_evidence_passes() -> None:
    items = manifest(
        shot("a.png", "desktop"),
        shot("b.png", "phone"),
        {"kind": "state-diff", "path": "s.json", "viewport": None, "note": ""},
    )
    assert evidence.problems(items, "ui", {"a.png", "b.png", "s.json"}) == []


def test_missing_files_and_bad_kinds_are_reported() -> None:
    items = manifest({"kind": "video", "path": "gone.mp4", "viewport": None, "note": ""})
    found = evidence.problems(items, "code", set())
    assert len(found) == 2


def test_empty_or_malformed_manifest_fails() -> None:
    assert evidence.problems({"items": []}, "code", set())
    assert evidence.problems({"nope": 1}, "code", set())
