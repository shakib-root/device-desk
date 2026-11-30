import json
import subprocess
import sys
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parent.parent / ".semgrep"
SEMGREP = Path(sys.executable).parent / "semgrep"


def findings(root: Path) -> list[dict[str, str]]:
    result = subprocess.run(
        [str(SEMGREP), "scan", "--config", str(RULES), "--json", "--metrics=off", "-q", "."],
        capture_output=True,
        text=True,
        check=False,
        cwd=root,
    )
    report = json.loads(result.stdout)
    return [
        {"rule": hit["check_id"].split(".")[-1], "path": hit["path"]} for hit in report["results"]
    ]


@pytest.mark.parametrize("name", ["fly.toml", "Dockerfile", ".github/workflows/deploy.yml"])
def test_deploy_config_naming_the_test_login_setting_is_flagged(tmp_path: Path, name: str) -> None:
    config = tmp_path / name
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[env]\nDEVICEDESK_TEST_LOGIN = '1'\n", encoding="utf-8")

    hits = findings(tmp_path)

    assert [hit["rule"] for hit in hits] == ["test-login-in-deploy-config"]


def test_deploy_config_without_the_test_login_setting_is_clean(tmp_path: Path) -> None:
    (tmp_path / "fly.toml").write_text("[env]\nDEVICEDESK_ENV = 'production'\n", encoding="utf-8")

    assert findings(tmp_path) == []


def test_source_outside_the_settings_module_may_not_name_the_test_login_setting(
    tmp_path: Path,
) -> None:
    feature = tmp_path / "src" / "devicedesk" / "web"
    feature.mkdir(parents=True)
    (feature / "_app.py").write_text('NAME = "DEVICEDESK_TEST_LOGIN"\n', encoding="utf-8")
    (feature / "_settings.py").write_text('NAME = "DEVICEDESK_TEST_LOGIN"\n', encoding="utf-8")

    hits = findings(tmp_path)

    assert [(hit["rule"], hit["path"]) for hit in hits] == [
        ("test-login-setting-outside-settings", "src/devicedesk/web/_app.py")
    ]
