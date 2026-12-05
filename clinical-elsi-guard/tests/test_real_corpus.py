"""Cycle 5 real-world corpus: provenance integrity, guard outcomes and byte-stable outputs."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from eval.run_eval import (
    DEFAULT_REAL_JS_OUTPUT_PATH,
    DEFAULT_REAL_OUTPUT_PATH,
    FAILURE_MODE_HAZARD,
    REAL_EVENTS_PATH,
    REAL_FORMULARY_PATH,
    REAL_JS_GLOBAL,
    REAL_LEDGER_PATH,
    run_real_eval,
)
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
    "path", [REAL_EVENTS_PATH, DEFAULT_REAL_OUTPUT_PATH, DEFAULT_REAL_JS_OUTPUT_PATH]
)
def test_real_artifacts_free_of_machine_fields(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "/Users/" not in text and str(ROOT) not in text
    for key in ISO_WALL_CLOCK_KEYS:
        assert key not in text


def test_real_eval_gate_g1_blocks(tmp_path: Path) -> None:
    text = (ROOT / "EVIDENCE.md").read_text(encoding="utf-8")
    pending = tmp_path / "EVIDENCE.md"
    pending.write_text(
        text.replace("`Approved (Dr. Ahmed Zayed, MD — 2026-12-05)`", "`Pending sign-off`", 1),
        encoding="utf-8",
    )
    out = tmp_path / "real_results.json"
    with pytest.raises(RuntimeError, match="pending sign-off"):
        run_real_eval(output_path=out, js_output_path=None, evidence_path=pending)
    assert not out.exists()
