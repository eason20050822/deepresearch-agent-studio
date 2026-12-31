"""核对对外发布的投影、来源、覆盖证书和离线包，不依赖外部服务。"""

import hashlib
import io
import itertools
import json
from collections import Counter
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from backend.eval.real_eval import digest
from backend.eval.v3.data import DATA, ROOT
from scripts.blind_export import blind_bundle, tutorial
from scripts.check_standalone import BASENAME, Reader, inspect_zip
from scripts.export_demo import DEFAULT, _encode
from scripts.report_blind_v3 import check_source_bytes, report, sources


def read(file: str):
    return json.loads((DATA / file).read_bytes())


def test_sealed_files_and_source_links():
    result = read("results.json")
    lineage = result["lineage"]
    assert lineage["freeze"] == "0d422ab9b4fb07195d4f95c3f91f799cd27bda70"
    assert lineage["seal"] == "03eeec2b9731ffb2287212789f3742883788163e"
    assert lineage["manifest"] == "af993a4f8571f9a5ece543ccab1c7e2c71742a9794826caacdcc8d7ca2483296"
    assert set(lineage["inputs"]) == {"gold.json", "corpus.json", "sources.json", "questions.json"}
    for name, expected in lineage["inputs"].items():
        raw = (DATA / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected
    docs = read("corpus.json")
    locations = read("sources.json")
    assert len({c["url"].split("#")[0] for c in docs}) == 43
    assert len(docs) == len(locations) == 88
    assert {s["document"] for s in locations if not s["source_sha256"]} == {"card17", "card38"}
    links = sources()
    for card in docs:
        assert card["url"] in links
        assert all(p in links for p in card["paragraphs"])
    for name, text in [("BLIND_V3_SOURCES.md", links), ("BLIND_V3_REPORT.md", report())]:
        assert (ROOT / "docs" / name).read_text(encoding="utf-8") == text


def test_partial_source_directory_never_accepted_as_all_verified(tmp_path):
    (tmp_path / "irrelevant.bin").write_bytes(b"unrelated")
    with pytest.raises(ValueError, match="42"):
        check_source_bytes(tmp_path)


async def test_public_assets_match_every_trial_and_call():
    bundle = await blind_bundle()
    assert set(bundle) == {"blind", "blind-calls", "blind-tutorial"}
    for name, body in bundle.items():
        assert _encode(body) == (DEFAULT / f"{name}.json").read_text(encoding="utf-8")
    data, logs = bundle["blind"], bundle["blind-calls"]
    assert data["records_sha256"] == logs["records_sha256"]
    assert len(data["cases"]) == len(logs["calls"]) == 24
    assert data["tasks"] == 96
    ids = set()
    for row in data["cases"]:
        raw = read("raw/" + row["id"] + ".json")
        assert row["raw_sha256"] == digest(raw)
        assert row["question"] == raw["question"]
        assert row["graph"] == raw["arms"]["D"]["graph"]
        assert len(logs["calls"][row["id"]]["A"]) == 1
        for arm, item in row["arms"].items():
            original = raw["arms"][arm]
            calls = logs["calls"][row["id"]][arm]
            assert original == {
                **{k: v for k, v in item.items() if k != "score"},
                "calls": calls,
                **({"graph": row["graph"]} if arm == "D" else {}),
            }
            for call in calls:
                response = call["response"]
                assert response["id"] not in ids
                ids.add(response["id"])
                assert response["timings"]["cache_n"] == 0
                assert response["usage"]["prompt_tokens_details"]["cached_tokens"] == 0
                request = json.dumps(call["request"], ensure_ascii=False)
                assert all(
                    name not in request
                    for name in ("counter_total", "gold.json", "expected_behavior")
                )
        assert not ({"calls", "tokens", "wall_ms"} & (row["repeat"].keys() | row["shadow"].keys()))
    assert len(ids) == data["requests"]


def assert_witness(graph: dict) -> None:
    cut = graph["cut"]
    refs = {p["id"]: p for p in graph["evidence"]}
    targets = {s["id"] for s in graph["sentences"] if s["label"] != "INSUFFICIENT"}
    assert {n["id"] for n in cut["obligations"]} == targets
    support = {k: set() for k in targets}
    for edge in graph["edges"]:
        proof = refs[edge["evidence"]]
        assert edge["quote"].rstrip("。") in proof["text"]
        assert proof["initial"] or proof["hunted"]
        if edge["claim"] in targets and edge["relation"] == "SUPPORTS":
            support[edge["claim"]].add(edge["evidence"])
    for ob in cut["obligations"]:
        assert set(ob["candidates"]) == support[ob["id"]]
    for sentence in graph["sentences"]:
        if sentence["id"] in targets:
            assert set(sentence["refs"]) <= support[sentence["id"]]
            assert len(sentence["refs"]) == 1
        else:
            assert sentence["refs"] == []
    # 穷举档案中实际小图的所有同尺寸解，独立核对最少段数与必选交集。
    pool = sorted(set().union(*support.values()))
    for count in range(len(pool) + 1):
        solutions = [
            set(combo)
            for combo in itertools.combinations(pool, count)
            if all(needs.intersection(combo) for needs in support.values())
        ]
        if solutions:
            assert count == cut["size"]
            assert set(cut["selected"]) in solutions
            assert set(cut["in_every_minimum"]) == set.intersection(*solutions)
            assert set(cut["redundant"]) == set(pool) - set(cut["selected"])
            break
    else:
        pytest.fail("实际报告中有声明未被证据覆盖")
    assert set(cut["essential"]) == {next(iter(s)) for s in support.values() if len(s) == 1}


def test_graph_certificate_and_probe_budget_per_question():
    for row in read("results.json")["cases"]:
        trial = read("raw/" + row["id"] + ".json")["arms"]["D"]
        graph = trial["graph"]
        if graph is None:
            assert trial["failed"] and not row["arms"]["D"]["score"]["passed"]
            continue
        assert_witness(graph)
        assert set(trial["refs"]) == set(graph["cut"]["selected"])
        same = row["repeat"]["searches"]
        repeated = [q for q in same if q["agent"] == "Repeat"]
        assert len(repeated) == len(graph["queries"])
        for i in range(graph["seed_count"]):
            owner = graph["drafts"][i]["id"]
            assert Counter(q["direction"] for q in graph["queries"] if owner in q["drafts"]) == {
                "opposite": 1,
                "latest": 1,
                "exception": 1,
            }
        assert Counter((q["top_k"], q["mode"]) for q in repeated) == Counter(
            (q["top_k"], q["mode"]) for q in graph["queries"]
        )


async def test_teaching_demo_uses_real_audit_without_measured_claims():
    samples = await tutorial()
    assert json.loads((DEFAULT / "blind-tutorial.json").read_bytes()) == samples
    assert "requests" not in samples and "summary" not in samples
    for scenario in samples["scenarios"]:
        assert_witness(scenario["graph"])
    full = samples["scenarios"][0]["graph"]
    assert set(full["labels"]) == {"VERIFIED", "CONTESTED", "SCOPE_LIMITED", "INSUFFICIENT"}
    assert {e["relation"] for e in full["edges"]} == {
        "SUPPORTS",
        "CONTRADICTS",
        "SCOPE_MISMATCH",
        "OUTDATED",
    }


@pytest.mark.parametrize("extra,content", [(True, b"html"), (False, b"other"), (False, b"data")])
def test_archive_with_extra_or_different_content_fails(extra: bool, content: bytes):
    blob = io.BytesIO()
    with ZipFile(blob, "w", compression=ZIP_DEFLATED) as z:
        z.writestr(BASENAME + ".html", content)
        if extra:
            z.writestr("sidecar.js", "")
    with pytest.raises(ValueError):
        inspect_zip(b"html", blob.getvalue())


@pytest.mark.parametrize(
    "injection",
    [
        "<script>fail()</script>",
        '<script type="module" src="neighbor.js"></script>',
        '<script type="application/json" id="demo-case">{}</script>' * 2,
        '<script type="module"></script>' * 2,
    ],
)
def test_standalone_rejects_extra_scripts_and_duplicate_payloads(injection: str):
    with pytest.raises(ValueError):
        Reader().feed(injection)


@pytest.mark.parametrize(
    "latest,year,value", [("最新", "2023年", "22"), ("截至2022年", "2022年", "12")]
)
async def test_copy_paste_example_in_audit_guide(latest, year, value):
    from backend.claims.manual import ReviewPacket, audit_packet

    markdown = (ROOT / "docs/CLAIM_AUDIT.md").read_text(encoding="utf-8")
    example = json.loads(markdown.split("```json\n")[1].split("```")[0])
    exercise = example["question"].replace("最新", latest)
    packet = ReviewPacket.model_validate({**example, "question": exercise})
    body = await audit_packet(packet)
    final = body["graph"]["sentences"]
    assert len(final) == 1
    assert final[0]["atom"]["period"] == year
    assert final[0]["atom"]["value"] == value
    assert_witness(body["graph"])


async def test_cover_practice_checks_all_64_subsets_without_model_or_blind_data():
    from backend.claims.manual import ReviewPacket, audit_packet

    sample = (await tutorial())["exercise"]
    path = ROOT / "examples/cover_exercise.json"
    assert json.loads(path.read_bytes()) == sample["packet"]
    recomputed = await audit_packet(ReviewPacket.model_validate(sample["packet"]))
    assert recomputed["graph"] == sample["graph"]
    g = sample["graph"]
    assert_witness(g)
    c = g["cut"]
    assert len(c["obligations"]) == 7 and len(g["evidence"]) == 6
    pool = {p["id"] for p in g["evidence"]}
    assert all("虚构" in p["source"] for p in g["evidence"])
    groups = [set(n["candidates"]) for n in c["obligations"]]
    # 从每条边反向求支持集合，枚举 2^6 个组合，而不调用求解器。
    solutions = {}
    for size in range(len(pool) + 1):
        for choice in itertools.combinations(sorted(pool), size):
            solutions[choice] = sum(not set(choice).isdisjoint(links) for links in groups)
    assert len(solutions) == 64
    feasible = [set(p) for p, count in solutions.items() if count == 7]
    assert min(map(len, feasible)) == c["size"] == 3
    minimizers = [p for p in feasible if len(p) == c["size"]]
    assert minimizers == [set(c["selected"])]
    assert set(c["in_every_minimum"]) == set.intersection(*minimizers)
    assert set(c["essential"]) == set.intersection(*feasible) == {"source6:p1:c1"}
    assert c["fragile"] == ["s7"]
    assert min(len(p) for p in feasible if "source2:p1:c1" not in p) == 4
    assert min(len(p) for p in feasible if "source1:p1:c1" in p) == 4
    assert set(c["removed_citations"]) == set(c["redundant"])
    assert set(sample["refs"]) == set(c["selected"])


def test_supplement_matches_only_unpinned_sources_and_is_outside_inference(tmp_path):
    from scripts.report_blind_v3 import supplement_note

    receipt = json.loads((ROOT / "docs/BLIND_V3_SUPPLEMENT.json").read_bytes())
    cards = json.loads((DEFAULT / "blind.json").read_bytes())["cards"]
    assert receipt["stage"] == "post_hoc"
    assert set(receipt["cards"]) == {k for k, v in cards.items() if v.get("supplement")}
    assert set(receipt["cards"]) == {"card17", "card38"}
    for uid in receipt["cards"]:
        assert cards[uid]["supplement"] == receipt
        assert cards[uid]["citation"]["source_sha256"] == ""
    doc = supplement_note()
    assert receipt["url"] in doc and receipt["sha256"] in doc
    assert receipt["sha256"] not in (DEFAULT / "blind-calls.json").read_text(encoding="utf8")
    assert receipt["url"] not in (DATA / "corpus.json").read_text(encoding="utf8")
    invalid = tmp_path / "not_the_report.pdf"
    invalid.write_bytes(b"not the report")
    with pytest.raises(ValueError, match="ITU"):
        supplement_note(invalid)
