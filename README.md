# AquaPulse — District-Level Waterborne Outbreak Early Warning & Governance System

[![AquaPulse QA CI](https://github.com/manojmulammagari/AquaPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/manojmulammagari/AquaPulse/actions/workflows/ci.yml)

**Track:** Healthcare & Environmental (GenHacks 2026)  
**Scope:** 27 Districts of Karnataka, India | 60 Monthly Windows (`2021-01` to `2025-12`, 1,620 district-months)

---

## Overview

AquaPulse combines water-quality telemetry, meteorological signals, and historical outbreak records into an auditable district-level advisory pipeline. Every prediction carries explicit uncertainty labels, SHAP feature attributions, and a deterministic QA gate that blocks unverified numbers or causal claims before any advisory reaches public health officers.

---

## Completed Architecture (Steps 1–3)

### Step 1 — Real-Data Ingestion & Feature Engineering (`data/`)
* Built `data/processed/district_month_master.csv` covering **27 Karnataka districts × 60 months** (`1,620` rows).
* Enforced explicit data-sufficiency gating: **Gadag (`district_id = 229`)** is flagged `is_insufficient_data = True` and assigned `risk_tier = "Insufficient"` with `risk_score = NaN` rather than fabricating scores from sparse telemetry.

### Step 2 — Chronological ML Pipeline & SHAP Explainability (`ml/`, `data/exports/`)
* Evaluated strictly on a locked **2025 monsoon holdout** (`50.00%` recall vs. `33.33%` baseline; `0.1277` F1 vs. `0.1600` baseline), automatically activating `mode_label = "Advisory Only"`.
* Exported production artifacts in `data/exports/`:
  * `districts.csv` (`27 × 7`)
  * `monthly_scores.csv` (`1,620 × 10`)
  * `drivers.csv` (`4,680 × 7` — top 3 signed SHAP drivers per scored district-month)
  * `eval_summary.json` & `robustness_report.json`

### Step 3 — Momen Backend, Deterministic QA Validator & Automated CI (`validator/`, `tests/`, `docs/`)
* **Momen 6-Table Relational Backend (`docs/momen_backend_spec.md`):**
  * Imported `districts` (27 rows), `monthly_scores` (1,620 rows with nullable `risk_score` for Gadag), and `drivers` (4,680 rows).
  * Configured operational tables (`alerts`, `subscriptions`, `audit_log`) and 2 Actionflows (`ingest_monthly_score` and `trigger_high_risk_alert`).
* **Zero-Hallucination QA Validator (`validator/advisory_validator.py`):**
  * Pure Python standard-library module extracting every numeric token, `X of Y` monsoon ratio, district name, and causal phrase from candidate advisories.
  * Blocks any mismatch against `monthly_scores` + `drivers`, increments the block-rate counter, emits a `Validator_Blocked` audit payload, and falls back to a deterministic safe template (`"Historical match, never a cause."`).
* **Automated Pytest Suite & GitHub Actions CI (`tests/test_validator.py`, `.github/workflows/ci.yml`):**
  * 15 automated unit and regression tests, including full validation across all `1,620` real rows (`0` false blocks) and adversarial drift/causal checks.
