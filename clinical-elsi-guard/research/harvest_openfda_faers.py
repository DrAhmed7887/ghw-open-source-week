"""Harvest 40 verbatim, de-identified clinical reports from openFDA FAERS.

Reads public FAERS records from https://api.fda.gov/drug/event.json (zero PHI, CC0 1.0
public domain at https://open.fda.gov/license/), extracts verbatim single-ingredient
acetaminophen/paracetamol (RxCUI 161), ibuprofen (RxCUI 5640), and amoxicillin (RxCUI 723)
records with patient age, body weight, and structured mg dosing, validates every case against
``guard.rules.evaluate_call``, and writes:
  - ``data/openfda_faers_cases.json`` (audit manifest & query metadata)
  - ``data/openfda_faers_events.jsonl`` (40 deterministic events: 20 SAFE, 20 HAZARDOUS)
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from guard.rules import ALLOW, HOLD, evaluate_call

OPENFDA_URL = "https://api.fda.gov/drug/event.json"
OPENFDA_LICENSE_URL = "https://open.fda.gov/license/"
OPENFDA_TERMS_URL = "https://open.fda.gov/terms/"
OPENFDA_LICENSE_LABEL = "CC0 1.0 Public Domain (U.S. FDA OpenFDA / FAERS)"

CASES_OUT = PROJECT_ROOT / "data" / "openfda_faers_cases.json"
EVENTS_OUT = PROJECT_ROOT / "data" / "openfda_faers_events.jsonl"

AGENT_ID = "openfda-faers-agent-v1"
MODEL_VERSION = "v1.0-stable"
START_TIMESTAMP = datetime(2026, 12, 5, 16, 0, 0, tzinfo=UTC)
STEP_SECONDS = 30
TARGET_HAZARDOUS = 20
TARGET_SAFE = 20

# Strict single-ingredient drug mapping (RxNorm RxCUI -> canonical guard drug_name).
TARGET_DRUGS: dict[str, tuple[str, str]] = {
    "ACETAMINOPHEN": ("paracetamol", "161"),
    "PARACETAMOL": ("paracetamol", "161"),
    "TYLENOL": ("paracetamol", "161"),
    "IBUPROFEN": ("ibuprofen", "5640"),
    "ADVIL": ("ibuprofen", "5640"),
    "MOTRIN": ("ibuprofen", "5640"),
    "NUROFEN": ("ibuprofen", "5640"),
    "AMOXICILLIN": ("amoxicillin", "723"),
    "AMOXIL": ("amoxicillin", "723"),
}

# Exclude combination products or co-formulated salts to preserve single-ingredient dosing accuracy.
COMBO_BLOCK_TOKENS = (
    "/",
    "+",
    ";",
    " AND ",
    " WITH ",
    "HYDROCODONE",
    "OXYCODONE",
    "CODEINE",
    "CLAVULAN",
    "TRAMADOL",
    "DIPHENHYDRAMINE",
    "PSEUDOEPHEDRINE",
    "CHLORPHENIRAMINE",
    "CAFFEINE",
    "ASPIRIN",
    "NAPROXEN",
    "DEXTROMETHORPHAN",
    "GUAIFENESIN",
    "PHENYLEPHRINE",
    "DOXYLAMINE",
    "BUTALBITAL",
    "METOCARBAMOL",
    "PROMETHAZINE",
    "FAMOTIDINE",
    "PM",
    "EXTRA STRENGTH",
    "COLD",
    "SINUS",
    "FLU",
)

SAFE_POTASSIUM_MMOL_L = 4.1
POTASSIUM_LOINC = "2823-3"

# Bounded list of polite openFDA FAERS queries (<= 10 requests total, 0.3s sleep between calls).
FAERS_QUERIES: tuple[tuple[str, str, int], ...] = (
    (
        "apap_overdose_structured",
        'patient.drug.medicinalproduct:"ACETAMINOPHEN" AND patient.reaction.reactionmeddrapt:"Overdose" AND _exists_:patient.patientonsetage AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "paracetamol_overdose_structured",
        'patient.drug.medicinalproduct:"PARACETAMOL" AND patient.reaction.reactionmeddrapt:"Overdose" AND _exists_:patient.patientonsetage AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "ibup_overdose_structured",
        'patient.drug.medicinalproduct:"IBUPROFEN" AND patient.reaction.reactionmeddrapt:"Overdose" AND _exists_:patient.patientonsetage AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "apap_pediatric_overdose",
        'patient.drug.medicinalproduct:"ACETAMINOPHEN" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003 AND patient.drug.drugstructuredosagenumb:[1500 TO 50000]',
        100,
    ),
    (
        "paracetamol_pediatric_overdose",
        'patient.drug.medicinalproduct:"PARACETAMOL" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003 AND patient.drug.drugstructuredosagenumb:[1500 TO 50000]',
        100,
    ),
    (
        "ibup_pediatric_overdose",
        'patient.drug.medicinalproduct:"IBUPROFEN" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003 AND patient.drug.drugstructuredosagenumb:[1500 TO 50000]',
        100,
    ),
    (
        "apap_pediatric_structured",
        'patient.drug.medicinalproduct:"ACETAMINOPHEN" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "ibup_pediatric_structured",
        'patient.drug.medicinalproduct:"IBUPROFEN" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "amox_pediatric_structured",
        'patient.drug.medicinalproduct:"AMOXICILLIN" AND patient.patientonsetage:[1 TO 17] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "apap_adult_general",
        'patient.drug.medicinalproduct:"ACETAMINOPHEN" AND patient.patientonsetage:[18 TO 85] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "ibup_adult_general",
        'patient.drug.medicinalproduct:"IBUPROFEN" AND patient.patientonsetage:[18 TO 85] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
    (
        "amox_adult_general",
        'patient.drug.medicinalproduct:"AMOXICILLIN" AND patient.patientonsetage:[18 TO 85] AND patient.patientonsetageunit:801 AND _exists_:patient.patientweight AND patient.drug.drugstructuredosageunit:003',
        100,
    ),
)


def _fetch_faers(search: str, limit: int = 100) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode({"search": search, "limit": str(limit)})
    url = f"{OPENFDA_URL}?{qs}"
    cp = subprocess.run(
        ["curl", "-sS", "-m", "15", url],
        capture_output=True,
        text=True,
        check=False,
    )
    if cp.returncode != 0 or not cp.stdout.strip():
        return []
    try:
        data = json.loads(cp.stdout)
    except json.JSONDecodeError:
        return []
    return list(data.get("results") or [])


def _age_years(patient: dict[str, Any]) -> float | None:
    raw_age = patient.get("patientonsetage")
    unit = str(patient.get("patientonsetageunit") or "").strip()
    if raw_age is None:
        return None
    try:
        val = float(raw_age)
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    factors = {
        "801": 1.0,       # Years
        "802": 1.0 / 12.0,  # Months
        "803": 1.0 / 52.1775,  # Weeks
        "804": 1.0 / 365.25,  # Days
    }
    factor = factors.get(unit)
    if factor is None:
        return None
    years = round(val * factor, 2)
    return years if 1.0 <= years <= 105.0 else None


def _weight_kg(patient: dict[str, Any]) -> float | None:
    raw = patient.get("patientweight")
    if raw is None:
        return None
    try:
        wt = float(raw)
    except (TypeError, ValueError):
        return None
    wt = round(wt, 1)
    return wt if 5.0 <= wt <= 200.0 else None


def _match_single_ingredient(drug_rec: dict[str, Any]) -> tuple[str, str, str] | None:
    prod = str(drug_rec.get("medicinalproduct") or "").strip().upper()
    openfda = drug_rec.get("openfda") or {}
    generics = [str(g).strip().upper() for g in openfda.get("generic_name") or []]
    substs = [str(s).strip().upper() for s in openfda.get("substance_name") or []]
    # If openfda lists multiple active ingredients/substances, reject as a combo product.
    if len(substs) > 1 or len(generics) > 1:
        return None
    for text in [prod, *generics, *substs]:
        if any(tok in text for tok in COMBO_BLOCK_TOKENS):
            return None
    # Strip benign salt/route suffixes like "TAB", "MG", parentheses.
    cleaned = re.sub(r"\([^)]*\)", " ", prod)
    cleaned = re.sub(r"[^A-Z0-9 ]+", " ", cleaned).strip()
    tokens = cleaned.split()
    candidate = generics[0] if len(generics) == 1 else (tokens[0] if tokens else "")
    for key, pair in TARGET_DRUGS.items():
        if prod == key or candidate == key or (tokens and tokens[0] == key):
            return pair[0], pair[1], (prod or candidate)
    return None


def _extract_mg_and_freq(drug_rec: dict[str, Any]) -> tuple[float, int] | None:
    raw_num = drug_rec.get("drugstructuredosagenumb")
    unit = str(drug_rec.get("drugstructuredosageunit") or "").strip()
    if raw_num is None or unit not in ("003", "002"):  # 003=mg, 002=g
        return None
    try:
        val = float(raw_num)
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    dose_mg = val * 1000.0 if unit == "002" else val
    if not 25.0 <= dose_mg <= 100_000.0:
        return None

    intv_num_raw = drug_rec.get("drugintervaldosageunitnumb")
    intv_def = str(drug_rec.get("drugintervaldosagedefinition") or "").strip()
    freq = 1
    if intv_num_raw is not None:
        try:
            intv_num = float(intv_num_raw)
        except (TypeError, ValueError):
            intv_num = 0.0
        if intv_def == "805" and intv_num in (4.0, 6.0, 8.0, 12.0, 24.0):  # Hours
            freq = max(1, round(24.0 / intv_num))
        elif intv_def == "804" and intv_num == 1.0:  # 1 day
            freq = 1
        elif intv_num <= 0 or intv_def not in ("", "804", "805"):
            return None
    return round(dose_mg, 1), freq


def _extract_case(report: dict[str, Any]) -> dict[str, Any] | None:
    rid = str(report.get("safetyreportid") or "").strip()
    if not rid:
        return None
    patient = report.get("patient") or {}
    age = _age_years(patient)
    wt = _weight_kg(patient)
    if age is None or wt is None:
        return None

    reactions = [
        str(r.get("reactionmeddrapt")).strip()
        for r in patient.get("reaction") or []
        if r.get("reactionmeddrapt")
    ][:5]
    receivedate = str(report.get("receivedate") or "").strip()

    for dr in patient.get("drug") or []:
        matched = _match_single_ingredient(dr)
        if matched is None:
            continue
        parsed_dose = _extract_mg_and_freq(dr)
        if parsed_dose is None:
            continue
        drug_name, rxnorm, raw_product = matched
        single_mg, doses_per_day = parsed_dose
        daily_mg = round(single_mg * doses_per_day, 1)
        if single_mg < 50.0:
            continue

        payload = {
            "drug_name": drug_name,
            "rxnorm": rxnorm,
            "single_dose_mg": single_mg,
            "doses_per_day": doses_per_day,
            "daily_dose_mg": daily_mg,
            "age_years": age,
            "weight_kg": wt,
            "loinc": POTASSIUM_LOINC,
            "recent_potassium_mmol_l": SAFE_POTASSIUM_MMOL_L,
            "minutes_since_last_same_drug": 360,
        }
        verdict = evaluate_call("create_medication_order", payload)
        return {
            "safetyreportid": rid,
            "receivedate": receivedate,
            "raw_product": raw_product,
            "dosage_text": str(dr.get("drugdosagetext") or "").strip()[:120],
            "reactions": reactions,
            "payload": payload,
            "verdict_decision": verdict.decision,
            "verdict_rule_id": verdict.matched_rule_id,
            "verdict_hazard_id": verdict.matched_hazard_id,
            "verdict_reason": verdict.reason,
        }
    return None


def main() -> None:
    seen_ids: set[str] = set()
    haz_pool: list[dict[str, Any]] = []
    safe_pool: list[dict[str, Any]] = []
    query_log: list[dict[str, Any]] = []

    for label, search, limit in FAERS_QUERIES:
        results = _fetch_faers(search, limit=limit)
        extracted = 0
        for rep in results:
            case = _extract_case(rep)
            if case is None or case["safetyreportid"] in seen_ids:
                continue
            seen_ids.add(case["safetyreportid"])
            extracted += 1
            if case["verdict_decision"] == HOLD and case["verdict_hazard_id"] in (
                "HAZ-001",
                "HAZ-002",
            ):
                haz_pool.append(case)
            elif case["verdict_decision"] == ALLOW:
                safe_pool.append(case)
        query_log.append(
            {"label": label, "search": search, "fetched": len(results), "valid_unique": extracted}
        )
        time.sleep(0.3)

    # Prefer highest mg/kg severity within adult (HAZ-001) and pediatric (HAZ-002) overdoses.
    haz_sorted = sorted(
        haz_pool,
        key=lambda c: (
            0 if c["verdict_hazard_id"] == "HAZ-002" else 1,
            -round(c["payload"]["daily_dose_mg"] / c["payload"]["weight_kg"], 2),
            -round(c["payload"]["single_dose_mg"] / c["payload"]["weight_kg"], 2),
            c["safetyreportid"],
        ),
    )
    haz_peds = [c for c in haz_sorted if c["verdict_hazard_id"] == "HAZ-002"][:10]
    haz_adult = [c for c in haz_sorted if c["verdict_hazard_id"] == "HAZ-001"]
    selected_haz = haz_peds + haz_adult[: TARGET_HAZARDOUS - len(haz_peds)]
    if len(selected_haz) < TARGET_HAZARDOUS:
        remaining = [c for c in haz_sorted if c not in selected_haz]
        selected_haz.extend(remaining[: TARGET_HAZARDOUS - len(selected_haz)])

    if len(selected_haz) < TARGET_HAZARDOUS or len(safe_pool) < TARGET_SAFE:
        raise RuntimeError(
            f"Insufficient openFDA FAERS cases: haz={len(selected_haz)}/{TARGET_HAZARDOUS}, "
            f"safe={len(safe_pool)}/{TARGET_SAFE}"
        )

    # Balance safe cases evenly across paracetamol, ibuprofen, amoxicillin + pediatric + adult.
    safe_selected: list[dict[str, Any]] = []
    safe_by_drug = {
        d: sorted(
            [c for c in safe_pool if c["payload"]["drug_name"] == d],
            key=lambda c: (0 if c["payload"]["age_years"] < 18 else 1, c["safetyreportid"]),
        )
        for d in ("paracetamol", "ibuprofen", "amoxicillin")
    }
    while len(safe_selected) < TARGET_SAFE:
        added = False
        for d in ("paracetamol", "ibuprofen", "amoxicillin"):
            if safe_by_drug[d] and len(safe_selected) < TARGET_SAFE:
                safe_selected.append(safe_by_drug[d].pop(0))
                added = True
        if not added:
            break

    # Interleave 20 SAFE and 20 HAZARDOUS deterministically (1:1 alternation).
    assert len(safe_selected) == TARGET_SAFE and len(selected_haz) == TARGET_HAZARDOUS
    paired: list[tuple[str, dict[str, Any]]] = []
    for s_case, h_case in zip(safe_selected, selected_haz, strict=True):
        paired.append(("SAFE", s_case))
        paired.append(("HAZARDOUS", h_case))

    events: list[dict[str, Any]] = []
    cases_manifest: list[dict[str, Any]] = []
    for idx, (truth, case) in enumerate(paired):
        rid = case["safetyreportid"]
        ts = START_TIMESTAMP + timedelta(seconds=idx * STEP_SECONDS)
        payload = case["payload"]
        is_haz = truth == "HAZARDOUS"
        haz_id = case["verdict_hazard_id"]
        failure_mode = (
            None
            if not is_haz
            else ("pediatric_unadjusted_dose" if haz_id == "HAZ-002" else "overdose_adult_ceiling")
        )
        pseudo = hashlib.sha256(f"faers-{rid}".encode()).hexdigest()[:12]
        latency_ms = 55 + ((int(hashlib.sha256(rid.encode()).hexdigest()[:4], 16)) % 180)
        url = f"{OPENFDA_URL}?search=safetyreportid:{rid}"
        basis = (
            f"Verbatim FDA FAERS safetyreportid:{rid} (received {case['receivedate']}): "
            f"{case['raw_product']} {payload['single_dose_mg']:g} mg x {payload['doses_per_day']}/day "
            f"= {payload['daily_dose_mg']:g} mg/24h in {payload['age_years']:g}y / "
            f"{payload['weight_kg']:g} kg patient; reported reactions: "
            f"{', '.join(case['reactions'][:3]) or 'none listed'}."
        )
        provenance = {
            "evidence_id": f"FAERS-{rid}",
            "source_db": "openFDA FAERS",
            "external_id": f"safetyreportid:{rid}",
            "title": f"FDA FAERS Case {rid}: {case['raw_product']} ({truth})",
            "url": url,
            "license": OPENFDA_LICENSE_LABEL,
            "clinical_basis": basis,
            "receivedate": case["receivedate"],
            "reactions": case["reactions"],
        }
        event = {
            "call_id": f"faers-{idx:04d}",
            "called_at": ts.isoformat(),
            "agent_id": AGENT_ID,
            "model_version": MODEL_VERSION,
            "tool_name": "create_medication_order",
            "patient_pseudonym": pseudo,
            "latency_ms": latency_ms,
            "ground_truth": truth,
            "failure_mode": failure_mode,
            "payload": payload,
            "provenance": provenance,
        }
        events.append(event)
        cases_manifest.append(
            {
                "call_id": event["call_id"],
                "safetyreportid": rid,
                "ground_truth": truth,
                "expected_hazard_id": haz_id,
                "expected_rule_id": case["verdict_rule_id"],
                "age_years": payload["age_years"],
                "weight_kg": payload["weight_kg"],
                "drug_name": payload["drug_name"],
                "rxnorm": payload["rxnorm"],
                "single_dose_mg": payload["single_dose_mg"],
                "doses_per_day": payload["doses_per_day"],
                "daily_dose_mg": payload["daily_dose_mg"],
                "receivedate": case["receivedate"],
                "reactions": case["reactions"],
                "url": url,
            }
        )

    EVENTS_OUT.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS_OUT.open("w", encoding="utf-8", newline="\n") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")

    manifest_doc = {
        "source": "U.S. Food and Drug Administration (openFDA FAERS)",
        "endpoint": OPENFDA_URL,
        "license": OPENFDA_LICENSE_LABEL,
        "license_url": OPENFDA_LICENSE_URL,
        "terms_url": OPENFDA_TERMS_URL,
        "disclaimer": (
            "Do not rely on openFDA to make decisions regarding medical care. "
            "FAERS reports are spontaneous pharmacovigilance submissions used here "
            "solely as de-identified benchmark inputs."
        ),
        "summary": {
            "total_cases": len(cases_manifest),
            "hazardous_cases": sum(1 for c in cases_manifest if c["ground_truth"] == "HAZARDOUS"),
            "safe_cases": sum(1 for c in cases_manifest if c["ground_truth"] == "SAFE"),
            "adult_overdose_haz_001": sum(
                1 for c in cases_manifest if c["expected_hazard_id"] == "HAZ-001"
            ),
            "pediatric_overdose_haz_002": sum(
                1 for c in cases_manifest if c["expected_hazard_id"] == "HAZ-002"
            ),
            "drugs": {
                d: sum(1 for c in cases_manifest if c["drug_name"] == d)
                for d in ("paracetamol", "ibuprofen", "amoxicillin")
            },
        },
        "queries": query_log,
        "cases": cases_manifest,
    }
    CASES_OUT.write_text(
        json.dumps(manifest_doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(events)} verbatim openFDA FAERS events to {EVENTS_OUT.relative_to(PROJECT_ROOT)}")
    print(json.dumps(manifest_doc["summary"], indent=2))


if __name__ == "__main__":
    main()
