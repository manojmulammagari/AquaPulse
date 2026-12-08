from __future__ import annotations

import csv
from pathlib import Path

import pytest

from validator.advisory_validator import AdvisoryValidator, generate_safe_template

EXPORTS_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"

ALL_DISTRICTS = [
    "Bagalkot",
    "Bangalore Rural",
    "Bangalore Urban",
    "Gadag",
    "Mysore",
    "Hassan",
]


@pytest.fixture
def bangalore_urban_data():
    district = {
        "district_id": "218",
        "state_name": "Karnataka",
        "district_name": "Bangalore Urban",
        "geojson_code": "KA_218",
        "station_count": "94",
        "monsoon_seasons_available": "4",
        "is_insufficient_data": "False",
    }
    score = {
        "score_id": "SCR_218_202507",
        "district_id": "218",
        "year_month": "2025-07",
        "risk_score": "0.4135",
        "risk_tier": "Medium",
        "mode_label": "Advisory Only",
        "historical_match_x": "1",
        "historical_match_y": "1",
        "confidence_label": "Low — 1 season",
        "last_updated_at": "2026-11-24T08:15:00Z",
    }
    drivers = [
        {
            "driver_id": "DRV_SCR_218_202507_1",
            "score_id": "SCR_218_202507",
            "rank": "1",
            "feature_name": "coliform_mean_roll3m",
            "feature_value": "825.0",
            "shap_contribution": "0.3125",
            "plain_label": "Trailing 3-Month Mean Fecal Coliform — Raises Risk",
        }
    ]
    return district, score, drivers


@pytest.fixture
def gadag_data():
    district = {
        "district_id": "229",
        "state_name": "Karnataka",
        "district_name": "Gadag",
        "geojson_code": "KA_229",
        "station_count": "0",
        "monsoon_seasons_available": "0",
        "is_insufficient_data": "True",
    }
    score = {
        "score_id": "SCR_229_202507",
        "district_id": "229",
        "year_month": "2025-07",
        "risk_score": "",
        "risk_tier": "Insufficient",
        "mode_label": "Advisory Only",
        "historical_match_x": "0",
        "historical_match_y": "0",
        "confidence_label": "Insufficient — 0 seasons",
        "last_updated_at": "2026-11-24T08:15:00Z",
    }
    return district, score, []


def test_safe_template_passes_validator(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    text = generate_safe_template(district, score, drivers)

    result = validator.validate(text, district, score, drivers)
    assert result.passed is True
    assert result.block_reason is None
    assert result.audit_event is None
    assert validator.block_rate == 0.0


def test_custom_valid_advisory_passes(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    text = (
        "Bangalore Urban (2025-07) shows Medium risk at 0.4135. "
        "A similar pattern occurred in 1 of 1 past monsoons. Historical match, never a cause."
    )

    result = validator.validate(text, district, score, drivers)
    assert result.passed is True
    assert result.advisory_text == text


def test_blocks_altered_risk_score(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = (
        "Bangalore Urban (2025-07) shows Medium risk at 0.9200. "
        "Matched 1 of 1 past monsoons. Historical match, never a cause."
    )

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Unverified numeric value" in (result.block_reason or "")
    assert "0.4135" in result.advisory_text
    assert result.audit_event["event_type"] == "Validator_Blocked"


def test_blocks_missing_risk_score(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = (
        "Bangalore Urban (2025-07) shows Medium risk. "
        "Matched 1 of 1 past monsoons. Historical match, never a cause."
    )

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Missing exact risk_score" in (result.block_reason or "")


def test_blocks_altered_x_of_y_monsoon_count(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = (
        "Bangalore Urban (2025-07) shows Medium risk at 0.4135. "
        "A similar pattern preceded a rise in 3 of 4 past monsoons."
    )

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Historical match mismatch" in (result.block_reason or "")
    assert "1 of 1" in result.advisory_text


def test_blocks_wrong_district_name(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = (
        "Bangalore Urban and Mysore (2025-07) show Medium risk at 0.4135. "
        "Matched 1 of 1 past monsoons."
    )

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Wrong district name" in (result.block_reason or "")
    assert "Mysore" not in result.advisory_text


def test_blocks_missing_district_name(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = "Medium risk (0.4135) for 2025-07 across 1 of 1 past monsoons."

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Missing target district name" in (result.block_reason or "")


def test_blocks_causal_language(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = (
        "High coliform in Bangalore Urban (2025-07) causes typhoid outbreaks "
        "(score 0.4135, 1 of 1 past monsoons)."
    )

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Causal language detected" in (result.block_reason or "")
    assert "never a cause" in result.advisory_text.lower()


def test_gadag_insufficient_template_passes(gadag_data):
    district, score, drivers = gadag_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    text = generate_safe_template(district, score, drivers)

    result = validator.validate(text, district, score, drivers)
    assert result.passed is True
    assert "Insufficient Data" in result.advisory_text


def test_gadag_blocks_fabricated_score(gadag_data):
    district, score, drivers = gadag_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = "Gadag (2025-07): Insufficient data, estimated risk score 0.55."

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Fabricated numeric value" in (result.block_reason or "")
    assert "0.55" not in result.advisory_text


def test_gadag_blocks_missing_insufficient_label(gadag_data):
    district, score, drivers = gadag_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    bad_text = "Gadag (2025-07) looks safe with low waterborne risk."

    result = validator.validate(bad_text, district, score, drivers)
    assert result.passed is False
    assert "Insufficient" in (result.block_reason or "")


def test_block_rate_counter_increments(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)

    good = generate_safe_template(district, score, drivers)
    bad = "Bangalore Urban (2025-07) score 0.9999 causes outbreaks."

    validator.validate(good, district, score, drivers)
    validator.validate(bad, district, score, drivers)

    assert validator.total_checked == 2
    assert validator.total_blocked == 1
    assert validator.block_rate == pytest.approx(0.5)


def test_real_csv_exports_bangalore_and_gadag():
    with open(EXPORTS_DIR / "districts.csv", encoding="utf-8") as f:
        districts = {r["district_id"]: r for r in csv.DictReader(f)}
    with open(EXPORTS_DIR / "monthly_scores.csv", encoding="utf-8") as f:
        scores = {r["score_id"]: r for r in csv.DictReader(f)}
    with open(EXPORTS_DIR / "drivers.csv", encoding="utf-8") as f:
        drivers_by_score: dict[str, list[dict[str, str]]] = {}
        for r in csv.DictReader(f):
            drivers_by_score.setdefault(r["score_id"], []).append(r)

    validator = AdvisoryValidator([d["district_name"] for d in districts.values()])

    for did, sid in [("218", "SCR_218_202507"), ("229", "SCR_229_202507")]:
        d_row = districts[did]
        s_row = scores[sid]
        drv_rows = drivers_by_score.get(sid, [])
        text = generate_safe_template(d_row, s_row, drv_rows)
        res = validator.validate(text, d_row, s_row, drv_rows)
        assert res.passed is True, f"Failed for {sid}: {res.block_reason}"

def test_all_1620_real_rows_pass_safe_template():
    with open(EXPORTS_DIR / "districts.csv", encoding="utf-8") as f:
        districts = {r["district_id"]: r for r in csv.DictReader(f)}
    with open(EXPORTS_DIR / "monthly_scores.csv", encoding="utf-8") as f:
        scores = list(csv.DictReader(f))
    with open(EXPORTS_DIR / "drivers.csv", encoding="utf-8") as f:
        drivers_by_score: dict[str, list[dict[str, str]]] = {}
        for r in csv.DictReader(f):
            drivers_by_score.setdefault(r["score_id"], []).append(r)

    assert len(districts) == 27
    assert len(scores) == 1620

    validator = AdvisoryValidator([d["district_name"] for d in districts.values()])
    insufficient_count = 0

    for s_row in scores:
        d_row = districts[s_row["district_id"]]
        drv_rows = drivers_by_score.get(s_row["score_id"], [])
        text = generate_safe_template(d_row, s_row, drv_rows)
        res = validator.validate(text, d_row, s_row, drv_rows)
        assert res.passed is True, f"False block on {s_row['score_id']}: {res.block_reason}"
        if s_row["risk_tier"] == "Insufficient":
            insufficient_count += 1

    assert insufficient_count == 60
    assert validator.total_checked == 1620
    assert validator.total_blocked == 0
    assert validator.block_rate == 0.0


def test_blocks_subtle_0001_score_drift(bangalore_urban_data):
    district, score, drivers = bangalore_urban_data
    validator = AdvisoryValidator(ALL_DISTRICTS)
    drifted_text = (
        "Bangalore Urban (2025-07) shows Medium risk at 0.4136. "
        "A similar pattern occurred in 1 of 1 past monsoons. Historical match, never a cause."
    )

    result = validator.validate(drifted_text, district, score, drivers)
    assert result.passed is False
    assert "Unverified numeric value" in (result.block_reason or "")
    assert "0.4135" in result.advisory_text