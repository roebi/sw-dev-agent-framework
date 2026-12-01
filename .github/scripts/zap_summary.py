"""
Summarise a ZAP JSON report (zap-api-scan.py -J) for the CI log and gate on it.

Every alert is printed with its risk, plugin id and the URLs it was found on.
Instances whose URL matches an OUTOFSCOPE line for that plugin in the ZAP rules
file (zap-api-scan.py -c) are marked "out of scope", as ZAP itself treats them,
and do not count for the gate. In-scope alerts with risk medium or higher become
GitHub error annotations and make the script exit 1.

Usage: python zap_summary.py zap-report.json [zap-rules.tsv]
Exit code 1 on in-scope medium-or-higher alerts or a missing/unreadable report.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

MEDIUM = 2
MAX_URLS = 3


def _escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def out_of_scope(rules_text: str) -> dict[str, list[re.Pattern]]:
    """OUTOFSCOPE URL patterns per plugin id from a ZAP rules file (tab separated)."""
    scopes: dict[str, list[re.Pattern]] = {}
    for line in rules_text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1].strip() == "OUTOFSCOPE":
            scopes.setdefault(parts[0].strip(), []).append(re.compile(parts[2].strip()))
    return scopes


def alerts(report: dict) -> list[dict]:
    return [a for site in report.get("site") or [] for a in site.get("alerts") or []]


def split_instances(alert: dict, scopes: dict[str, list[re.Pattern]]) -> tuple[list[str], list[str]]:
    """(in-scope URLs, out-of-scope URLs) of one alert."""
    patterns = scopes.get(str(alert.get("pluginid", "")), [])
    inside, outside = [], []
    for inst in alert.get("instances") or []:
        uri = inst.get("uri", "")
        (outside if any(p.match(uri) for p in patterns) else inside).append(uri)
    return inside, outside


def _urls(uris: list[str]) -> str:
    more = f" (+{len(uris) - MAX_URLS} more)" if len(uris) > MAX_URLS else ""
    return ", ".join(uris[:MAX_URLS]) + more


def main(argv: list[str]) -> int:
    try:
        report = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        scopes = out_of_scope(Path(argv[2]).read_text(encoding="utf-8")) if len(argv) > 2 else {}
    except (OSError, ValueError) as exc:
        print(f"::error title=ZAP report or rules missing or unreadable::{_escape(str(exc))}")
        return 1
    bad = 0
    for a in alerts(report):
        risk = int(a.get("riskcode", 0))
        head = f"risk={risk} [{a.get('pluginid', '?')}] {a.get('name', '?')}"
        inside, outside = split_instances(a, scopes)
        if inside:
            print(f"{head}: {_urls(inside)}")
        if outside:
            print(f"{head}: out of scope (zap-rules.tsv): {_urls(outside)}")
        if risk >= MEDIUM and inside:
            bad += 1
            print(f"::error title=ZAP risk {risk} {a.get('name', '?')}::{_escape(_urls(inside))}")
    if bad:
        print(f"FAIL: {bad} ZAP alert(s) with risk medium or higher")
        return 1
    print("OK: no medium or higher ZAP alerts")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
