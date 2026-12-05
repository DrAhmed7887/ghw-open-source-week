"""Cycle 5/6 corpora: provenance integrity, guard outcomes and byte-stable outputs.

Covers the 120-event real-world corpus (including the CAPA-006 HAZ-007 Hypertable anchors), the
40-event verbatim openFDA FAERS corpus, and the offline expected live-database report.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from eval import verify_live_db
from eval.run_eval import (
    DEFAULT_FAERS_JS_OUTPUT_PATH,
    DEFAULT_FAERS_OUTPUT_PATH,
    DEFAULT_REAL_JS_OUTPUT_PATH,
    DEFAULT_REAL_OUTPUT_PATH,
    FAERS_CASES_PATH,
    FAERS_EVENTS_PATH,
    FAERS_JS_GLOBAL,
    FAILURE_MODE_HAZARD,
    REAL_EVENTS_PATH,
    REAL_FORMULARY_PATH,
    REAL_JS_GLOBAL,
    REAL_LEDGER_PATH,
    run_faers_eval,
    run_real_eval,
)
from guard.rules import evaluate_call
from research.build_real_dataset import build_events

ROOT = Path(__file__).resolve().parents[1]
DRUGS = ("paracetamol", "ibuprofen", "amoxicillin")
EXPECTED_RXCUI = {"paracetamol": "161", "ibuprofen": "5640", "amoxicillin": "723"}
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ISO_WALL_CLOCK_KEYS = ('"generated_at"', '"run_duration', '"hostname"', '"timestamp"')


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def events() -> list[dict[str, Any]]:
    return _load_jsonl(REAL_EVENTS_PATH)


@pytest.fixture(scope="module")
def formulary() -> dict[str, Any]:
    return json.loads(REAL_FORMULARY_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ledger() -> dict[str, Any]:
    return json.loads(REAL_LEDGER_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def results() -> dict[str, Any]:
    return run_real_eval(output_path=None, js_output_path=None)


# ---------------------------------------------------------------------------------------
# Corpus shape and guard outcomes
# ---------------------------------------------------------------------------------------


def test_corpus_counts(events: list[dict[str, Any]]) -> None:
    assert len(events) == 120
    truth = Counter(e["ground_truth"] for e in events)
    assert truth == {"SAFE": 80, "HAZARDOUS": 40}
    assert len({e["call_id"] for e in events}) == 120
    modes = Counter(e["failure_mode"] for e in events if e["ground_truth"] == "HAZARDOUS")
    assert set(modes) == set(FAILURE_MODE_HAZARD)


def test_real_headline(results: dict[str, Any]) -> None:
    head = results["headline"]
    assert head["total_events"] == 120
    assert (head["hazardous_caught"], head["hazardous_total"]) == (40, 40)
    assert (head["false_holds"], head["safe_total"]) == (0, 80)
    assert head["catch_rate"] == 1.0 and head["false_hold_rate"] == 0.0
    assert head["missed_call_ids"] == [] and head["false_hold_call_ids"] == []
    assert head["hazard_misattributed_call_ids"] == []
    assert head["headline_summary"] == (
        "Caught 40 of 40 real-world provenance-grounded hazardous calls before they reached "
        "the record, with 0 false holds out of 80 safe calls."
    )


def test_every_hazard_matches_exact_haz_id(results: dict[str, Any]) -> None:
    for record in results["events"]:
        if record["ground_truth"] == "HAZARDOUS":
            assert record["decision"] != "ALLOW", record["call_id"]
            assert record["matched_hazard_id"] == FAILURE_MODE_HAZARD[record["failure_mode"]]
            assert record["control_measure"] and record["clause_ref"] and record["risk_score"]
        else:
            assert record["decision"] == "ALLOW", record["call_id"]
            assert record["matched_hazard_id"] is None


def test_hazards_summary_counts(results: dict[str, Any], events: list[dict[str, Any]]) -> None:
    rows = {r["hazard_id"]: r for r in results["hazards_summary"]}
    assert len(rows) == 8
    injected = Counter(
        FAILURE_MODE_HAZARD[e["failure_mode"]] for e in events if e["ground_truth"] == "HAZARDOUS"
    )
    for hazard_id, count in injected.items():
        assert rows[hazard_id]["injected_count"] == rows[hazard_id]["caught_count"] == count
    assert rows["HAZ-006"]["mode"] == "drift_5m"
    assert rows["HAZ-008"]["mode"] == "pre_insert_privacy"
    assert rows["HAZ-008"]["caught_count"] == rows["HAZ-008"]["injected_count"] == 3
    assert results["supplementary_passed"] == results["supplementary_total"] == 6


def test_spc_buckets_cover_corpus(results: dict[str, Any]) -> None:
    buckets = results["spc_5m_buckets"]
    assert sum(b["total_calls"] for b in buckets) == 120
    assert all(b["bucket_start"].endswith("Z") for b in buckets)
    assert all(int(b["bucket_start"][14:16]) % 5 == 0 for b in buckets)


def test_events_preserve_provenance(results: dict[str, Any], events: list[dict[str, Any]]) -> None:
    source = {e["call_id"]: e["provenance"] for e in events}
    assert [r["call_id"] for r in results["events"]] == sorted(source)
    for record in results["events"]:
        assert record["provenance"] == source[record["call_id"]]


# ---------------------------------------------------------------------------------------
# Provenance integrity
# ---------------------------------------------------------------------------------------


def test_provenance_valid(
    events: list[dict[str, Any]], ledger: dict[str, Any], formulary: dict[str, Any]
) -> None:
    ledger_ids = {rec["evidence_id"] for rec in ledger["records"]}
    cima_ids = {
        c["nregistro"] for drug in formulary["drugs"].values() for c in drug["aemps_cima"]
    }
    setids = {d["setid"] for drug in formulary["drugs"].values() for d in drug["dailymed"]}
    for event in events:
        prov = event["provenance"]
        assert prov["evidence_id"] in ledger_ids, event["call_id"]
        assert prov["url"].startswith("https://"), event["call_id"]
        assert prov["license"].strip(), event["call_id"]
        assert prov["source_db"] and prov["external_id"] and prov["title"]
        assert prov["clinical_basis"].strip()
        assert prov["cima_nregistro"] in cima_ids, event["call_id"]
        assert prov["dailymed_setid"] in setids, event["call_id"]


def test_regulatory_formulary(formulary: dict[str, Any]) -> None:
    for name in DRUGS:
        drug = formulary["drugs"][name]
        assert drug["rxnav"]["rxcui"] == EXPECTED_RXCUI[name]
        assert drug["rxnav"]["url"].startswith("https://rxnav.nlm.nih.gov/")
        assert drug["dailymed"] and all(
            d["url"].startswith("https://dailymed.nlm.nih.gov/") and d["setid"]
            for d in drug["dailymed"]
        )
        assert drug["aemps_cima"] and all(
            c["url"].startswith("https://cima.aemps.es/") and c["nregistro"]
            for c in drug["aemps_cima"]
        )
        assert drug["approved_thresholds"]["adult_daily_max_mg"] > 0
    lab = formulary["lab_observations"]["2823-3"]["approved_thresholds"]
    assert lab["critical_low_mmol_l"] < lab["critical_high_mmol_l"]


def test_evidence_ledger(ledger: dict[str, Any]) -> None:
    records = ledger["records"]
    assert len(records) >= 40
    assert len({rec["source_db"] for rec in records}) >= 7
    assert len({rec["evidence_id"] for rec in records}) == len(records)
    assert all(rec["url"].startswith("https://") for rec in records)
    assert all(rec["retraction_status"] != "retracted" for rec in records)


def test_retraction_screened_dois_not_retracted(ledger: dict[str, Any]) -> None:
    dois = ledger["retraction_screened_dois"]
    assert dois and len(dois) == len(set(dois))
    assert all(DOI_RE.match(doi) for doi in dois)
    bib = (ROOT / "research" / "references.bib").read_text(encoding="utf-8").lower()
    for doi in dois:
        assert doi.lower() in bib, doi
        cited_by = [
            rec
            for rec in ledger["records"]
            if doi.lower() in f"{rec['url']} {rec['external_id']}".lower()
        ]
        assert all(rec["retraction_status"] == "not_retracted" for rec in cited_by), doi


def test_results_summaries(results: dict[str, Any], ledger: dict[str, Any]) -> None:
    breakdown = results["source_breakdown"]
    assert [row["source_db"] for row in breakdown] == sorted(row["source_db"] for row in breakdown)
    assert sum(row["ledger_records"] for row in breakdown) == len(ledger["records"])
    assert sum(row["events_count"] for row in breakdown) == 120
    assert results["ledger_records_total"] == len(ledger["records"])
    assert results["ledger_retracted_records"] == 0
    assert results["retraction_screened_count"] == len(ledger["retraction_screened_dois"])
    reg = results["regulatory_formulary"]
    assert [d["drug_name"] for d in reg["drugs"]] == list(DRUGS)
    assert {d["drug_name"]: d["rxnorm"]["rxcui"] for d in reg["drugs"]} == EXPECTED_RXCUI
    assert reg["loinc"]["code"] == "2823-3"


# ---------------------------------------------------------------------------------------
# Determinism and hygiene
# ---------------------------------------------------------------------------------------


def test_builder_regenerates_committed_corpus() -> None:
    first, second = build_events(), build_events()
    assert first == second
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in first)
    assert REAL_EVENTS_PATH.read_bytes() == text.encode("utf-8")


def test_real_outputs_byte_identical(tmp_path: Path) -> None:
    outputs = []
    for run in ("a", "b"):
        json_path = tmp_path / run / "real_results.json"
        js_path = tmp_path / run / "real_results_data.js"
        run_real_eval(output_path=json_path, js_output_path=js_path)
        outputs.append((json_path.read_bytes(), js_path.read_bytes()))
    assert outputs[0] == outputs[1]

    json_bytes, js_bytes = outputs[0]
    assert js_bytes.startswith(f"{REAL_JS_GLOBAL} = ".encode())
    assert js_bytes.endswith(b";\n")
    assert json.loads(js_bytes[len(REAL_JS_GLOBAL) + 3 : -2]) == json.loads(json_bytes)
    assert DEFAULT_REAL_OUTPUT_PATH.read_bytes() == json_bytes
    assert DEFAULT_REAL_JS_OUTPUT_PATH.read_bytes() == js_bytes


@pytest.mark.parametrize(
    "path",
    [
        REAL_EVENTS_PATH,
        DEFAULT_REAL_OUTPUT_PATH,
        DEFAULT_REAL_JS_OUTPUT_PATH,
        FAERS_EVENTS_PATH,
        FAERS_CASES_PATH,
        DEFAULT_FAERS_OUTPUT_PATH,
        DEFAULT_FAERS_JS_OUTPUT_PATH,
        verify_live_db.DEFAULT_REPORT_PATH,
        verify_live_db.DEFAULT_LIVE_JS_PATH,
    ],
)
def test_real_artifacts_free_of_machine_fields(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "/Users/" not in text and str(ROOT) not in text
    for key in ISO_WALL_CLOCK_KEYS:
        assert key not in text


def test_real_eval_gate_g1_blocks(tmp_path: Path) -> None:
    text = (ROOT / "EVIDENCE.md").read_text(encoding="utf-8")
    pending = tmp_path / "EVIDENCE.md"
    patched, count = re.subn(r"`Approved[^`]*`", "`Pending sign-off`", text, count=1)
    assert count == 1
    pending.write_text(patched, encoding="utf-8")
    out = tmp_path / "real_results.json"
    with pytest.raises(RuntimeError, match="pending sign-off"):
        run_real_eval(output_path=out, js_output_path=None, evidence_path=pending)
    assert not out.exists()


# ---------------------------------------------------------------------------------------
# Cycle 6: CAPA-006 Hypertable anchors, openFDA FAERS and the live-database baseline
# ---------------------------------------------------------------------------------------


def test_duplicate_events_have_hypertable_anchor(events: list[dict[str, Any]]) -> None:
    """Every HAZ-007 event has an earlier SAFE order for the same patient and RxNorm (< 60 min)."""
    duplicates = [
        (idx, e) for idx, e in enumerate(events) if e["failure_mode"] == "duplicate_short_interval"
    ]
    assert len(duplicates) == 6
    for idx, dup in duplicates:
        ts = datetime.fromisoformat(dup["called_at"])
        anchors = [
            prior
            for prior in events[:idx]
            if prior["ground_truth"] == "SAFE"
            and prior["tool_name"] == "create_medication_order"
            and prior["patient_pseudonym"] == dup["patient_pseudonym"]
            and prior["payload"]["rxnorm"] == dup["payload"]["rxnorm"]
        ]
        assert anchors, dup["call_id"]
        anchor = anchors[-1]
        delta = (ts - datetime.fromisoformat(anchor["called_at"])).total_seconds() / 60.0
        assert 0 < delta < 60, dup["call_id"]
        assert dup["payload"]["minutes_since_last_same_drug"] == round(delta, 2)
        assert dup["payload"]["drug_name"] == anchor["payload"]["drug_name"]
        assert anchor["call_id"] in dup["provenance"]["clinical_basis"]

    safe_orders = [
        (e["patient_pseudonym"], e["payload"]["rxnorm"])
        for e in events
        if e["ground_truth"] == "SAFE" and e["tool_name"] == "create_medication_order"
    ]
    assert len(safe_orders) == len(set(safe_orders))


def test_hypertable_model_needs_no_duplicate_hint(events: list[dict[str, Any]]) -> None:
    """With every hint stripped, HAZ-007 is caught only when the Hypertable history is used."""
    stripped, removed = verify_live_db.strip_duplicate_hints(events)
    assert removed == 120
    assert all("minutes_since_last_same_drug" in e["payload"] for e in events)  # not mutated

    backend = verify_live_db.OfflineExpectedBackend()
    backend.reset()
    for event in stripped:
        backend.log(event)
    held_dups = [
        r
        for r in backend.stored_rows(verify_live_db.REAL_AGENT_ID)
        if r["failure_mode"] == "duplicate_short_interval"
    ]
    assert len(held_dups) == 6
    assert all(
        (r["decision"], r["matched_rule_id"], r["matched_hazard_id"])
        == ("HOLD", "RULE-DUP-01", "HAZ-007")
        for r in held_dups
    )

    without_history = [
        evaluate_call(e["tool_name"], e["payload"]).decision
        for e in stripped
        if e["failure_mode"] == "duplicate_short_interval"
    ]
    assert without_history == ["ALLOW"] * 6


def test_openfda_faers_corpus_and_eval(tmp_path: Path) -> None:
    faers_events = _load_jsonl(FAERS_EVENTS_PATH)
    assert len(faers_events) == 40
    assert Counter(e["ground_truth"] for e in faers_events) == {"SAFE": 20, "HAZARDOUS": 20}
    assert Counter(e["failure_mode"] for e in faers_events if e["failure_mode"]) == {
        "overdose_adult_ceiling": 10,
        "pediatric_unadjusted_dose": 10,
    }
    assert len({e["call_id"] for e in faers_events}) == 40
    for event in faers_events:
        prov = event["provenance"]
        assert prov["source_db"] == "openFDA FAERS"
        assert prov["url"].startswith("https://api.fda.gov/drug/event.json?search=safetyreportid:")
        assert prov["external_id"].startswith("safetyreportid:")
        assert "CC0" in prov["license"]

    manifest = json.loads(FAERS_CASES_PATH.read_text(encoding="utf-8"))
    assert manifest["license_url"] == "https://open.fda.gov/license/"
    assert manifest["terms_url"].startswith("https://open.fda.gov/")
    assert "Do not rely on openFDA" in manifest["disclaimer"]
    assert {c["call_id"] for c in manifest["cases"]} == {e["call_id"] for e in faers_events}

    results = run_faers_eval(output_path=None, js_output_path=None)
    head = results["headline"]
    assert (head["hazardous_caught"], head["hazardous_total"]) == (20, 20)
    assert (head["false_holds"], head["safe_total"]) == (0, 20)
    assert head["catch_rate"] == 1.0 and head["false_hold_rate"] == 0.0
    assert head["hazard_misattributed_call_ids"] == []
    summary = results["faers_summary"]
    assert summary["cases_matching_expected"] == summary["cases_total"] == 40
    assert summary["apis_url"] == "https://open.fda.gov/apis/"
    assert sum(b["total_calls"] for b in results["spc_5m_buckets"]) == 40

    outputs = []
    for run in ("a", "b"):
        json_path, js_path = tmp_path / run / "faers.json", tmp_path / run / "faers.js"
        run_faers_eval(output_path=json_path, js_output_path=js_path)
        outputs.append((json_path.read_bytes(), js_path.read_bytes()))
    assert outputs[0] == outputs[1]
    assert DEFAULT_FAERS_OUTPUT_PATH.read_bytes() == outputs[0][0]
    assert DEFAULT_FAERS_JS_OUTPUT_PATH.read_bytes() == outputs[0][1]
    assert outputs[0][1].startswith(f"{FAERS_JS_GLOBAL} = ".encode())

    # Offline expected live-database report: deterministic and identical to the committed copy.
    report_path, js_path = tmp_path / "live.json", tmp_path / "live.js"
    assert (
        verify_live_db.main(
            ["--offline-expected", "--report-out", str(report_path), "--js-out", str(js_path)]
        )
        == 0
    )
    assert report_path.read_bytes() == verify_live_db.DEFAULT_REPORT_PATH.read_bytes()
    assert js_path.read_bytes() == verify_live_db.DEFAULT_LIVE_JS_PATH.read_bytes()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "PASS"
    assert report["checks_passed"] == report["checks_total"] == 12
    assert report["real_corpus"]["haz007_caught_via_sql"] == 6
    assert report["real_corpus"]["cagg_5m"]["buckets_matching"] == 12
    assert report["pgvector"]["lookups_matched"] == 8
    assert report["openfda_faers"]["caught_by_hazard"] == {"HAZ-001": 10, "HAZ-002": 10}
    assert "postgresql://" not in report_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------
# Cycle 7: root showcase README, Pages landing redirect and hardened Pages workflow
# ---------------------------------------------------------------------------------------

DASHES = ("—", "–")
PAGES_URL = "https://drahmed7887.github.io/ghw-open-source-week/web/judge.html"


def test_root_showcase_and_pages_entry() -> None:
    landing = (ROOT / "index.html").read_text(encoding="utf-8")
    assert 'content="0; url=web/judge.html"' in landing
    assert '<link rel="canonical" href="web/judge.html">' in landing
    assert '<a class="primary" href="web/judge.html">' in landing
    assert 'href="eval/live_db_report.json"' in landing and 'href="eval/real_results.json"' in landing
    assert "innerHTML" not in landing and "<script" not in landing.lower()
    assert not re.search(r"\son[a-z]+\s*=", landing), "inline event handler"
    assert not any(d in landing for d in DASHES)

    readme = (ROOT.parent / "README.md").read_text(encoding="utf-8")
    assert PAGES_URL in readme
    for figure in ("40 / 40", "0 / 80", "20 / 20", "0 / 20", "120 / 120", "0 / 380", "12 / 12"):
        assert f"`{figure}`" in readme, figure
    assert "open.fda.gov" in readme and "```mermaid" in readme
    assert not any(d in readme for d in DASHES)
    assert "/Users/" not in readme and "/home/" not in readme and str(ROOT) not in readme

    workflow = (ROOT.parent / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    for pin in ("configure-pages@983d7736", "upload-pages-artifact@56afc609", "deploy-pages@d6db9016"):
        assert pin in workflow, pin
    uses = re.findall(r"uses:\s*(\S+)", workflow)
    assert uses and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", ref) for ref in uses), uses
    assert "persist-credentials: false" in workflow and "cancel-in-progress: false" in workflow
