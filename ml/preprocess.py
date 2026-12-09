"""Calibration, timestamp anomaly sanitization, and configurable 0.5-2.0s window resampling."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

import numpy as np

from ml.firmware_adapter import FirmwareConfig, protocol_mode_to_scale
from ml.protocol import (
    FLEX_CHANNELS,
    N_CHANNELS,
    input_channels,
    SUPPORTED_WINDOW_MS,
    TARGET_SAMPLE_RATE_HZ,
    SensorPacket,
)

InputScaleMode = Literal["raw_adc", "firmware_0_1"]

MIN_LOW_RANGE_ADC_SPAN = 3.0
STANDARD_ADC_SPAN = 150.0
DEFAULT_MIN_CALIB_SNR = 3.0
DEFAULT_MAX_REPEATABILITY_RATIO = 0.35
LOW_RANGE_MEDIAN_FILTER_SIZE = 5


class CalibrationError(ValueError):
    """Raised on invalid calibration recordings or double-calibration attempts."""


def _robust_sigma(col: np.ndarray, *, floor: float) -> float:
    """Estimate channel noise standard deviation robustly using MAD with a quantization floor."""
    arr = np.asarray(col, dtype=np.float64)
    med = float(np.median(arr))
    mad_sigma = 1.4826 * float(np.median(np.abs(arr - med)))
    return max(mad_sigma, floor)


def _causal_median_filter_1d(col: np.ndarray, kernel_size: int) -> np.ndarray:
    """Apply causal running median filter to a 1D sequence."""
    arr = np.asarray(col, dtype=np.float64)
    if kernel_size <= 1 or len(arr) <= 1:
        return arr.copy()
    out = np.empty_like(arr, dtype=np.float64)
    for i in range(len(arr)):
        start = max(0, i - kernel_size + 1)
        out[i] = float(np.median(arr[start : i + 1]))
    return out


def _causal_median_filter_2d(values: np.ndarray, kernel_size: int) -> np.ndarray:
    """Apply causal running median filter along axis 0 (identical to live streaming buffer)."""
    if kernel_size <= 1 or len(values) <= 1:
        return values.copy()
    out = np.empty_like(values, dtype=np.float64)
    for i in range(len(values)):
        start = max(0, i - kernel_size + 1)
        out[i] = np.median(values[start : i + 1], axis=0)
    return out


def evaluate_flex_channel_metrics(
    open_col: np.ndarray,
    bent_col: np.ndarray,
    *,
    open_repeats: Sequence[np.ndarray] | None = None,
    bent_repeats: Sequence[np.ndarray] | None = None,
    input_scale_mode: InputScaleMode = "raw_adc",
    min_snr: float = DEFAULT_MIN_CALIB_SNR,
    max_repeatability_ratio: float = DEFAULT_MAX_REPEATABILITY_RATIO,
    min_adc_span: float = MIN_LOW_RANGE_ADC_SPAN,
    min_norm_span: float = 0.05,
    filter_size: int = LOW_RANGE_MEDIAN_FILTER_SIZE,
) -> dict[str, Any]:
    """Evaluate per-finger medians, MAD noise, filtered SNR, polarity, and repeated pose separation."""
    o_holds = (
        [np.asarray(r, dtype=np.float64) for r in open_repeats]
        if open_repeats is not None and len(open_repeats) > 0
        else [np.asarray(open_col, dtype=np.float64)]
    )
    b_holds = (
        [np.asarray(r, dtype=np.float64) for r in bent_repeats]
        if bent_repeats is not None and len(bent_repeats) > 0
        else [np.asarray(bent_col, dtype=np.float64)]
    )
    o = np.concatenate(o_holds)
    b = np.concatenate(b_holds)

    open_repeat_medians = [float(np.median(h)) for h in o_holds]
    bent_repeat_medians = [float(np.median(h)) for h in b_holds]
    med_open = float(np.median(o))
    med_bent = float(np.median(b))
    signed_span = med_bent - med_open
    span = abs(signed_span)
    polarity = "increasing" if signed_span >= 0.0 else "decreasing"

    quant_floor = 0.5 if input_scale_mode == "raw_adc" else 0.005
    # Per-hold MAD noise (median across holds) avoids inflating noise with inter-repeat baseline shifts.
    raw_noise_open = float(np.median([_robust_sigma(h, floor=quant_floor) for h in o_holds]))
    raw_noise_bent = float(np.median([_robust_sigma(h, floor=quant_floor) for h in b_holds]))
    raw_noise = float(np.hypot(raw_noise_open, raw_noise_bent))
    raw_snr = span / max(raw_noise, 1e-9)

    filt_o_holds = [_causal_median_filter_1d(h, filter_size) for h in o_holds]
    filt_b_holds = [_causal_median_filter_1d(h, filter_size) for h in b_holds]
    filt_noise_open = float(np.median([_robust_sigma(h, floor=quant_floor) for h in filt_o_holds]))
    filt_noise_bent = float(np.median([_robust_sigma(h, floor=quant_floor) for h in filt_b_holds]))
    filtered_noise = float(np.hypot(filt_noise_open, filt_noise_bent))
    filtered_snr = span / max(filtered_noise, 1e-9)

    min_span = min_adc_span if input_scale_mode == "raw_adc" else min_norm_span
    low_range = bool(input_scale_mode == "raw_adc" and span < STANDARD_ADC_SPAN)
    # When low-range causal median filtering will be active, judge reliability on the filtered signal.
    eff_noise = filtered_noise if low_range else raw_noise
    eff_snr = filtered_snr if low_range else raw_snr

    def _split_half_drift(arr: np.ndarray) -> float:
        if len(arr) < 4:
            return 0.0
        mid = len(arr) // 2
        return abs(float(np.median(arr[:mid])) - float(np.median(arr[mid:])))

    within_hold_drift = max(
        [_split_half_drift(h) for h in o_holds] + [_split_half_drift(h) for h in b_holds]
    )

    has_repeats = len(o_holds) >= 2 and len(b_holds) >= 2
    if has_repeats:
        repeat_drift = max(
            max(open_repeat_medians) - min(open_repeat_medians),
            max(bent_repeat_medians) - min(bent_repeat_medians),
        )
        separation_gap = (
            min(bent_repeat_medians) - max(open_repeat_medians)
            if signed_span >= 0.0
            else min(open_repeat_medians) - max(bent_repeat_medians)
        )
        paired_count = min(len(open_repeat_medians), len(bent_repeat_medians))
        polarity_consistent = all(
            (bent_repeat_medians[k] - open_repeat_medians[k]) * signed_span > 0.0
            for k in range(paired_count)
        )
        max_drift = max(repeat_drift, within_hold_drift)
    else:
        repeat_drift = within_hold_drift
        separation_gap = span - within_hold_drift
        polarity_consistent = span > 0.0
        max_drift = within_hold_drift

    repeatability_ratio = max_drift / max(span, 1e-9)
    separation_ratio = separation_gap / max(span, 1e-9)

    reasons: list[str] = []
    if span < min_span:
        reasons.append(f"span={span:.3f} < min_span={min_span:.3f}")
    if eff_snr < min_snr:
        reasons.append(f"snr={eff_snr:.2f} < min_snr={min_snr:.2f}")
    elif low_range and raw_snr < 0.6 * min_snr:
        reasons.append(f"raw_snr={raw_snr:.2f} < min_raw_snr={0.6 * min_snr:.2f}")
    if span >= min_span:
        if has_repeats:
            if not polarity_consistent:
                reasons.append("inconsistent_polarity across repeated poses")
            if separation_gap < max(min_span * 0.5, 2.0 * quant_floor) or separation_ratio < 0.50:
                reasons.append(
                    f"pose_separation={separation_gap:.2f} ({separation_ratio:.2f} of span) < 0.50"
                )
            if within_hold_drift > max(max_repeatability_ratio * span, 2.0 * quant_floor):
                reasons.append(
                    f"within_hold_drift={within_hold_drift:.2f} > {max_repeatability_ratio:.2f}*span"
                )
            if repeat_drift / max(span, 1e-9) > 0.50:
                reasons.append(
                    f"repeatability_drift={repeat_drift / max(span, 1e-9):.2f} > 0.50"
                )
        elif repeatability_ratio > max_repeatability_ratio and max_drift > 2.0 * quant_floor:
            reasons.append(
                f"repeatability_drift={repeatability_ratio:.2f} > {max_repeatability_ratio:.2f}"
            )

    is_low_range_usable = bool(low_range and span >= min_span)
    status = "FAIL" if reasons else ("LOW_RANGE" if is_low_range_usable else "PASS")
    return {
        "open_median": round(med_open, 4),
        "bent_median": round(med_bent, 4),
        "open_repeat_medians": [round(v, 2) for v in open_repeat_medians],
        "bent_repeat_medians": [round(v, 2) for v in bent_repeat_medians],
        "polarity": polarity,
        "signed_span": round(signed_span, 4),
        "span": round(span, 4),
        "raw_noise_sigma": round(raw_noise, 4),
        "filtered_noise_sigma": round(filtered_noise, 4),
        "noise_sigma": round(eff_noise, 4),
        "raw_snr": round(raw_snr, 3),
        "filtered_snr": round(filtered_snr, 3),
        "snr": round(eff_snr, 3),
        "max_drift": round(max_drift, 4),
        "within_hold_drift": round(within_hold_drift, 4),
        "separation_gap": round(separation_gap, 4),
        "separation_ratio": round(separation_ratio, 4),
        "repeatability_ratio": round(repeatability_ratio, 4),
        "polarity_consistent": polarity_consistent,
        "low_range": is_low_range_usable,
        "reliable": len(reasons) == 0,
        "status": status,
        "reasons": reasons,
    }


def format_calibration_diagnostics(per_finger: dict[str, dict[str, Any]]) -> str:
    """Format a readable per-finger calibration table (medians, polarity, noise, span, SNR, status)."""
    header = (
        f"{'Channel':<12} {'OpenMed':>8} {'FistMed':>8} {'Pol':>4} {'Span':>7} "
        f"{'RawN':>6} {'FiltN':>6} {'RawSNR':>7} {'FiltSNR':>7} {'SepGap':>7} {'Status'}"
    )
    lines = [header, "-" * len(header)]
    for ch, m in per_finger.items():
        pol = "+" if m.get("polarity") == "increasing" else "-"
        status = str(m.get("status", ""))
        reasons = m.get("reasons") or []
        if reasons:
            status = f"{status} ({'; '.join(reasons)})"
        lines.append(
            f"{ch:<12} {m['open_median']:>8.2f} {m['bent_median']:>8.2f} {pol:>4} {m['span']:>7.2f} "
            f"{m.get('raw_noise_sigma', m['noise_sigma']):>6.2f} {m.get('filtered_noise_sigma', m['noise_sigma']):>6.2f} "
            f"{m.get('raw_snr', m['snr']):>7.2f} {m.get('filtered_snr', m['snr']):>7.2f} "
            f"{m.get('separation_gap', m['span']):>7.2f} {status}"
        )
    return "\n".join(lines)


def window_sample_count(
    window_duration_ms: int, target_hz: int = TARGET_SAMPLE_RATE_HZ
) -> int:
    if window_duration_ms not in SUPPORTED_WINDOW_MS:
        raise ValueError(
            f"Unsupported window_duration_ms={window_duration_ms}; expected one of {SUPPORTED_WINDOW_MS}."
        )
    return int(round(window_duration_ms * target_hz / 1000.0))


@dataclass(frozen=True)
class CalibrationProfile:
    """Single-pass polarity-aware calibration for 5 flex sensors + 3-axis rest gyro bias."""

    input_scale_mode: InputScaleMode
    flex_open: tuple[float, ...]
    flex_fist: tuple[float, ...]
    gyro_bias: tuple[float, ...]
    accel_rest_norm: float | None
    participant_id: str = "P01"
    session_id: str = "S1"
    created_utc: str = ""

    data_source: str = "unspecified"
    protocol_mode: str = ""
    preprocessing_version: str = "v1.0"
    glove_id: str = "unverified"
    adc_attenuation: str = "unverified"
    median_filter_size: int = 1
    channel_snr: tuple[float, ...] = ()
    channel_noise: tuple[float, ...] = ()
    channel_repeatability: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if self.data_source not in ("unspecified", "simulated", "genuine_isl_glove"):
            raise CalibrationError("Unknown calibration provenance.")
        if self.input_scale_mode not in ("raw_adc", "firmware_0_1"):
            raise CalibrationError("Unknown calibration input scale.")
        if self.protocol_mode and protocol_mode_to_scale(self.protocol_mode) != self.input_scale_mode:
            raise CalibrationError("Calibration protocol and input scale disagree.")
        if self.preprocessing_version != "v1.0":
            raise CalibrationError(
                f"Incompatible preprocessing_version={self.preprocessing_version!r}; expected 'v1.0'. Repeat Guided Calibration."
            )
        if not isinstance(self.median_filter_size, int) or isinstance(self.median_filter_size, bool) or self.median_filter_size < 1:
            raise CalibrationError("median_filter_size must be a positive integer.")
        opened, fist, bias = map(np.asarray, (self.flex_open, self.flex_fist, self.gyro_bias))
        flex_only = self.protocol_mode == "flex_only"
        if flex_only != (self.accel_rest_norm is None):
            raise CalibrationError("Accelerometer calibration must match the protocol.")
        if opened.shape != (5,) or fist.shape != (5,) or bias.shape != ((0,) if flex_only else (3,)):
            raise CalibrationError("Invalid calibration dimensions. Repeat Guided Calibration.")
        if self.data_source == "genuine_isl_glove" and not (self.participant_id and self.session_id and self.created_utc):
            raise CalibrationError("Missing wearer/session calibration metadata. Repeat Guided Calibration.")
        low, high = (0.0, 4095.0) if self.input_scale_mode == "raw_adc" else (-0.25, 1.5)
        min_span = MIN_LOW_RANGE_ADC_SPAN if self.input_scale_mode == "raw_adc" else 0.05
        if (not np.all(np.isfinite([*opened, *fist, *bias]))
                or (self.accel_rest_norm is not None and not np.isfinite(self.accel_rest_norm))
                or np.any(np.abs(fist - opened) < min_span)
                or min(*opened, *fist) < low or max(*opened, *fist) > high):
            raise CalibrationError("Invalid calibration values or open/fist span. Repeat Guided Calibration.")

    def verify_compatible(
        self,
        *,
        input_scale_mode: InputScaleMode | None = None,
        data_source: str | None = None,
        preprocessing_version: str = "v1.0",
    ) -> None:
        if self.preprocessing_version != preprocessing_version:
            raise CalibrationError(
                f"Calibration preprocessing_version={self.preprocessing_version!r} does not match {preprocessing_version!r}."
            )
        if input_scale_mode is not None and self.input_scale_mode != input_scale_mode:
            raise CalibrationError(
                f"Calibration input_scale_mode={self.input_scale_mode!r} is incompatible with {input_scale_mode!r}."
            )
        if data_source is not None and self.data_source != "unspecified" and self.data_source != data_source:
            raise CalibrationError(
                f"Calibration data_source={self.data_source!r} is incompatible with {data_source!r}."
            )

    @classmethod
    def identity(cls, input_scale_mode: InputScaleMode = "firmware_0_1") -> CalibrationProfile:
        return cls(
            input_scale_mode=input_scale_mode,
            flex_open=(0.0, 0.0, 0.0, 0.0, 0.0),
            flex_fist=(4095.0 if input_scale_mode == "raw_adc" else 1.0,) * 5,
            gyro_bias=(0.0, 0.0, 0.0),
            accel_rest_norm=9.81,
            created_utc=datetime.now(timezone.utc).isoformat(),
        )

    @property
    def flex_polarity(self) -> tuple[str, ...]:
        return tuple(
            "increasing" if f >= o else "decreasing"
            for o, f in zip(self.flex_open, self.flex_fist)
        )

    @classmethod
    def from_recordings(
        cls,
        open_samples: np.ndarray,
        fist_samples: np.ndarray,
        rest_samples: np.ndarray,
        *,
        open_repeats: Sequence[np.ndarray] | None = None,
        fist_repeats: Sequence[np.ndarray] | None = None,
        on_report: Callable[[dict[str, dict[str, Any]]], None] | None = None,
        input_scale_mode: InputScaleMode = "firmware_0_1",
        participant_id: str = "P01",
        session_id: str = "S1",
        data_source: str = "unspecified",
        protocol_mode: str = "",
        glove_id: str = "unverified",
        adc_attenuation: str = "unverified",
        min_span_0_1: float = 0.05,
        min_span_adc: float = MIN_LOW_RANGE_ADC_SPAN,
        min_snr: float = DEFAULT_MIN_CALIB_SNR,
        max_repeatability_ratio: float = DEFAULT_MAX_REPEATABILITY_RATIO,
        median_filter_size: int | None = None,
    ) -> CalibrationProfile:
        open_arr = np.asarray(open_samples, dtype=np.float64)
        fist_arr = np.asarray(fist_samples, dtype=np.float64)
        rest_arr = np.asarray(rest_samples, dtype=np.float64)
        width = len(input_channels(protocol_mode))
        for name, arr in (("open", open_arr), ("fist", fist_arr), ("rest", rest_arr)):
            if arr.ndim != 2 or arr.shape[1] != width or len(arr) < 5:
                raise CalibrationError(
                    f"Calibration '{name}' array must have shape (>=5, {width}); got {arr.shape}."
                )
            if not np.all(np.isfinite(arr)):
                raise CalibrationError(f"Calibration '{name}' contains non-finite values.")
        o_rep_arrs: list[np.ndarray] | None = None
        f_rep_arrs: list[np.ndarray] | None = None
        if open_repeats is not None and fist_repeats is not None:
            o_rep_arrs = [np.asarray(r, dtype=np.float64) for r in open_repeats]
            f_rep_arrs = [np.asarray(r, dtype=np.float64) for r in fist_repeats]
            for name, group in (("open_repeat", o_rep_arrs), ("fist_repeat", f_rep_arrs)):
                for arr in group:
                    if arr.ndim != 2 or arr.shape[1] != width or len(arr) < 5:
                        raise CalibrationError(
                            f"Calibration '{name}' array must have shape (>=5, {width}); got {arr.shape}."
                        )
                    if not np.all(np.isfinite(arr)):
                        raise CalibrationError(f"Calibration '{name}' contains non-finite values.")

        flex_open: list[float] = []
        flex_fist: list[float] = []
        channel_snr: list[float] = []
        channel_noise: list[float] = []
        channel_repeatability: list[float] = []
        per_finger_report: dict[str, dict[str, Any]] = {}
        bad_details: list[str] = []
        any_low_range = False
        for i in range(5):
            metrics = evaluate_flex_channel_metrics(
                open_arr[:, i],
                fist_arr[:, i],
                open_repeats=[r[:, i] for r in o_rep_arrs] if o_rep_arrs is not None else None,
                bent_repeats=[r[:, i] for r in f_rep_arrs] if f_rep_arrs is not None else None,
                input_scale_mode=input_scale_mode,
                min_snr=min_snr,
                max_repeatability_ratio=max_repeatability_ratio,
                min_adc_span=min_span_adc,
                min_norm_span=min_span_0_1,
            )
            per_finger_report[FLEX_CHANNELS[i]] = metrics
            flex_open.append(float(metrics["open_median"]))
            flex_fist.append(float(metrics["bent_median"]))
            channel_snr.append(float(metrics["snr"]))
            channel_noise.append(float(metrics["noise_sigma"]))
            channel_repeatability.append(float(metrics["repeatability_ratio"]))
            if metrics["low_range"]:
                any_low_range = True
            if not metrics["reliable"]:
                bad_details.append(f"{FLEX_CHANNELS[i]} ({'; '.join(metrics['reasons'])})")
        if on_report is not None:
            on_report(per_finger_report)
        if bad_details:
            raise CalibrationError(
                f"Unresponsive or unreliable flex sensor(s): {', '.join(bad_details)}. Check wiring/resistor divider."
            )

        resolved_filter = (
            median_filter_size
            if median_filter_size is not None
            else (LOW_RANGE_MEDIAN_FILTER_SIZE if any_low_range else 1)
        )
        gyro_bias = () if width == 5 else tuple(float(x) for x in np.median(rest_arr[:, 8:11], axis=0))
        accel_norm = None if width == 5 else float(np.linalg.norm(np.median(rest_arr[:, 5:8], axis=0)))
        return cls(
            input_scale_mode=input_scale_mode,
            flex_open=tuple(flex_open),
            flex_fist=tuple(flex_fist),
            gyro_bias=gyro_bias,
            accel_rest_norm=accel_norm,
            data_source=data_source,
            protocol_mode=protocol_mode or input_scale_mode,
            preprocessing_version="v1.0",
            glove_id=glove_id,
            adc_attenuation=adc_attenuation,
            median_filter_size=resolved_filter,
            channel_snr=tuple(channel_snr),
            channel_noise=tuple(channel_noise),
            channel_repeatability=tuple(channel_repeatability),
            participant_id=participant_id,
            session_id=session_id,
            created_utc=datetime.now(timezone.utc).isoformat(),
        )

    def _validate_input_scale(self, flex: np.ndarray) -> None:
        if self.data_source == "genuine_isl_glove":
            low, high = (0.0, 4095.0) if self.input_scale_mode == "raw_adc" else (-0.25, 1.5)
            if not np.all((flex >= low) & (flex <= high)):
                raise CalibrationError(f"Flex values exceed the active {self.input_scale_mode} calibration. Check firmware scale and recalibrate.")

    def apply_values(
        self,
        values: tuple[float, ...] | np.ndarray,
        *,
        already_calibrated: bool = False,
        clip_margin: float = 0.15,
    ) -> np.ndarray:
        if already_calibrated:
            raise CalibrationError("Double calibration blocked: values are already calibrated.")
        arr = np.asarray(values, dtype=np.float64)
        width = len(input_channels(self.protocol_mode))
        if arr.shape != (width,):
            raise CalibrationError(f"Expected ({width},), got {arr.shape}")
        self._validate_input_scale(arr[..., :5])
        out = arr.copy()
        open_v = np.asarray(self.flex_open, dtype=np.float64)
        denom = np.asarray(self.flex_fist, dtype=np.float64) - open_v
        # Signed projection maps open -> 0.0 and fist -> 1.0 for BOTH divider polarities
        out[:5] = np.clip((out[:5] - open_v) / denom, -clip_margin, 1.0 + clip_margin)
        if self.gyro_bias:
            out[8:11] = out[8:11] - np.asarray(self.gyro_bias, dtype=np.float64)
        return out

    def apply_array(
        self,
        samples: np.ndarray,
        *,
        already_calibrated: bool = False,
        clip_margin: float = 0.15,
    ) -> np.ndarray:
        if already_calibrated:
            raise CalibrationError("Double calibration blocked: array is already calibrated.")
        arr = np.asarray(samples, dtype=np.float64)
        width = len(input_channels(self.protocol_mode))
        if arr.ndim != 2 or arr.shape[1] != width:
            raise CalibrationError(f"Expected (N, {width}), got {arr.shape}")
        self._validate_input_scale(arr[..., :5])
        out = arr.copy()
        if self.median_filter_size > 1:
            out[:, :5] = _causal_median_filter_2d(out[:, :5], self.median_filter_size)
        open_v = np.asarray(self.flex_open, dtype=np.float64)
        denom = np.asarray(self.flex_fist, dtype=np.float64) - open_v
        out[:, :5] = np.clip((out[:, :5] - open_v) / denom, -clip_margin, 1.0 + clip_margin)
        if self.gyro_bias:
            out[:, 8:11] = out[:, 8:11] - np.asarray(self.gyro_bias, dtype=np.float64)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "data_source": self.data_source,
            "input_scale_mode": self.input_scale_mode,
            "protocol_mode": self.protocol_mode or self.input_scale_mode,
            "preprocessing_version": self.preprocessing_version,
            "glove_id": self.glove_id,
            "adc_attenuation": self.adc_attenuation,
            "hardware_config": FirmwareConfig(protocol_mode=self.protocol_mode or self.input_scale_mode,
                                              adc_attenuation=self.adc_attenuation).to_metadata(),
            "flex_open": list(self.flex_open),
            "flex_fist": list(self.flex_fist),
            "gyro_bias": list(self.gyro_bias),
            "accel_rest_norm": self.accel_rest_norm,
            "median_filter_size": self.median_filter_size,
            "channel_snr": list(self.channel_snr),
            "channel_noise": list(self.channel_noise),
            "channel_repeatability": list(self.channel_repeatability),
            "participant_id": self.participant_id,
            "session_id": self.session_id,
            "created_utc": self.created_utc,
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as temp:
            tmp = Path(temp.name)
        try:
            tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path) -> CalibrationProfile:
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (KeyError, TypeError, IndexError, ValueError, OSError) as exc:
            raise CalibrationError(f"Invalid calibration file {path}. Repeat Guided Calibration. {exc}") from exc

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CalibrationProfile:
        if "hardware_config" in d:
            expected = FirmwareConfig(protocol_mode=d.get("protocol_mode") or d["input_scale_mode"],
                                      adc_attenuation=d.get("adc_attenuation", "unverified"))
            if d["hardware_config"] != expected.to_metadata():
                raise CalibrationError("Incompatible calibration hardware configuration.")
        return cls(
            data_source=d.get("data_source", "unspecified"),
            input_scale_mode=d["input_scale_mode"],
            protocol_mode=str(d.get("protocol_mode") or d["input_scale_mode"]),
            preprocessing_version=str(d.get("preprocessing_version") or "v1.0"),
            adc_attenuation=str(d.get("adc_attenuation") or "unverified"),
            glove_id=str(d.get("glove_id") or "unverified"),
            flex_open=tuple(float(x) for x in d["flex_open"]),
            flex_fist=tuple(float(x) for x in d["flex_fist"]),
            gyro_bias=tuple(map(float, d["gyro_bias"])),
            accel_rest_norm=(None if d.get("protocol_mode") == "flex_only" and d.get("accel_rest_norm") is None
                             else float(d.get("accel_rest_norm", 9.81))),
            median_filter_size=int(d.get("median_filter_size", 1)),
            channel_snr=tuple(float(x) for x in d.get("channel_snr", ())),
            channel_noise=tuple(float(x) for x in d.get("channel_noise", ())),
            channel_repeatability=tuple(float(x) for x in d.get("channel_repeatability", ())),
            participant_id=str(d.get("participant_id") or ""),
            session_id=str(d.get("session_id") or ""),
            created_utc=str(d.get("created_utc", "")),
        )


def resample_window(
    timestamps_ms: np.ndarray,
    values: np.ndarray,
    *,
    window_duration_ms: int = 2000,
    window_end_ms: int | None = None,
    target_hz: int = TARGET_SAMPLE_RATE_HZ,
    max_interp_gap_ms: float = 150.0,
    min_coverage_ratio: float = 0.70,
    edge_tolerance_ms: float = 45.0,
) -> np.ndarray | None:
    """Resample an irregular timestamped span onto a uniform (target_n, 11) grid."""
    target_n = window_sample_count(window_duration_ms, target_hz)
    t = np.asarray(timestamps_ms, dtype=np.float64)
    v = np.asarray(values, dtype=np.float64)
    if t.ndim != 1 or v.ndim != 2 or len(t) != len(v) or v.shape[1] not in (5, N_CHANNELS):
        raise ValueError(f"Mismatched timestamps {t.shape} and values {v.shape}")
    if len(t) < max(4, int(target_n * min_coverage_ratio)):
        return None
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(v))):
        return None

    t_end = float(t[-1] if window_end_ms is None else window_end_ms)
    t_start = t_end - float(window_duration_ms)

    # Causal upper bound (t <= t_end) guarantees byte-for-byte batch vs live streaming parity
    mask = (t >= t_start - edge_tolerance_ms) & (t <= t_end)
    t_sub = t[mask]
    v_sub = v[mask]
    if len(t_sub) < max(4, int(target_n * min_coverage_ratio)):
        return None
    if t_sub[0] > t_start + edge_tolerance_ms or t_sub[-1] < t_end - edge_tolerance_ms:
        return None

    diffs = np.diff(t_sub)
    if np.any(diffs <= 0) or np.any(diffs > max_interp_gap_ms):
        return None

    step_ms = 1000.0 / float(target_hz)
    grid = t_start + np.arange(target_n, dtype=np.float64) * step_ms
    # Adjust final endpoint so grid spans [t_start, t_end - step_ms] or exact linspace
    grid = np.linspace(t_start, t_end, target_n, dtype=np.float64)
    out = np.empty((target_n, v.shape[1]), dtype=np.float64)
    for ch in range(v.shape[1]):
        out[:, ch] = np.interp(grid, t_sub, v_sub[:, ch])
    return out


def slice_trial_windows(
    timestamps_ms: np.ndarray,
    values: np.ndarray,
    *,
    window_duration_ms: int = 2000,
    hop_ms: int = 200,
    target_hz: int = TARGET_SAMPLE_RATE_HZ,
    max_interp_gap_ms: float = 150.0,
) -> np.ndarray:
    """Slice a single recorded trial into overlapping uniformly resampled windows."""
    target_n = window_sample_count(window_duration_ms, target_hz)
    t = np.asarray(timestamps_ms, dtype=np.float64)
    v = np.asarray(values, dtype=np.float64)
    if len(t) == 0 or (t[-1] - t[0]) < window_duration_ms - 40.0:
        return np.empty((0, target_n, v.shape[1] if v.ndim == 2 else N_CHANNELS), dtype=np.float64)

    windows: list[np.ndarray] = []
    first_end = int(t[0] + window_duration_ms)
    last_end = int(t[-1])
    for t_end in range(first_end, last_end + 1, hop_ms):
        win = resample_window(
            t,
            v,
            window_duration_ms=window_duration_ms,
            window_end_ms=t_end,
            target_hz=target_hz,
            max_interp_gap_ms=max_interp_gap_ms,
        )
        if win is not None:
            windows.append(win)
    if not windows:
        return np.empty((0, target_n, v.shape[1] if v.ndim == 2 else N_CHANNELS), dtype=np.float64)
    return np.stack(windows, axis=0)


class RollingSensorBuffer:
    """Streaming sensor buffer handling resets, sequence faults, wraparound, and disconnect gaps."""

    UINT32_MOD = 2**32

    def __init__(
        self,
        *,
        window_duration_ms: int = 2000,
        max_gap_ms: int = 250,
        reset_drop_ms: int = 1000,
        calibration: CalibrationProfile | None = None,
    ) -> None:
        window_sample_count(window_duration_ms)  # Validate early
        self.window_duration_ms = window_duration_ms
        self.max_gap_ms = max_gap_ms
        self.reset_drop_ms = reset_drop_ms
        self.calibration = calibration
        max_items = max(256, int(window_duration_ms * 0.25) + 64)
        self._timestamps: deque[int] = deque(maxlen=max_items)
        self._values: deque[np.ndarray] = deque(maxlen=max_items)
        filter_len = max(1, calibration.median_filter_size if calibration is not None else 1)
        self._raw_flex_hist: deque[np.ndarray] = deque(maxlen=filter_len)
        self._last_seq: int | None = None
        self.stats: dict[str, int] = {
            "ok": 0,
            "unconfirmed_rewind": 0,
            "backwards_timestamp": 0,
            "timestamp_reset": 0,
            "gap_reset": 0,
            "duplicate_sequence": 0,
            "out_of_order_sequence": 0,
            "sequence_gaps": 0,
            "missing_packets": 0,
            "sequence_reset": 0,
            "sequence_wraparound": 0,
            "timestamp_wraparound": 0,
        }

    def __len__(self) -> int:
        return len(self._timestamps)

    @property
    def latest_timestamp_ms(self) -> int | None:
        return self._timestamps[-1] if self._timestamps else None

    @property
    def latest_sequence(self) -> int | None:
        return self._last_seq

    def clear(self) -> None:
        self._timestamps.clear()
        self._values.clear()
        self._raw_flex_hist.clear()
        self._last_seq = None

    def _calibrate_packet(self, values: tuple[float, ...], *, already_calibrated: bool) -> np.ndarray:
        if self.calibration is None or already_calibrated:
            return np.asarray(values, dtype=np.float64)
        arr = np.asarray(values, dtype=np.float64)
        if self.calibration.median_filter_size > 1:
            self._raw_flex_hist.append(arr[:5].copy())
            filtered = arr.copy()
            filtered[:5] = np.median(np.vstack(list(self._raw_flex_hist)), axis=0)
            return self.calibration.apply_values(filtered, already_calibrated=False)
        return self.calibration.apply_values(arr, already_calibrated=False)

    @staticmethod
    def is_uint32_wrap(prev_val: int, curr_val: int, *, margin: int = 10_000) -> bool:
        return prev_val >= (2**32 - margin) and curr_val < margin

    def push(self, packet: SensorPacket, *, already_calibrated: bool = False) -> str:
        if self.calibration is not None and not already_calibrated:
            self.calibration._validate_input_scale(np.asarray(packet.values[:5], dtype=np.float64))

        seq = getattr(packet, "sequence", None)
        if seq is not None and self._last_seq is not None:
            prev_seq = self._last_seq
            if seq == prev_seq:
                self.stats["duplicate_sequence"] += 1
                return "duplicate_sequence"
            if self.is_uint32_wrap(prev_seq, seq, margin=1000):
                wrapped_delta = (seq - prev_seq) & 0xFFFFFFFF
                self.stats["sequence_wraparound"] += 1
                if wrapped_delta > 1:
                    self.stats["sequence_gaps"] += 1
                    self.stats["missing_packets"] += wrapped_delta - 1
            elif seq > prev_seq:
                seq_delta = seq - prev_seq
                if seq_delta > 1:
                    self.stats["sequence_gaps"] += 1
                    self.stats["missing_packets"] += seq_delta - 1
            else:
                drop_seq = prev_seq - seq
                if drop_seq <= 50:
                    self.stats["out_of_order_sequence"] += 1
                    if self._timestamps and packet.timestamp_ms <= self._timestamps[-1]:
                        self.stats["backwards_timestamp"] += 1
                    return "out_of_order_sequence"
                self.clear()
                cal_vals = self._calibrate_packet(packet.values, already_calibrated=already_calibrated)
                self._timestamps.append(packet.timestamp_ms)
                self._values.append(cal_vals)
                self._last_seq = seq
                self.stats["sequence_reset"] += 1
                return "sequence_reset"

        if self._timestamps:
            prev_ts = self._timestamps[-1]
            delta = packet.timestamp_ms - prev_ts
            if self.is_uint32_wrap(prev_ts, packet.timestamp_ms, margin=10_000):
                self.clear()
                cal_vals = self._calibrate_packet(packet.values, already_calibrated=already_calibrated)
                self._timestamps.append(packet.timestamp_ms)
                self._values.append(cal_vals)
                self._last_seq = seq
                self.stats["timestamp_wraparound"] += 1
                self.stats["timestamp_reset"] += 1
                return "timestamp_reset"
            if delta <= 0:
                # Reboot reset: timestamp jumped far backwards toward boot zero
                if (prev_ts - packet.timestamp_ms) >= self.reset_drop_ms:
                    self.clear()
                    cal_vals = self._calibrate_packet(packet.values, already_calibrated=already_calibrated)
                    self._timestamps.append(packet.timestamp_ms)
                    self._values.append(cal_vals)
                    self._last_seq = seq
                    self.stats["timestamp_reset"] += 1
                    return "timestamp_reset"
                self.stats["backwards_timestamp"] += 1
                return "backwards_timestamp"
            if delta > self.max_gap_ms:
                self.clear()
                cal_vals = self._calibrate_packet(packet.values, already_calibrated=already_calibrated)
                self._timestamps.append(packet.timestamp_ms)
                self._values.append(cal_vals)
                self._last_seq = seq
                self.stats["gap_reset"] += 1
                return "gap_reset"

        cal_vals = self._calibrate_packet(packet.values, already_calibrated=already_calibrated)
        self._timestamps.append(packet.timestamp_ms)
        self._values.append(cal_vals)
        self._last_seq = seq
        # Prune old samples well prior to current window horizon
        cutoff = packet.timestamp_ms - self.window_duration_ms - 100
        while len(self._timestamps) > 2 and self._timestamps[0] < cutoff:
            self._timestamps.popleft()
            self._values.popleft()
        self.stats["ok"] += 1
        return "ok"

    def extract_latest_window(self, *, target_hz: int = TARGET_SAMPLE_RATE_HZ) -> np.ndarray | None:
        if len(self._timestamps) < 4:
            return None
        t_arr = np.fromiter(self._timestamps, dtype=np.float64, count=len(self._timestamps))
        v_arr = np.vstack(list(self._values))
        return resample_window(
            t_arr,
            v_arr,
            window_duration_ms=self.window_duration_ms,
            window_end_ms=int(t_arr[-1]),
            target_hz=target_hz,
            max_interp_gap_ms=float(self.max_gap_ms),
        )
