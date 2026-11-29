from pathlib import Path

import check_no_comments


def test_flags_comments_and_suppressions(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text('x = "# not a comment"\ny = 1  # type: ignore\n# note\n')
    assert check_no_comments.comment_lines(src / "a.py") == [2, 3]
    assert check_no_comments.main(["prog", str(tmp_path)]) == 1


def test_shebang_is_allowed_and_extensionless_scripts_are_checked(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    tool = scripts / "tool"
    tool.write_text("#!/usr/bin/env python3\nprint(1)\n")
    assert check_no_comments.python_files(tmp_path) == [tool]
    assert check_no_comments.main(["prog", str(tmp_path)]) == 0
