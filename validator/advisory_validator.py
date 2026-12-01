from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

_CAUSAL_NEGATIONS = re.compile(
    r"\b(?:never\s+a\s+cause|not\s+a\s+cause|non-causal|does\s+not\s+cause)\b",
    re.IGNORECASE,
)
_CAUSAL_BANNED = re.compile(
    r"\b(?:causes|caused\s+by|causing|will\s+cause|proves|guarantees|definitely\s+causes)\b",
    re.IGNORECASE,
)
_DATE_YM_RE = re.compile(r"\b(\d{4})-(\d{2})\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?")
_X_OF_Y_RE = re.compile(r"\b(\d+)\s+of\s+(\d+)\b", re.IGNORECASE)


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "1", "yes"}


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "null", "none"}:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    return None if math.isnan(num) or math.isinf(num) else num


def _parse_int(value: Any) -> int | None:
    num = _parse_float(value)
    return int(round(num)) if num is not None else None


def extract_numbers(text: str) -> list[float]:
    normalized = _DATE_YM_RE.sub(r"\1 \2", text)
    return [float(m.group(0)) for m in _NUMBER_RE.finditer(normalized)]


def _is_insufficient(district_row: dict[str, Any], score_row: dict[str, Any]) -> bool:
    return (
        _parse_bool(district_row.get("is_insufficient_data"))
        or str(score_row.get("risk_tier", "")).strip().lower() == "insufficient"
        or _parse_float(score_row.get("risk_score")) is None
    )


def generate_safe_template(
    district_row: dict[str, Any],
    score_row: dict[str, Any],
    drivers_rows: Iterable[dict[str, Any]] = (),
) -> str:
    district_name = str(district_row["district_name"]).strip()
    year_month = str(score_row["year_month"]).strip()
    mode_label = str(score_row.get("mode_label", "Advisory Only")).strip()
    confidence_label = str(score_row.get("confidence_label", "")).strip()

    if _is_insufficient(district_row, score_row):
        return (
            f"[{mode_label}] {district_name} ({year_month}): Insufficient Data. "
            f"Public water quality readings are below the minimum threshold; no risk score is issued. "
            f"Confidence: {confidence_label}. Historical match, never a cause."
        )

    risk_score = _parse_float(score_row.get("risk_score"))
    risk_tier = str(score_row["risk_tier"]).strip()
    match_x = _parse_int(score_row.get("historical_match_x")) or 0
    match_y = _parse_int(score_row.get("historical_match_y")) or 0

    top_labels = [
        str(d.get("plain_label", "")).strip()
        for d in sorted(drivers_rows, key=lambda r: _parse_int(r.get("rank")) or 99)
        if str(d.get("plain_label", "")).strip()
    ][:3]
    driver_clause = f" Top signals: {'; '.join(top_labels)}." if top_labels else ""

    return (
        f"[{mode_label}] {district_name} ({year_month}): {risk_tier} risk "
        f"(score {risk_score:.4f}). A similar pattern preceded a rise in "
        f"{match_x} of {match_y} past monsoons. Confidence: {confidence_label}."
        f"{driver_clause} Historical match, never a cause."
    )


@dataclass
class ValidationResult:
    passed: bool
    advisory_text: str
    original_text: str
    block_reason: str | None = None
    audit_event: dict[str, Any] | None = None


class AdvisoryValidator:
    def __init__(self, all_district_names: Iterable[str] = ()) -> None:
        self.all_district_names = sorted(
            {name.strip() for name in all_district_names if name and name.strip()},
            key=len,
            reverse=True,
        )
        self.total_checked = 0
        self.total_blocked = 0

    @property
    def block_rate(self) -> float:
        if self.total_checked == 0:
            return 0.0
        return self.total_blocked / self.total_checked

    def _allowed_numbers(
        self,
        score_row: dict[str, Any],
        drivers_rows: Iterable[dict[str, Any]],
    ) -> list[float]:
        allowed: list[float] = []

        ym = str(score_row.get("year_month", ""))
        allowed.extend(extract_numbers(ym))

        risk_score = _parse_float(score_row.get("risk_score"))
        if risk_score is not None:
            allowed.append(risk_score)
            allowed.append(round(risk_score, 4))
            allowed.append(round(risk_score * 100.0, 2))

        for key in ("historical_match_x", "historical_match_y"):
            val = _parse_int(score_row.get(key))
            if val is not None:
                allowed.append(float(val))

        conf = str(score_row.get("confidence_label", ""))
        allowed.extend(extract_numbers(conf))

        for driver in drivers_rows:
            for key in ("rank", "feature_value", "shap_contribution"):
                num = _parse_float(driver.get(key))
                if num is not None:
                    allowed.append(num)
            allowed.extend(extract_numbers(str(driver.get("plain_label", ""))))

        return allowed

    def _block(
        self,
        advisory_text: str,
        district_row: dict[str, Any],
        score_row: dict[str, Any],
        drivers_rows: Iterable[dict[str, Any]],
        reason: str,
    ) -> ValidationResult:
        self.total_blocked += 1
        safe_text = generate_safe_template(district_row, score_row, drivers_rows)
        audit_event = {
            "event_type": "Validator_Blocked",
            "district_id": district_row.get("district_id"),
            "payload_summary": f"{score_row.get('score_id', '')}: {reason}",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        return ValidationResult(
            passed=False,
            advisory_text=safe_text,
            original_text=advisory_text,
            block_reason=reason,
            audit_event=audit_event,
        )

    def validate(
        self,
        advisory_text: str,
        district_row: dict[str, Any],
        score_row: dict[str, Any],
        drivers_rows: Iterable[dict[str, Any]] = (),
    ) -> ValidationResult:
        self.total_checked += 1
        drivers_list = list(drivers_rows)
        target_district = str(district_row["district_name"]).strip()

        cleaned_for_causal = _CAUSAL_NEGATIONS.sub("", advisory_text)
        causal_match = _CAUSAL_BANNED.search(cleaned_for_causal)
        if causal_match:
            return self._block(
                advisory_text,
                district_row,
                score_row,
                drivers_list,
                f"Causal language detected: '{causal_match.group(0)}'",
            )

        target_pattern = re.compile(rf"\b{re.escape(target_district)}\b", re.IGNORECASE)
        if not target_pattern.search(advisory_text):
            return self._block(
                advisory_text,
                district_row,
                score_row,
                drivers_list,
                f"Missing target district name: '{target_district}'",
            )

        masked_text = target_pattern.sub("", advisory_text)
        for other_name in self.all_district_names:
            if other_name.lower() == target_district.lower():
                continue
            if re.search(rf"\b{re.escape(other_name)}\b", masked_text, re.IGNORECASE):
                return self._block(
                    advisory_text,
                    district_row,
                    score_row,
                    drivers_list,
                    f"Wrong district name detected: '{other_name}'",
                )

        insufficient = _is_insufficient(district_row, score_row)
        extracted = extract_numbers(advisory_text)

        if insufficient:
            if "insufficient" not in advisory_text.lower():
                return self._block(
                    advisory_text,
                    district_row,
                    score_row,
                    drivers_list,
                    "Insufficient-data district advisory must explicitly state 'Insufficient'",
                )
            allowed = self._allowed_numbers(score_row, ())
            for num in extracted:
                if not any(math.isclose(num, a, rel_tol=0.0, abs_tol=1e-6) for a in allowed):
                    return self._block(
                        advisory_text,
                        district_row,
                        score_row,
                        drivers_list,
                        f"Fabricated numeric value '{num}' for insufficient-data district",
                    )
            return ValidationResult(
                passed=True,
                advisory_text=advisory_text,
                original_text=advisory_text,
            )

        expected_x = _parse_int(score_row.get("historical_match_x"))
        expected_y = _parse_int(score_row.get("historical_match_y"))
        for match in _X_OF_Y_RE.finditer(advisory_text):
            found_x, found_y = int(match.group(1)), int(match.group(2))
            if found_x != expected_x or found_y != expected_y:
                return self._block(
                    advisory_text,
                    district_row,
                    score_row,
                    drivers_list,
                    f"Historical match mismatch: got '{found_x} of {found_y}', expected '{expected_x} of {expected_y}'",
                )

        allowed = self._allowed_numbers(score_row, drivers_list)
        for num in extracted:
            if not any(math.isclose(num, a, rel_tol=0.0, abs_tol=1e-6) for a in allowed):
                return self._block(
                    advisory_text,
                    district_row,
                    score_row,
                    drivers_list,
                    f"Unverified numeric value detected: {num}",
                )

        risk_score = _parse_float(score_row.get("risk_score"))
        if risk_score is not None:
            score_candidates = [round(risk_score, 4), round(risk_score * 100.0, 2)]
            if not any(
                math.isclose(num, c, rel_tol=0.0, abs_tol=1e-6)
                for num in extracted
                for c in score_candidates
            ):
                return self._block(
                    advisory_text,
                    district_row,
                    score_row,
                    drivers_list,
                    f"Missing exact risk_score ({risk_score:.4f}) in advisory",
                )

        return ValidationResult(
            passed=True,
            advisory_text=advisory_text,
            original_text=advisory_text,
        )