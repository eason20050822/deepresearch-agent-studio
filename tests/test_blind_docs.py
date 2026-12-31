"""Spot broken deep links before they silently open the first case on Pages."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from backend.eval.v3.data import ROOT
from scripts.export_demo import DEFAULT


def links():
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        for target in re.findall(r"\]\(([^)\n]+)\)", path.read_text(encoding="utf8")):
            yield path, target.removeprefix("<").removesuffix(">")


def test_local_doc_links_resolve_with_exact_case():
    for path, target in links():
        url = urlsplit(target)
        if url.scheme or url.netloc or not url.path:
            continue
        file = (path.parent / unquote(url.path)).resolve()
        assert file.is_relative_to(ROOT) and file.exists(), (path, target)
        # The build host may be Windows. GitHub paths are case sensitive.
        spelled = Path(unquote(url.path)).parts
        cursor = path.parent
        for part in spelled:
            if part == "..":
                cursor = cursor.parent
                continue
            assert part in {child.name for child in cursor.iterdir()}, (path, target)
            cursor /= part


def test_blind_links_target_real_claims_trials_and_requests():
    data = json.loads((DEFAULT / "blind.json").read_bytes())
    tutorial = json.loads((DEFAULT / "blind-tutorial.json").read_bytes())
    cases = {row["id"]: row for row in data["cases"]}
    examples = {row["id"]: row for row in [*tutorial["scenarios"], tutorial["exercise"]]}
    covered = set()
    for path, target in links():
        url = urlsplit(target)
        if "lab=blind" not in url.fragment:
            continue
        route, _, query = url.fragment.partition("?")
        assert route == "/eval", (path, target)
        assert (url.scheme, url.netloc, url.path) in {
            ("https", "eason20050822.github.io", "/deepresearch-agent-studio/"),
            ("http", "127.0.0.1:5173", "/"),
        }, (path, target)
        parts = parse_qsl(query, strict_parsing=True, keep_blank_values=True)
        p = dict(parts)
        assert len(parts) == len(p) and p.pop("lab") == "blind", (path, target)
        view = p.pop("view", "audit")
        case = p.pop("case", None)
        if case == "demo":
            assert view == "audit"
            row = examples[p.pop("example", "all")]
        elif case:
            row = cases[case]
            if path.name == "BLIND_V3_REPORT.md":
                covered.add(case)
        else:
            assert view == "pairs", (path, target)
        if view == "pairs":
            assert p.pop("metric", "accuracy") in data["summary"]["arms"]["D"]["metrics"]
            assert p.pop("filter", "") in {"", "miss", "change", *data["summary"]["families"]}
        elif view == "calls":
            trial = row["arms"][p.pop("arm", "D")]
            assert 1 <= int(p.pop("call", "1")) <= trial["requests"], (path, target)
        else:
            assert view == "audit"
        if "claim" in p:
            assert view in {"audit", "calls"}, (path, target)
            claim = p.pop("claim")
            assert claim in {s["id"] for s in row["graph"]["sentences"]}
            if "proof" in p:
                proof = p.pop("proof")
                assert any(
                    edge["claim"] == claim and edge["evidence"].split(":")[0] == proof
                    for edge in row["graph"]["edges"]
                ), (path, target)
        assert not p, (path, target, p)
    assert covered == cases.keys()
