# Authority and applicability trace

**Stage 1 ? December 11, 2026.** The independent registry classifier matched the resolver on all 1,267 chunks. The main discrepancy is between the benchmark's current-rule eligibility and deterministic citation binding. The audit marked **23 slots across 12 scenarios for an R8 human ruling**. This meets the confirmation threshold before Stage 2. Gold_v1 and its thresholds stay frozen.

## Baseline and inputs

Git started on main at `0f9dbbd` with uncommitted work. Coverage-first cards, selection, adaptive retrieval and the diagnostic CPU reranker were moved to the local `experiment/coverage-first` worktree under `data/processed/worktrees/coverage-first`. The experiment lives in that worktree as uncommitted changes. The reports remain in main. Main now defaults to `sparse_page_diverse` with 12 initial chunks. The original path is selectable with `RETRIEVAL_PROFILE=analyzer_rrf`.

- Frozen optimization SHA-256 `4f07fdc789e0c4d16474291a47f218d51be1dd832fa839dc98ac5794909dca74`.
- Qdrant fingerprint `5c204186294d9fcd199423b6dd064f248c9d060e0233d3710bcad40a28f15d77`.
- Amendment registry SHA-256 `15c8f3290061bb1857c8a7d0408151771c44b9a2af3732008b0d870c007b3953`.
- Gold scoring date **2026-12-09** for all 22 scenarios. There are 57 key points, 97 scored support slots and one unscored key point. Every scored slot is a singleton support set in this snapshot. The 131 stored quotations map to the listed slots.
- Unchanged strict gold_v1 support replays at **69.50%** for the fixed candidate union and **54.25%** after sparse-12 amendment expansion. Both reproduce the published coverage-first comparison. Holdout data was outside the audit.

## What produced the 17 earlier authority misses

The historical ceiling script's `ceiling()` miss loop first checked strict eligibility in the 12-chunk seed, then the full candidate union. A missed point with a complete raw anchor set in the pool but no eligible support was assigned `authority`. It also assigned `authority` when the whole indexed corpus lacked any eligible support for the point. These are measurement labels.

```python
# Gold_v1 strict support used by scripts/retrieval_lab.py::evidence_metrics.
matching_anchor and (
    scope == "historical"
    or (
        status in ({"candidate"} if scope == "current" else
                   {"candidate", "review_required", "ambiguous"})
        and (scope != "current" or not current_scope_excluded(hit, gold_exclusions))
    )
)
# Every anchor in at least one acceptable support set must satisfy the predicate.
```

`current_scope_excluded()` is a separate gold-only exclusion in `planner/retrieval_eval.py`. A listed document-wide exclusion always matches. A listed page matches if the section is omitted, matches the listed section, or the listed section is free text that cannot be resolved safely as a numbered scope.

`planner/citations.py::bind_citation` checks supplied IDs, blocks historical, future, superseded and amended evidence, blocks historical footnotes, revision marks, non-operative or quarantined chunks, and requires trusted OCR or corrected text on configured override pages. For a current-rule claim it also blocks an effective partial-amendment target with possible scope. It checks the normalized verbatim quote against the same supplied chunk. A conflict-linked `ambiguous` status alone does not fail binding. The semantic verifier still decides whether the passage supports the proposed claim.

Those original **17 points** span **21 alternative slots**. The trace classifies 13 slots as R8, 7 as R4 and 1 as R1. Across all slots, 23 R8 records have a conflict-linked `ambiguous` status. Binding accepted a trusted-source probe on all 23 and accepted a stored gold quote on 20. A binding acceptance alone supplies no grounds to relabel a gold role or loosen applicability.

## Independent registry classification

Reference input is `config/amendments.yaml`, each chunk's own section, text and intrinsic metadata, and the frozen date. Source publication and effective dates come from the indexed source metadata available in the payload. The classifier does not import the production resolver or gold. It independently checks future dates, human approval, source and target anchors, whole-document replacement, scoped sections and conflict anchors. Comparison includes the result status, all relationship edge IDs, roles, scope and activation states, and all conflict IDs.

| Status | Resolver | Reference |
| --- | ---: | ---: |
| candidate | 536 | 536 |
| historical | 554 | 554 |
| superseded | 121 | 121 |
| amended | 0 | 0 |
| ambiguous | 56 | 56 |
| review_required | 0 | 0 |
| future | 0 | 0 |

**Mismatches to list ? 0.**

Spot checks agree with the existing guards. The active doc_13 p21 chunks carry a possible a07 target and the validator rejects a current-rule quote as inactive. Doc_03 p3 uses `rendered_page_ocr`. Doc_11 p42 is `ambiguous` under c01 and c05 and stays in unresolved conflict handling; a verbatim quote from it can still bind. Doc_11 p41 is a clarification target under a09, so the partial-amendment-specific binding rejection does not trigger there.

## Paragraph duplicate and authority audit

Scanned **5,598** paragraph spans. Archived page paragraphs were matched back to trusted indexed chunks by five-word shingle containment, with a trusted-chunk paragraph fallback for unmatched material. Jaccard ? 0.85 produced **376** connected diagnostic clusters and **5,725** duplicate-threshold pairs; 188 pairs differ in detected numeric or modal/negation markers. Jaccard in [0.50, 0.85) produced **906** separate variant pairs. Clusters preserve each paragraph and source, with no merges or equivalence credit. Cluster membership alone does not establish legal equivalence or transitivity.

`in_pool_alias` requires a directly matched duplicate-threshold paragraph from an unlisted anchor, compatible marker signature, scope eligibility and no lower authority rank. It also requires the stored quote on both paragraph texts when a quote is available. Variant links appear separately and never satisfy a slot.

Flagged anchors cover **49 slots**. Superseded anchors ? 0. Versioned or consolidated anchors ? 48. FAQ anchors ? 1. Lower-authority duplicate-cluster members with unlisted higher-authority anchors ? 0. These flags identify review candidates.

| Gold anchor | Flag | Key points and alternative number |
| --- | --- | --- |
| doc_09:p2 | FAQ | S02.k01 (3) |
| doc_11:p1 | versioned_or_consolidated | S20.k02 (1) |
| doc_11:p21 | versioned_or_consolidated | S01.k07 (1), S04.k02 (2), S08.k01 (1), S08.k02 (1) |
| doc_11:p40 | versioned_or_consolidated | S11.k01 (1) |
| doc_11:p41 | versioned_or_consolidated | S06.k01 (1), S06.k02 (1), S17.k01 (1), S17.k02 (1) |
| doc_11:p42 | versioned_or_consolidated | S01.k04 (1), S01.k05 (1), S03.k01 (1), S06.k03 (1), S11.k02 (1), S14.k01 (2), S14.k02 (1) |
| doc_11:p43 | versioned_or_consolidated | S01.k04 (4), S01.k05 (2), S03.k02 (1), S14.k01 (3) |
| doc_11:p45 | versioned_or_consolidated | S01.k04 (2), S01.k06 (1), S02.k05 (1), S07.k03 (3), S14.k01 (4) |
| doc_11:p46 | versioned_or_consolidated | S01.k03 (1), S02.k03 (1), S07.k03 (2), S09.k01 (1), S10.k02 (1), S17.k02 (2), S21.k01 (1) |
| doc_11:p47 | versioned_or_consolidated | S01.k03 (2), S06.k03 (2), S07.k03 (1), S09.k01 (2), S21.k01 (2) |
| doc_11:p52 | versioned_or_consolidated | S02.k01 (1), S02.k02 (1), S02.k03 (4), S09.k03 (1), S13.k01 (1), S13.k02 (1) |
| doc_11:p57 | versioned_or_consolidated | S02.k04 (4), S18.k01 (2) |
| doc_14:p21 | versioned_or_consolidated | S19.k01 (1), S19.k02 (1) |

## Ordered reason codes

R1?R10 are evaluated in order for slots with a diagnostic failure. R1 requires neither an exact pool anchor nor a qualifying alias. R4 is a review flag for possible page overreach, without a finding that the page annotation is wrong. R8 indicates a role or authority question for a human reviewer. R9 requires explicit source evidence of a missing relationship; similarity is insufficient. The trace separates simple selection loss without companions because R6 requires a companion. A key point with alternatives can appear under multiple codes.

| Code | Slots | Distinct key points | Distinct scenarios | Meaning |
| --- | ---: | ---: | ---: | --- |
| R1 | 11 | 6 | 4 | Exact anchor and qualifying diagnostic alias absent from candidate pool |
| R2 | 0 | 0 | 0 | Qualifying duplicate passage present but alias absent from gold_v1 |
| R3 | 0 | 0 | 0 | Superseded anchor with an exact authoritative replacement passage candidate |
| R4 | 11 | 11 | 8 | Page-marked ambiguous and no matching conflict section confirmed for the gold quotation |
| R5 | 0 | 0 | 0 | Required amending companion absent from pool |
| R6 | 0 | 0 | 0 | Required amending companion in pool and absent from expanded context |
| R7 | 0 | 0 | 0 | Registered conflict/open-question evidence missing an opposing source anchor in context |
| R8 | 23 | 20 | 12 | Gold role or authority eligibility needs human ruling |
| R9 | 0 | 0 | 0 | Missing registry edge confirmed by explicit source text |
| R10 | 0 | 0 | 0 | Resolver/reference classification discrepancy |
| OK | 34 | 28 | 15 | Slot met strict eligibility in expanded context and any diagnosed companion check |
| SELECTION | 18 | 17 | 10 | Strict-eligible candidate available in pool and missed in expanded context, with no diagnosed companion requirement |
| NO_GOLD | 1 | 1 | 1 | Unscored key point with no support set, shown once for completeness |

R8 review set (20 key points) ? S01.k01, S01.k02, S01.k04, S01.k05, S01.k06, S01.k07, S02.k01, S03.k03, S04.k02, S06.k03, S08.k01, S08.k02, S10.k01, S10.k02, S11.k01, S11.k02, S12.k01, S14.k01, S15.k01, S17.k01.

Companion flags use effective scoped amendment source anchors and, for open questions, another eligible anchor in the registered conflict. An anchor match is only an availability check. It does not resolve the conflict, prove the passages oppose each other, or modify a gold support set. The S14 threshold open question had both doc_03 p3 and doc_11 p42 in expanded context.

## Top five authority traces in full

The list uses the lowest matched pool rank among prior authority misses, with at most one row per scenario. Rank is the best one-based position from any per-concern merged hybrid list or the raw sparse list. The CSV records all slots, including alternatives outside the top five.

### 1. S06.k01 ? doc_11:p41 ? R4

```json
{
  "scenario": "S06",
  "key_point": "S06.k01",
  "role_v1": "plan",
  "support_set": 1,
  "slot": 1,
  "gold_anchors": "doc_11:p41",
  "gold_quote_sections": "8.3.2.1 item 3",
  "alias_cluster_ids": "D0006|D0010|D0011|D0012|D0013|D0014",
  "candidate_alias_pages": "",
  "unmerged_variant_pages": "doc_03:p2|doc_04:p1|doc_08:p1",
  "in_pool_exact": true,
  "in_pool_alias": false,
  "best_pool_rank": 1,
  "best_alias_rank": "",
  "matched_chunk_id": "83679c439c5e9063ed9f3de8434e40f06dcad9a9fae896930b95e6f03f14770f",
  "matched_chunk_best_rank": 1,
  "status": "ambiguous",
  "registry_edge_ids": "a09:target:possible:effective",
  "conflict_ids": "c03|c05",
  "reference_status": "ambiguous",
  "failed_predicate": "gold_v1:ambiguous != candidate",
  "validator_authority_probe": "accepted",
  "validator_gold_quote": "accepted",
  "companion_required": false,
  "companion_in_pool": "",
  "companion_in_context": "",
  "companion_edge_ids": "",
  "matched_companion_anchors": "",
  "in_12_context": true,
  "in_expanded_12_context": true,
  "strict_pool": false,
  "strict_context": false,
  "anchor_flags": "versioned_or_consolidated",
  "prior_key_point_diagnosis": "authority",
  "reason_code": "R4",
  "snippet": "nt may give only one static IP address (primary), or provide additional Static IP address (secondary) for the purpose of connectivity redundancy. 3. Multiple API keys can be given to the same client ("
}
```

### 2. S08.k01 ? doc_11:p21 ? R8

```json
{
  "scenario": "S08",
  "key_point": "S08.k01",
  "role_v1": "plan",
  "support_set": 1,
  "slot": 1,
  "gold_anchors": "doc_11:p21",
  "gold_quote_sections": "3.2|3.2",
  "alias_cluster_ids": "D0006|D0089|D0090|D0091|D0092|D0093|D0094",
  "candidate_alias_pages": "",
  "unmerged_variant_pages": "doc_04:p1|doc_08:p1|doc_10:p17",
  "in_pool_exact": true,
  "in_pool_alias": false,
  "best_pool_rank": 1,
  "best_alias_rank": "",
  "matched_chunk_id": "2bd266e0d8ccd9c726ddb0d4209911b74823961e5c4083ce709e0f32d1e4f93d",
  "matched_chunk_best_rank": 1,
  "status": "ambiguous",
  "registry_edge_ids": "a10:source:possible:effective",
  "conflict_ids": "c04",
  "reference_status": "ambiguous",
  "failed_predicate": "gold_v1:ambiguous != candidate",
  "validator_authority_probe": "accepted",
  "validator_gold_quote": "accepted",
  "companion_required": false,
  "companion_in_pool": "",
  "companion_in_context": "",
  "companion_edge_ids": "",
  "matched_companion_anchors": "",
  "in_12_context": true,
  "in_expanded_12_context": true,
  "strict_pool": false,
  "strict_context": false,
  "anchor_flags": "versioned_or_consolidated",
  "prior_key_point_diagnosis": "authority",
  "reason_code": "R8",
  "snippet": " report. Further, Individual Tech savvy client is not required to participate in the monthly mock trading sessions as the responsibility of outcome (Profit/Loss) is with the Tach-savvy client itself s"
}
```

### 3. S10.k01 ? doc_12:p2 ? R8

```json
{
  "scenario": "S10",
  "key_point": "S10.k01",
  "role_v1": "not_allowed",
  "support_set": 1,
  "slot": 1,
  "gold_anchors": "doc_12:p2",
  "gold_quote_sections": "2",
  "alias_cluster_ids": "D0007",
  "candidate_alias_pages": "",
  "unmerged_variant_pages": "",
  "in_pool_exact": true,
  "in_pool_alias": false,
  "best_pool_rank": 1,
  "best_alias_rank": "",
  "matched_chunk_id": "01e75af54d5fd51ace73b5a9971998b28dc8d7e492b1ef24b6609af6318204bc",
  "matched_chunk_best_rank": 1,
  "status": "ambiguous",
  "registry_edge_ids": "a08:source:possible:effective|a09:source:possible:effective",
  "conflict_ids": "c02|c03",
  "reference_status": "ambiguous",
  "failed_predicate": "gold_v1:ambiguous != candidate",
  "validator_authority_probe": "accepted",
  "validator_gold_quote": "accepted",
  "companion_required": false,
  "companion_in_pool": "",
  "companion_in_context": "",
  "companion_edge_ids": "",
  "matched_companion_anchors": "",
  "in_12_context": true,
  "in_expanded_12_context": true,
  "strict_pool": false,
  "strict_context": false,
  "anchor_flags": "",
  "prior_key_point_diagnosis": "authority",
  "reason_code": "R8",
  "snippet": "ail Investors' for Algorithmic Trading. Any such case of misclassification or misuse of 'Static IPs' will be treated as a violation of SEBI and Exchange guidelines. 3. Trading Members who are register"
}
```

### 4. S15.k01 ? doc_12:p2 ? R4

```json
{
  "scenario": "S15",
  "key_point": "S15.k01",
  "role_v1": "plan",
  "support_set": 2,
  "slot": 1,
  "gold_anchors": "doc_12:p2",
  "gold_quote_sections": "3",
  "alias_cluster_ids": "D0007",
  "candidate_alias_pages": "",
  "unmerged_variant_pages": "",
  "in_pool_exact": true,
  "in_pool_alias": false,
  "best_pool_rank": 1,
  "best_alias_rank": "",
  "matched_chunk_id": "01e75af54d5fd51ace73b5a9971998b28dc8d7e492b1ef24b6609af6318204bc",
  "matched_chunk_best_rank": 1,
  "status": "ambiguous",
  "registry_edge_ids": "a08:source:possible:effective|a09:source:possible:effective",
  "conflict_ids": "c02|c03",
  "reference_status": "ambiguous",
  "failed_predicate": "gold_v1:ambiguous != candidate",
  "validator_authority_probe": "accepted",
  "validator_gold_quote": "accepted",
  "companion_required": false,
  "companion_in_pool": "",
  "companion_in_context": "",
  "companion_edge_ids": "",
  "matched_companion_anchors": "",
  "in_12_context": true,
  "in_expanded_12_context": true,
  "strict_pool": false,
  "strict_context": false,
  "anchor_flags": "",
  "prior_key_point_diagnosis": "authority",
  "reason_code": "R4",
  "snippet": "stering such \"Tech-Savvy Retail Client\" shall take an undertaking from such clients that \"such clients meet the requirements of the SEBI definition of 'Tech-savvy' Retail clients i.e. they are Retail "
}
```

### 5. S17.k01 ? doc_11:p41 ? R8

```json
{
  "scenario": "S17",
  "key_point": "S17.k01",
  "role_v1": "plan",
  "support_set": 1,
  "slot": 1,
  "gold_anchors": "doc_11:p41",
  "gold_quote_sections": "",
  "alias_cluster_ids": "D0006|D0010|D0011|D0012|D0013|D0014",
  "candidate_alias_pages": "",
  "unmerged_variant_pages": "doc_03:p2|doc_04:p1|doc_08:p1",
  "in_pool_exact": true,
  "in_pool_alias": false,
  "best_pool_rank": 1,
  "best_alias_rank": "",
  "matched_chunk_id": "0311bf0f16336cde95a6d1192c2d4f60031dad43c9cfc833e4101d6f8d2af5ae",
  "matched_chunk_best_rank": 1,
  "status": "ambiguous",
  "registry_edge_ids": "a09:target:possible:effective",
  "conflict_ids": "c03|c05",
  "reference_status": "ambiguous",
  "failed_predicate": "gold_v1:ambiguous != candidate",
  "validator_authority_probe": "accepted",
  "validator_gold_quote": "accepted",
  "companion_required": false,
  "companion_in_pool": "",
  "companion_in_context": "",
  "companion_edge_ids": "",
  "matched_companion_anchors": "",
  "in_12_context": true,
  "in_expanded_12_context": true,
  "strict_pool": false,
  "strict_context": false,
  "anchor_flags": "versioned_or_consolidated",
  "prior_key_point_diagnosis": "authority",
  "reason_code": "R8",
  "snippet": "r mapped static IP addresses as needed, but not more than once a calendar week. Clients may reach out to the broker in extraordinary cases where they have already updated the static IP once a week but"
}
```

## Reproduction

The two local Stage 1 scripts are stored under `data/processed/authority_stage1/`. Run `capture.py` inside the existing API image against the restored isolated Qdrant collection with the same mounts as the [retrieval report](retrieval_improvement.md#reproduce). It only reads the corpus and the frozen optimization split and stores IDs and ranks. Run `analyze.py` at the workspace root with `PYTHONPATH` set to the workspace. It uses the saved pool, writes the CSV and stores the intermediate reference classification summary. No stages call external model providers.

### Pure reference classifier

```python
import re
from datetime import date

SECTION = re.compile(r"(?:(?:[A-Z]\.)?\d+(?:\.\d+)*)(?:\([a-z0-9]+\))*", re.I)

def canonical_section(value):
    return re.sub(r"^(?:regulation|section)\s+", "", (value or "").strip(), flags=re.I).casefold()

def section_headers(text):
    """Read bounded structural section numbers from the start of each trusted line."""
    result = []
    for line_no, line in enumerate(text.splitlines()):
        stripped = canonical_section(line)
        prefix = SECTION.match(stripped)
        if prefix and re.match(r"^[.)]?(?:\s|$)", stripped[prefix.end():]):
            result.append((line_no, prefix[0]))
    return result

def registry_scope(edge, chunk):
    """Reference scope from explicit YAML selectors and the input chunk's structure."""
    if edge["kind"] == "superseded_whole":
        return "exact"
    if edge["target_pages"] and chunk.page not in edge["target_pages"]:
        return "outside"
    applicable = {canonical_section(x) for x in edge["affected_sections"] if x.strip()}
    numbered = section_headers(chunk.trusted_text)
    section_seen = {value for _, value in numbered}
    hint = canonical_section(chunk.section)
    if applicable & (section_seen | {hint}):
        if numbered and numbered[0] == (0, numbered[0][1]) and numbered[0][1] in applicable and section_seen <= applicable:
            return "exact"
        return "possible"
    compared = section_seen | applicable | {hint}
    if hint and section_seen and applicable and all(SECTION.fullmatch(x) for x in compared):
        for observed in section_seen | {hint}:
            for expected in applicable:
                if any(observed.startswith(expected + sep) or expected.startswith(observed + sep) for sep in (".", "(")):
                    return "possible"
        return "outside"
    return "possible"

def input_is_future(chunk, as_of):
    dates = (chunk.source_effective_date,
             chunk.source_date if chunk.source_date_kind in {"publication_or_parent_circular_date","version_cutoff"} else None)
    return any(value and date.fromisoformat(value) > as_of for value in dates)

def reference_classify(registry, chunk, document_headers, as_of):
    """Pure classification from YAML edges, supplied intrinsic metadata and as-of date."""
    relevant = []
    for edge in registry["amendments"]:
        effective = date.fromisoformat(edge["effective"]) if edge["effective"] else None
        state = (
            "future" if (effective and effective > as_of) or input_is_future(document_headers[edge["source"]], as_of)
            else "advisory" if edge["review_status"] != "human_approved"
            else "effective" if effective else "date_unknown"
        )
        if chunk.document_id == edge["source"] and chunk.page in edge["source_pages"]:
            relevant.append((edge["id"], "source", "possible", state, edge["kind"]))
        if chunk.document_id == edge["target"]:
            scope = registry_scope(edge, chunk)
            if scope != "outside":
                relevant.append((edge["id"], "target", scope, state, edge["kind"]))
    conflicts = tuple(
        c["id"] for c in registry["conflicts"]
        if (chunk.document_id, chunk.page) in {(a["document_id"], a["page"]) for a in c["anchors"]}
    )
    live = [(kind, scope) for _, role, scope, state, kind in relevant if role == "target" and state == "effective"]
    if chunk.regulatory_status == "non_operative" or chunk.content_type in {"footnote_history","revision_marked"}:
        status = "historical"
    elif input_is_future(chunk, as_of):
        status = "future"
    elif ("superseded_whole", "exact") in live:
        status = "superseded"
    elif ("amended_part", "exact") in live:
        status = "amended"
    elif conflicts or ("amended_part", "possible") in live:
        status = "ambiguous"
    elif chunk.regulatory_status == "review_required" or chunk.document_status == "revision_status_unverified":
        status = "review_required"
    else:
        status = "candidate"
    return status, tuple(sorted(relevant)), tuple(sorted(conflicts))
```

## Verification

The full regression suite passed **195 tests with Redis**. Ruff lint, formatting and git diff checks passed. The API test fixture supplies a synchronous token counter for the new default profile.

## Stage gate

Stage 1 ends at this report. The R8 review set crosses the confirmation threshold. R4 and R1 also reach the three-scenario threshold. No authority expansion, authoritative alias routing, index update or revised metric was applied.
