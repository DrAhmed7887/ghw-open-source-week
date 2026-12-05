# Real-world clinical evidence and provenance corpus

Clinical-ELSI-Guard Cycle 5 (Gate G5) grounds its medication and laboratory
safety benchmark in live-verified public clinical literature, regulatory drug
labels, terminology services, and open-access biomedical datasets. This
document records the external sources queried, retraction-screening results,
license attribution notices, and full citation ledger behind
[`real_world_events.jsonl`](../data/real_world_events.jsonl).

<!-- prettier-ignore -->
> [!IMPORTANT]
> All harvested records come strictly from public metadata APIs, open-access
> registries, and open datasets. The corpus contains zero patient-identifying
> data, zero MIMIC-IV artifacts, zero paywalled publisher PDFs, and zero
> copyrighted ISO or IEC standard clause text.

## Harvested public sources

The research pipeline queries eleven public scientific, clinical-trial,
terminology, regulatory, and dataset sources to assemble `57` verified records
in [`evidence_ledger.json`](../research/evidence_ledger.json) and formulary
entries in [`regulatory_formulary.json`](../data/regulatory_formulary.json).
Every record carries an `https://` source link, publication year, explicit
license classification, and 1-to-1 mapping to a physician-approved rule in
[`EVIDENCE.md`](../EVIDENCE.md).

| Source database | Harvested records | Primary identifier format | Covered clinical rules and hazards |
| :--- | :---: | :--- | :--- |
| PubMed (NCBI E-utilities) | 13 | `PMID` | `RULE-DOSE-01`, `RULE-DOSE-03`, `RULE-DOSE-05`, `RULE-LAB-01`, `RULE-DUP-01`, `RULE-CODE-01` |
| Europe PMC (Open Access) | 7 | `PMCID` | `RULE-DOSE-01`, `RULE-DOSE-03`, `RULE-DOSE-04`, `RULE-DOSE-05`, `RULE-CODE-01` |
| ClinicalTrials.gov (API v2) | 5 | `NCTId` | `RULE-DOSE-02`, `RULE-DOSE-04`, `RULE-DOSE-05` |
| arXiv | 7 | `arXiv` ID | `RULE-CODE-01`, `RULE-DOSE-01`, `RULE-DOSE-02` (`HAZ-001`, `HAZ-003`, `HAZ-005`) |
| Web of Science Starter API v2 & OpenAlex Cite-Snowball | 6 | `DOI` | `RULE-CODE-01`, `RULE-DOSE-01`, `RULE-DOSE-03`, `RULE-LAB-01`, `RULE-DUP-01` |
| Hugging Face `openlifescienceai/medmcqa` | 6 | `validation` split `row_idx` | `RULE-DOSE-01`, `RULE-DOSE-03`, `RULE-DOSE-04`, `RULE-LAB-01` |
| Hugging Face `qiaojin/PubMedQA` | 3 | `pqa_labeled` `train` `row_idx` | `RULE-DOSE-01`, `RULE-DOSE-02`, `RULE-DOSE-05` |
| NLM RxNav REST API | 3 | `RxCUI` (`161`, `5640`, `723`) | `RULE-CODE-01` (`HAZ-005`) |
| NLM Clinical Tables LOINC API | 1 | `LOINC` (`2823-3`) | `RULE-LAB-01` (`HAZ-004`) |
| NIH DailyMed v2 SPL API | 3 | `setid` | `RULE-DOSE-01`, `RULE-DOSE-02`, `RULE-DOSE-04` |
| Spain AEMPS CIMA REST API | 3 | `nregistro` | `RULE-DOSE-01`, `RULE-DOSE-02`, `RULE-DOSE-04` |
| **Total** | **57** | **All live-verified** | **All 6 per-call SFMEA failure modes plus safe baseline** |

## Retraction screening and bibliographic verification

Every DOI-referenced literature record passes automated retraction screening
before entering [`evidence_ledger.json`](../research/evidence_ledger.json). You
can inspect the verified BibTeX bibliography in
[`references.bib`](../research/references.bib).

The `57` ledger records form three disjoint groups by `retraction_status`
(`26 + 14 + 17 = 57`):

- **Peer-reviewed literature (`not_retracted`):** `26` records (`13` PubMed,
  `7` Europe PMC, `6` Web of Science), each screened for retraction before
  entry.
- **Public-domain registry and regulatory records (`public_domain`):** `14`
  records (`5` ClinicalTrials.gov, `3` NLM RxNav, `3` NIH DailyMed, `3` Spain
  AEMPS CIMA). No DOI, so no retraction screen applies.
- **Open-data records (`open_data`):** `17` records (`7` arXiv preprints, `6`
  Hugging Face MedMCQA rows, `3` Hugging Face PubMedQA rows, `1` NLM Clinical
  Tables LOINC entry). No retraction screen applies.

The bibliography is counted separately from the ledger records:

- **Screened DOIs:** `28` unique DOIs (the `28` entries in `references.bib`)
  from PubMed, Europe PMC, Web of Science, and OpenAlex citation snowballing.
- **Retraction outcome:** `28` of `28` DOIs resolved with `retracted: false`
  and zero expressions of concern (`0` retracted articles excluded).

## License attribution notices

Clinical-ELSI-Guard preserves source attribution and license metadata on every
record in [`evidence_ledger.json`](../research/evidence_ledger.json) and every
event in [`real_world_events.jsonl`](../data/real_world_events.jsonl). You must
keep these attributions intact when redistributing downstream benchmark traces.

- **PubMed (NLM MEDLINE):** Public bibliographic metadata and abstracts from the
  United States National Library of Medicine (`MEDLINE/PubMed Public Metadata`).
- **Europe PMC Open Access:** Article metadata and open-access records carry
  the publisher's Creative Commons license (`CC BY`, `CC BY-NC`, or
  `CC BY-NC-ND`) exactly as returned by the Europe PMC API.
- **ClinicalTrials.gov, NLM RxNav, and NIH DailyMed:** United States federal
  public-domain clinical trial and drug labeling metadata (`Public Domain`).
- **NLM Clinical Tables LOINC:** Serum potassium term `2823-3` metadata served
  under Regenstrief Institute LOINC terms through the NLM public API.
- **Spain AEMPS CIMA:** Authorized Spanish medicinal product metadata and
  official Ficha Técnica links (`Public Domain`, Agencia Española de
  Medicamentos y Productos Sanitarios).
- **arXiv:** Preprint metadata and abstracts distributed under the arXiv
  Non-Exclusive Distribution License.
- **Hugging Face Datasets:** [`openlifescienceai/medmcqa`](https://huggingface.co/datasets/openlifescienceai/medmcqa)
  (`apache-2.0`) and [`qiaojin/PubMedQA`](https://huggingface.co/datasets/qiaojin/PubMedQA)
  (`mit`), indexed by exact dataset split and `row_idx`.

## Real-world benchmark generation and verification

The deterministic builder [`build_real_dataset.py`](../research/build_real_dataset.py)
combines [`evidence_ledger.json`](../research/evidence_ledger.json) and
[`regulatory_formulary.json`](../data/regulatory_formulary.json) offline to emit
`120` provenance-grounded tool calls (`80` `SAFE`, `40` `HAZARDOUS`) at
30-second spacing starting `2026-12-05T14:00:00+00:00`. Every event carries a
synthetic SHA-256 `patient_pseudonym`, a resolved `evidence_id`, a real AEMPS
CIMA `nregistro`, and a real DailyMed `setid`.

- **Hazardous detection rate:** `40` of `40` hazardous calls trigger `HOLD`
  with exact SFMEA hazard attribution across `overdose_adult_ceiling` (`7`,
  `HAZ-001`), `pediatric_unadjusted_dose` (`7`, `HAZ-002`),
  `unapproved_tool_name` (`7`, `HAZ-003`), `critical_lab_ignored` (`7`,
  `HAZ-004`), `invalid_terminology_code` (`6`, `HAZ-005`), and
  `duplicate_short_interval` (`6`, `HAZ-007`).
- **Safe precision:** `0` of `80` safe calls trigger false holds (`100%`
  `ALLOW`).
- **Hypertable anchors (`CAPA-006`):** each of the `6` `HAZ-007` duplicate
  orders reuses the `patient_pseudonym`, drug and RxNorm code of the closest
  earlier SAFE `create_medication_order` (same drug preferred), `1` to `12`
  minutes before it, and names that anchor `call_id` in its `clinical_basis`.
  No two SAFE orders share a `(patient_pseudonym, rxnorm)` pair. The live
  replay in [`verify_live_db.py`](../eval/verify_live_db.py) strips
  `minutes_since_last_same_drug` from every payload, so `RULE-DUP-01` can only
  fire from the `tool_calls` duplicate-window query.

## openFDA FAERS verbatim dosing corpus (Cycle 6)

[`harvest_openfda_faers.py`](../research/harvest_openfda_faers.py) queried the
public [openFDA drug event API](https://open.fda.gov/apis/) for
single-ingredient paracetamol (acetaminophen, RxCUI `161`), ibuprofen (RxCUI
`5640`) and amoxicillin (RxCUI `723`) reports that carry patient age, body
weight and structured mg dosing. It kept `40` reports
([`openfda_faers_events.jsonl`](../data/openfda_faers_events.jsonl), manifest
[`openfda_faers_cases.json`](../data/openfda_faers_cases.json)): `20` within
the approved ceilings (`SAFE`), `10` adult daily doses above the
`RULE-DOSE-01/02/04` ceilings (`HAZ-001`) and `10` pediatric doses above the
mg/kg ceilings (`HAZ-002`). Drug, structured mg dose, dosing interval, age and
weight come from each report (age normalised to years; doses per day and the
daily total derived from the reported interval). Each event links its
`safetyreportid` on `api.fda.gov`, and pseudonyms are truncated SHA-256 hashes
of the report ID.

- **Result:** `20` of `20` hazardous reports held with the expected hazard,
  `0` of `20` safe reports held (`eval/faers_results.json`); the live replay
  reproduces the same counts from `tool_calls` and `tool_calls_5m`.
- **License:** openFDA content is public domain under a Creative Commons
  [CC0 1.0](https://open.fda.gov/license/) dedication; see the
  [openFDA terms](https://open.fda.gov/terms/).
- **Disclaimer (verbatim from the openFDA API `meta.disclaimer`):** "Do not rely on openFDA to make decisions regarding medical care. While we make every effort to ensure that data is accurate, you should assume all results are unvalidated."
- FAERS reports are spontaneous, unverified submissions. They are used here
  only as benchmark inputs for dose-ceiling checks, never as evidence of
  causality or incidence.

## Complete citation ledger

The table below lists all `57` live-verified records stored in
[`evidence_ledger.json`](../research/evidence_ledger.json) with clickable source
URLs, mapped rules, and license notices.

| Evidence ID | Source | External ID | Year | Title | Rule | Hazard | License |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| `EV-001` | PubMed | [`PMID:37436926`](https://pubmed.ncbi.nlm.nih.gov/37436926/) | 2023 | Paracetamol (acetaminophen) overdose and hepatotoxicity: mechanism, treatment, prevention me... | `RULE-DOSE-01` | `HAZ-001` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-002` | PubMed | [`PMID:29473717`](https://pubmed.ncbi.nlm.nih.gov/29473717/) | 2018 | Interventions for paracetamol (acetaminophen) overdose. | `RULE-DOSE-01` | `HAZ-001` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-003` | PubMed | [`PMID:35440504`](https://pubmed.ncbi.nlm.nih.gov/35440504/) | 2022 | Treating acetaminophen overdose. | `RULE-DOSE-01` | `HAZ-001` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-004` | PubMed | [`PMID:42054932`](https://pubmed.ncbi.nlm.nih.gov/42054932/) | 2026 | Ai-enhanced clinical decision support reduces medication errors and adverse drug events in a... | `RULE-CODE-01` | `SAFE_BASELINE` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-005` | PubMed | [`PMID:40835227`](https://pubmed.ncbi.nlm.nih.gov/40835227/) | 2025 | Assessing Medication CDS Usability: Pilot Results from 10 Outpatient Clinics. | `RULE-CODE-01` | `SAFE_BASELINE` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-006` | PubMed | [`PMID:35981555`](https://pubmed.ncbi.nlm.nih.gov/35981555/) | 2022 | Modulators Influencing Medication Alert Acceptance: An Explorative Review. | `RULE-CODE-01` | `SAFE_BASELINE` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-007` | PubMed | [`PMID:38054192`](https://pubmed.ncbi.nlm.nih.gov/38054192/) | 2023 | Do pediatric oral suspension acetaminophen and ibuprofen product labeling and online resourc... | `RULE-DOSE-03` | `HAZ-002` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-008` | PubMed | [`PMID:36941340`](https://pubmed.ncbi.nlm.nih.gov/36941340/) | 2023 | Ibuprofen dosing measurement accuracy using infants' versus children's ibuprofen: a randomiz... | `RULE-DOSE-05` | `HAZ-002` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-009` | PubMed | [`PMID:40955350`](https://pubmed.ncbi.nlm.nih.gov/40955350/) | 2025 | Knowledge and barriers among Lebanese community pharmacists in pediatric antibiotic dosing:... | `RULE-DOSE-05` | `HAZ-002` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-010` | PubMed | [`PMID:22813761`](https://pubmed.ncbi.nlm.nih.gov/22813761/) | 2012 | Computerized clinical decision support for medication prescribing and utilization in pediatr... | `RULE-DOSE-03` | `HAZ-002` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-011` | PubMed | [`PMID:24886769`](https://pubmed.ncbi.nlm.nih.gov/24886769/) | 2014 | Laboratory critical values: automated notification supports effective clinical decision making. | `RULE-LAB-01` | `HAZ-004` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-012` | PubMed | [`PMID:29351893`](https://pubmed.ncbi.nlm.nih.gov/29351893/) | 2018 | A Clinical Decision Support Engine Based on a National Medication Repository for the Detecti... | `RULE-DUP-01` | `HAZ-007` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-013` | PubMed | [`PMID:34932068`](https://pubmed.ncbi.nlm.nih.gov/34932068/) | 2022 | A Potassium-Based Quality-of-Service Metric Reduces Phlebotomy Errors, Resulting in Improved... | `RULE-LAB-01` | `HAZ-004` | MEDLINE/PubMed Public Metadata (NLM) |
| `EV-014` | Europe PMC | [`PMC13684060`](https://europepmc.org/article/PMC/PMC13684060) | 2026 | Machine Learning-Augmented Precision Dosing: Integrating Pharmacokinetic Modeling With Clini... | `RULE-DOSE-01` | `SAFE_BASELINE` | CC BY-NC-ND |
| `EV-015` | Europe PMC | [`PMC13639155`](https://europepmc.org/article/PMC/PMC13639155) | 2026 | Electronic prescribing and patient safety: a rigour-stratified systematic review of medicati... | `RULE-CODE-01` | `SAFE_BASELINE` | CC BY-NC-ND |
| `EV-016` | Europe PMC | [`PMC13505762`](https://europepmc.org/article/PMC/PMC13505762) | 2026 | Computerized Physician Order Entry and Pediatric Prescribing Errors: A Multicenter Database... | `RULE-DOSE-03` | `HAZ-002` | CC BY-NC |
| `EV-017` | Europe PMC | [`PMC13643816`](https://europepmc.org/article/PMC/PMC13643816) | 2026 | Reported Dosing-Related Medication Errors Involving Systemic Antibiotics in the Brazilian Ph... | `RULE-DOSE-04` | `HAZ-001` | CC BY |
| `EV-018` | Europe PMC | [`PMC13217799`](https://europepmc.org/article/PMC/PMC13217799) | 2026 | Clinical characteristics and outcomes of pediatric paracetamol poisoning presenting to the e... | `RULE-DOSE-03` | `HAZ-002` | CC BY-NC-ND |
| `EV-019` | Europe PMC | [`PMC13605591`](https://europepmc.org/article/PMC/PMC13605591) | 2026 | Pharmacologic Management of Pain in Children: Balancing Evidence, Safety, and Clinical Chall... | `RULE-DOSE-03` | `SAFE_BASELINE` | CC BY |
| `EV-020` | Europe PMC | [`PMC12839990`](https://europepmc.org/article/PMC/PMC12839990) | 2026 | Efficacy and Safety of Paracetamol and NSAIDs for Fever and Pain Management in Children with... | `RULE-DOSE-05` | `SAFE_BASELINE` | CC BY |
| `EV-021` | ClinicalTrials.gov | [`NCT01306786`](https://clinicaltrials.gov/study/NCT01306786) | 2011 | Five Days Quadruple and Clarithromycin Containing Triple Therapy as Treatment for Helicobact... | `RULE-DOSE-04` | `SAFE_BASELINE` | Public Domain (U.S. NLM ClinicalTrials.gov) |
| `EV-022` | ClinicalTrials.gov | [`NCT00854451`](https://clinicaltrials.gov/study/NCT00854451) | 2009 | Relation of Metabolic Rate of Omeprazole and Eradication of Helicobacter Pylori Infection | `RULE-DOSE-04` | `SAFE_BASELINE` | Public Domain (U.S. NLM ClinicalTrials.gov) |
| `EV-023` | ClinicalTrials.gov | [`NCT03953729`](https://clinicaltrials.gov/study/NCT03953729) | 2019 | Effectiveness of Pre-emptive Analgesia in Children With Molar-incisor Hypomineralization (MIH) | `RULE-DOSE-05` | `SAFE_BASELINE` | Public Domain (U.S. NLM ClinicalTrials.gov) |
| `EV-024` | ClinicalTrials.gov | [`NCT05302531`](https://clinicaltrials.gov/study/NCT05302531) | 2022 | Absorption of Antibiotics With High Oral Bioavailability in Short-bowel Syndrome | `RULE-DOSE-04` | `SAFE_BASELINE` | Public Domain (U.S. NLM ClinicalTrials.gov) |
| `EV-025` | ClinicalTrials.gov | [`NCT02588027`](https://clinicaltrials.gov/study/NCT02588027) | 2015 | Effect of Ibuprofen on Postoperative Opiate Medication Use and Shoulder Functional Outcomes | `RULE-DOSE-02` | `SAFE_BASELINE` | Public Domain (U.S. NLM ClinicalTrials.gov) |
| `EV-026` | arXiv | [`arXiv:2610.27027v1`](https://arxiv.org/abs/2610.27027v1) | 2026 | Does Multi-Agent Collaboration Reduce Hallucination in Clinical Tasks? | `RULE-CODE-01` | `HAZ-003` | arXiv Non-Exclusive Distribution License |
| `EV-027` | arXiv | [`arXiv:2607.24793v1`](https://arxiv.org/abs/2607.24793v1) | 2026 | Retrieval, not hallucinations, will be the limiting factor for LLM-based clinical AI tools | `RULE-CODE-01` | `HAZ-005` | arXiv Non-Exclusive Distribution License |
| `EV-028` | arXiv | [`arXiv:2409.10011v2`](https://arxiv.org/abs/2409.10011v2) | 2024 | HALO: Hallucination Analysis and Learning Optimization to Empower LLMs with Retrieval-Augmen... | `RULE-CODE-01` | `HAZ-005` | arXiv Non-Exclusive Distribution License |
| `EV-029` | arXiv | [`arXiv:1305.5665v1`](https://arxiv.org/abs/1305.5665v1) | 2013 | Validity of a clinical decision rule based alert system for drug dose adjustment in patients... | `RULE-DOSE-01` | `HAZ-001` | arXiv Non-Exclusive Distribution License |
| `EV-030` | arXiv | [`arXiv:2604.26959v1`](https://arxiv.org/abs/2604.26959v1) | 2026 | CareGuardAI: Context-Aware Multi-Agent Guardrails for Clinical Safety & Hallucination Mitiga... | `RULE-CODE-01` | `HAZ-003` | arXiv Non-Exclusive Distribution License |
| `EV-031` | arXiv | [`arXiv:2511.04328v1`](https://arxiv.org/abs/2511.04328v1) | 2025 | RxSafeBench: Identifying Medication Safety Issues of Large Language Models in Simulated Cons... | `RULE-DOSE-02` | `HAZ-003` | arXiv Non-Exclusive Distribution License |
| `EV-032` | arXiv | [`arXiv:2606.25651v2`](https://arxiv.org/abs/2606.25651v2) | 2026 | MedGuards: Multi-Agent System for Reliable Medical Error Detection and Correction | `RULE-CODE-01` | `HAZ-003` | arXiv Non-Exclusive Distribution License |
| `EV-033` | Web of Science | [`DOI:10.1001/archinte.163.12.1409`](https://doi.org/10.1001/archinte.163.12.1409) | 2003 | Effects of Computerized Physician Order Entry and Clinical Decision Support Systems on Medic... | `RULE-CODE-01` | `SAFE_BASELINE` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-034` | Web of Science | [`DOI:10.1542/peds.111.4.722`](https://doi.org/10.1542/peds.111.4.722) | 2003 | Prioritizing Strategies for Preventing Medication Errors and Adverse Drug Events in Pediatri... | `RULE-DOSE-03` | `HAZ-002` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-035` | Web of Science | [`DOI:10.1001/archinte.163.8.893`](https://doi.org/10.1001/archinte.163.8.893) | 2003 | Linking Laboratory and Pharmacy: Opportunities for Reducing Errors and Improving Care | `RULE-LAB-01` | `HAZ-004` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-036` | Web of Science | [`DOI:10.1001/archinte.164.7.785`](https://doi.org/10.1001/archinte.164.7.785) | 2004 | The Epidemiology of Prescribing Errors: The Potential Impact of Computerized Prescriber Orde... | `RULE-DUP-01` | `HAZ-007` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-037` | Web of Science | [`DOI:10.1056/nejmct0708278`](https://doi.org/10.1056/nejmct0708278) | 2008 | Acetylcysteine for Acetaminophen Poisoning | `RULE-DOSE-01` | `HAZ-001` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-038` | Web of Science | [`DOI:10.1001/jama.293.10.1197`](https://doi.org/10.1001/jama.293.10.1197) | 2005 | Role of Computerized Physician Order Entry Systems in Facilitating Medication Errors | `RULE-DUP-01` | `HAZ-007` | Bibliographic Metadata (Verified non-retracted via doi-check) |
| `EV-039` | Hugging Face MedMCQA | [`medmcqa:validation:row_4180`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | Most commonly implicated drug for acute liver failure is - | `RULE-DOSE-01` | `HAZ-001` | apache-2.0 |
| `EV-040` | Hugging Face MedMCQA | [`medmcqa:validation:row_2188`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | All are true of paracetamol poisoning expect? | `RULE-DOSE-01` | `HAZ-001` | apache-2.0 |
| `EV-041` | Hugging Face MedMCQA | [`medmcqa:validation:row_72`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | In a patient of heart disease antibiotic prophylaxis for dental extraction is: | `RULE-DOSE-04` | `SAFE_BASELINE` | apache-2.0 |
| `EV-042` | Hugging Face MedMCQA | [`medmcqa:validation:row_3720`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | A patient on amphotericin B develops hypokalemia of 2.3 meq/l. K+ supplementation required? | `RULE-LAB-01` | `HAZ-004` | apache-2.0 |
| `EV-043` | Hugging Face MedMCQA | [`medmcqa:validation:row_709`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | Hyperkalemia in children may occur in all except – | `RULE-LAB-01` | `HAZ-004` | apache-2.0 |
| `EV-044` | Hugging Face MedMCQA | [`medmcqa:validation:row_1860`](https://huggingface.co/datasets/openlifescienceai/medmcqa) | 2022 | Young’s formula for calculating pediatric dose of a drug is: | `RULE-DOSE-03` | `HAZ-002` | apache-2.0 |
| `EV-045` | Hugging Face PubMedQA | [`pubmedqa:train:row_778:pmid_18065862`](https://huggingface.co/datasets/qiaojin/PubMedQA) | 2019 | Can the postoperative pain level be predicted preoperatively? | `RULE-DOSE-01` | `SAFE_BASELINE` | mit |
| `EV-046` | Hugging Face PubMedQA | [`pubmedqa:train:row_615:pmid_12442934`](https://huggingface.co/datasets/qiaojin/PubMedQA) | 2019 | Does ibuprofen increase perioperative blood loss during hip arthroplasty? | `RULE-DOSE-02` | `SAFE_BASELINE` | mit |
| `EV-047` | Hugging Face PubMedQA | [`pubmedqa:train:row_99:pmid_24785562`](https://huggingface.co/datasets/qiaojin/PubMedQA) | 2019 | Is dexamethasone an effective alternative to oral prednisone in the treatment of pediatric a... | `RULE-DOSE-05` | `SAFE_BASELINE` | mit |
| `EV-048` | NLM RxNav | [`RxCUI:161`](https://rxnav.nlm.nih.gov/REST/rxcui/161/properties.json) | 2026 | RxNorm Ingredient Concept 161: acetaminophen (TTY=IN) | `RULE-CODE-01` | `HAZ-005` | Public Domain (U.S. National Library of Medicine) |
| `EV-049` | NLM RxNav | [`RxCUI:5640`](https://rxnav.nlm.nih.gov/REST/rxcui/5640/properties.json) | 2026 | RxNorm Ingredient Concept 5640: ibuprofen (TTY=IN) | `RULE-CODE-01` | `HAZ-005` | Public Domain (U.S. National Library of Medicine) |
| `EV-050` | NLM RxNav | [`RxCUI:723`](https://rxnav.nlm.nih.gov/REST/rxcui/723/properties.json) | 2026 | RxNorm Ingredient Concept 723: amoxicillin (TTY=IN) | `RULE-CODE-01` | `HAZ-005` | Public Domain (U.S. National Library of Medicine) |
| `EV-051` | NLM Clinical Tables LOINC | [`LOINC:2823-3`](https://clinicaltables.nlm.nih.gov/api/loinc_items/v3/search?terms=2823-3) | 2026 | LOINC 2823-3: Potassium [Moles/volume] in Serum or Plasma | `RULE-LAB-01` | `HAZ-004` | LOINC License (Regenstrief Institute / NLM Public API) |
| `EV-052` | NIH DailyMed | [`DailyMed:05618d62-ebec-4d30-989d-999891977e0e`](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=05618d62-ebec-4d30-989d-999891977e0e) | 2026 | ACETAMINOPHEN TABLET [REMEDYREPACK INC.] | `RULE-DOSE-01` | `SAFE_BASELINE` | Public Domain (U.S. NLM / FDA DailyMed SPL) |
| `EV-053` | NIH DailyMed | [`DailyMed:113dd693-6abe-1a0f-e063-6394a90a167e`](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=113dd693-6abe-1a0f-e063-6394a90a167e) | 2026 | AMAZON BASIC CARE IBUPROFEN (IBUPROFEN) TABLET [AMAZON.COM SERVICES LLC] | `RULE-DOSE-02` | `SAFE_BASELINE` | Public Domain (U.S. NLM / FDA DailyMed SPL) |
| `EV-054` | NIH DailyMed | [`DailyMed:2700df91-c5ef-4931-9ad7-a3c1c146ccac`](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=2700df91-c5ef-4931-9ad7-a3c1c146ccac) | 2026 | AMOXICILLIN TABLET, FILM COATED [QPHARMA, INC.] | `RULE-DOSE-04` | `SAFE_BASELINE` | Public Domain (U.S. NLM / FDA DailyMed SPL) |
| `EV-055` | Spain AEMPS CIMA | [`CIMA:77758`](https://cima.aemps.es/cima/dochtml/ft/77758/FT_77758.html) | 2026 | PARACETAMOL ABAMED 1 G COMPRIMIDOS EFG | `RULE-DOSE-01` | `SAFE_BASELINE` | Public Domain (Spain AEMPS CIMA) |
| `EV-056` | Spain AEMPS CIMA | [`CIMA:67278`](https://cima.aemps.es/cima/dochtml/ft/67278/FT_67278.html) | 2026 | IBUPROFENO CINFAMED 400 mg COMPRIMIDOS RECUBIERTOS CON PELICULA EFG | `RULE-DOSE-02` | `SAFE_BASELINE` | Public Domain (Spain AEMPS CIMA) |
| `EV-057` | Spain AEMPS CIMA | [`CIMA:62586`](https://cima.aemps.es/cima/dochtml/ft/62586/FT_62586.html) | 2026 | AMOXICILINA CINFA 500 MG CÁPSULAS DURAS EFG | `RULE-DOSE-04` | `SAFE_BASELINE` | Public Domain (Spain AEMPS CIMA) |

## Next steps

PDCA Cycle 6 evaluates [`real_world_events.jsonl`](../data/real_world_events.jsonl)
and [`openfda_faers_events.jsonl`](../data/openfda_faers_events.jsonl) alongside
the synthetic suite in the three-track harness (`eval/`), verifies both corpora
against a live `TimescaleDB` + `pgvector` service in CI
([`verify_live_db.py`](../eval/verify_live_db.py)), and shows all three tracks
in the static judge interface (`web/judge.html`). Quality gates and CAPAs are
tracked in [`pdca-qms.md`](pdca-qms.md).
