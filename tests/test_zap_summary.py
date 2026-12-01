"""ZAP JSON report -> CI log summary with URLs, out-of-scope marking and gate."""
import json
import subprocess  # nosec B404 - runs the repo script under test
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "zap_summary.py"
RULES = REPO / ".github" / "zap-rules.tsv"
BASE = "http://127.0.0.1:8765"


def alert(pluginid, risk, name, *paths):
    return {"pluginid": pluginid, "riskcode": str(risk), "name": name,
            "instances": [{"uri": BASE + p} for p in paths]}


def run(tmp_path, *alerts, rules=RULES) -> subprocess.CompletedProcess:
    f = tmp_path / "zap-report.json"
    f.write_text(json.dumps({"site": [{"alerts": list(alerts)}]}))
    args = [sys.executable, str(SCRIPT), str(f)] + ([str(rules)] if rules else [])
    return subprocess.run(args, capture_output=True, text=True, check=False)  # nosec B603


def test_markdown_skill_endpoints_are_out_of_scope_for_100001(tmp_path):
    r = run(tmp_path, alert("100001", 1, "Unexpected Content-Type was returned",
                            "/skills/orchestrator", "/skills/orchestrator/"))
    assert r.returncode == 0
    assert ("risk=1 [100001] Unexpected Content-Type was returned: out of scope (zap-rules.tsv): "
            f"{BASE}/skills/orchestrator, {BASE}/skills/orchestrator/") in r.stdout
    assert "OK: no medium or higher ZAP alerts" in r.stdout


def test_100001_on_other_paths_stays_in_scope(tmp_path):
    r = run(tmp_path, alert("100001", 1, "Unexpected Content-Type was returned", "/health"))
    assert f"risk=1 [100001] Unexpected Content-Type was returned: {BASE}/health" in r.stdout
    assert "out of scope" not in r.stdout


def test_out_of_scope_is_per_plugin(tmp_path):
    r = run(tmp_path, alert("90004", 2, "Spectre", "/skills/orchestrator"))
    assert r.returncode == 1
    assert f"::error title=ZAP risk 2 Spectre::{BASE}/skills/orchestrator" in r.stdout


def test_medium_alert_fails_and_low_passes(tmp_path):
    assert run(tmp_path, alert("10020", 2, "Clickjacking", "/skills")).returncode == 1
    assert run(tmp_path, alert("10049", 0, "Non-Storable Content", "/skills")).returncode == 0


def test_urls_are_capped(tmp_path):
    r = run(tmp_path, alert("10049", 0, "Non-Storable", "/a", "/b", "/c", "/d", "/e"))
    assert f"{BASE}/c (+2 more)" in r.stdout
    assert f"{BASE}/d" not in r.stdout


def test_works_without_rules_file(tmp_path):
    r = run(tmp_path, alert("100001", 1, "Unexpected", "/skills/orchestrator"), rules=None)
    assert r.returncode == 0
    assert f"risk=1 [100001] Unexpected: {BASE}/skills/orchestrator" in r.stdout


def test_missing_report_is_error(tmp_path):
    r = subprocess.run(  # nosec B603 - fixed args
        [sys.executable, str(SCRIPT), str(tmp_path / "nope.json")],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode == 1
    assert "::error title=ZAP report or rules missing or unreadable::" in r.stdout
