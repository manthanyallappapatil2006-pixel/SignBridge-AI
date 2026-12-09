"""Regression tests for adaptive low-range flex_only calibration, diagnostics, Studio test, and ML pipeline."""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

import numpy as np
import pytest

from ml import collect_data
from ml.collect_data import CollectorEngine
from ml.diagnostics import analyze_sensor_stream
from ml.firmware_adapter import parse_firmware_line
from ml.predict import SignBridgePredictor
from ml.preprocess import (
    CalibrationError,
    CalibrationProfile,
    LOW_RANGE_MEDIAN_FILTER_SIZE,
    RollingSensorBuffer,
)
from ml.protocol import ALL_CHANNELS, FLEX_CHANNELS
from ml.registry import ModelRegistry
from ml.simulator import VirtualGloveSimulator, generate_simulated_sessions
from ml.train import run_training_workflow

# Verified genuine hardware readings from repeated open/closed-fist tests.
GENUINE_OPEN_1 = [256, 176, 144, 153, 145]
GENUINE_FIST_1 = [263, 187, 150, 161, 158]
GENUINE_OPEN_2 = [256, 176, 144, 153, 144]
GENUINE_FIST_2 = [263, 187, 151, 161, 159]


def _make_flex_only_lines(
    flex_rows: list[list[int]],
    *,
    start_ts_ms: int = 1000,
    start_seq: int = 0,
) -> list[str]:
    lines: list[str] = []
    for idx, flex in enumerate(flex_rows):
        pkt = {
            "protocol_version": "1.0",
            "sensor_mode": "flex_only",
            "timestamp_ms": start_ts_ms + idx * 20,
            "sequence": start_seq + idx,
            "flex_adc": [int(v) for v in flex],
        }
        lines.append(json.dumps(pkt))
    return lines


def test_genuine_low_range_readings_calibrate_filter_and_match_streaming(tmp_path: Path):
    """Verified low-range hardware readings calibrate cleanly in flex_only, reject spikes, and match live streaming."""
    open_rows = [GENUINE_OPEN_1] * 25 + [GENUINE_OPEN_2] * 25
    fist_rows = [GENUINE_FIST_1] * 25 + [GENUINE_FIST_2] * 25
    rest_rows = [[258, 178, 145, 155, 147]] * 40

    open_arr = np.asarray(open_rows, dtype=np.float64)
    fist_arr = np.asarray(fist_rows, dtype=np.float64)
    rest_arr = np.asarray(rest_rows, dtype=np.float64)

    prof = CalibrationProfile.from_recordings(
        open_samples=open_arr,
        fist_samples=fist_arr,
        rest_samples=rest_arr,
        input_scale_mode="raw_adc",
        protocol_mode="flex_only",
        data_source="genuine_isl_glove",
        participant_id="P01",
        session_id="S_LOW",
    )
    assert prof.protocol_mode == "flex_only"
    assert prof.gyro_bias == () and prof.accel_rest_norm is None
    assert prof.median_filter_size == LOW_RANGE_MEDIAN_FILTER_SIZE
    assert len(prof.channel_snr) == 5
    assert all(s >= 3.0 for s in prof.channel_snr)
    assert all(r <= 0.35 for r in prof.channel_repeatability)

    # Round-trip save/load preserves adaptive calibration metadata.
    cal_path = tmp_path / "P01_S_LOW.json"
    prof.save(cal_path)
    loaded = CalibrationProfile.load(cal_path)
    assert loaded.median_filter_size == LOW_RANGE_MEDIAN_FILTER_SIZE
    assert loaded.protocol_mode == "flex_only"
    assert loaded.channel_snr == prof.channel_snr

    # Batch calibration suppresses a single-sample ADC spike via causal median filter.
    seq_flex = [GENUINE_OPEN_1] * 10 + [[350, 350, 350, 350, 350]] + [GENUINE_OPEN_1] * 5 + [GENUINE_FIST_1] * 10
    raw_lines = _make_flex_only_lines(seq_flex, start_ts_ms=5000, start_seq=10)
    raw_arr = np.asarray(seq_flex, dtype=np.float64)
    batch_cal = loaded.apply_array(raw_arr)
    assert batch_cal.shape == (len(seq_flex), 5)
    # Single spike at index 10 is suppressed by 5-sample causal median filter.
    assert float(np.max(batch_cal[10, :5])) < 0.25
    # Steady open -> ~0.0, steady fist -> ~1.0 (0.5-count quantization on 6.5-count span is ~0.08).
    assert np.allclose(batch_cal[5, :5], 0.0, atol=0.1)
    assert np.allclose(batch_cal[-1, :5], 1.0, atol=0.1)

    # Exact batch vs RollingSensorBuffer causal median parity.
    buf = RollingSensorBuffer(window_duration_ms=1000, calibration=loaded)
    for line in raw_lines:
        parsed = parse_firmware_line(line, protocol_mode="flex_only")
        assert parsed.packet is not None
        assert buf.push(parsed.packet) == "ok"
    stream_vals = np.vstack(list(buf._values))
    assert stream_vals.shape == batch_cal.shape
    assert np.allclose(stream_vals, batch_cal, atol=1e-9)


def test_unresponsive_noisy_and_drifting_sensors_rejected():
    """Calibration rejects stuck/flat, noisy (SNR < 3), and drifting (repeatability > 0.35) flex channels."""
    rng = np.random.default_rng(7)
    base_open = np.tile(np.asarray(GENUINE_OPEN_1, dtype=np.float64), (40, 1))
    base_fist = np.tile(np.asarray(GENUINE_FIST_1, dtype=np.float64), (40, 1))
    base_rest = base_open.copy()

    # 1. Genuinely unresponsive finger (span = 1 ADC count).
    stuck_fist = base_fist.copy()
    stuck_fist[:, 2] = base_open[:, 2] + 1.0
    with pytest.raises(CalibrationError, match="flex_middle"):
        CalibrationProfile.from_recordings(
            base_open, stuck_fist, base_rest, input_scale_mode="raw_adc", protocol_mode="flex_only"
        )

    # 2. Genuinely unreliable high-noise finger (span ~ 11, noise sigma = 9 -> filtered SNR < 3).
    noisy_open = base_open.copy()
    noisy_fist = base_fist.copy()
    noisy_open[:, 1] += rng.normal(0.0, 9.0, size=40)
    noisy_fist[:, 1] += rng.normal(0.0, 9.0, size=40)
    with pytest.raises(CalibrationError, match="snr"):
        CalibrationProfile.from_recordings(
            noisy_open, noisy_fist, base_rest, input_scale_mode="raw_adc", protocol_mode="flex_only"
        )

    # 3. Unrepeatable / drifting finger (first half vs second half shifts by >35% of span).
    drift_fist = base_fist.copy()
    drift_fist[:20, 0] = 263.0
    drift_fist[20:, 0] = 270.0
    with pytest.raises(CalibrationError, match="repeatability"):
        CalibrationProfile.from_recordings(
            base_open, drift_fist, base_rest, input_scale_mode="raw_adc", protocol_mode="flex_only"
        )


def test_diagnostics_low_range_reports_honest_warn_and_stuck_fails():
    """Diagnostics reports honest WARN (never forced PASS) for low-range flex_only and FAIL for stuck channels."""
    rows = [GENUINE_OPEN_1] * 25 + [GENUINE_FIST_1] * 25 + [GENUINE_OPEN_2] * 25 + [GENUINE_FIST_2] * 25
    lines = _make_flex_only_lines(rows, start_ts_ms=2000, start_seq=0)
    rep = analyze_sensor_stream(
        lines,
        movement_expected=True,
        input_scale_mode="raw_adc",
        protocol_mode="flex_only",
    )
    assert rep["configured_protocol"] == "flex_only"
    assert rep["stuck_channels"] == []
    assert rep["low_range_channels"] == list(FLEX_CHANNELS)
    assert rep["overall_status"] == "WARN"

    # Make flex_ring flat (unresponsive) -> must FAIL.
    flat_rows = [[r[0], r[1], r[2], 153, r[4]] for r in rows]
    flat_lines = _make_flex_only_lines(flat_rows, start_ts_ms=2000, start_seq=0)
    fail_rep = analyze_sensor_stream(
        flat_lines,
        movement_expected=True,
        input_scale_mode="raw_adc",
        protocol_mode="flex_only",
    )
    assert "flex_ring" in fail_rep["stuck_channels"]
    assert fail_rep["overall_status"] == "FAIL"


def test_engine_finger_sensitivity_and_raw_adc_preservation(tmp_path: Path):
    """Per-finger sensitivity test evaluates all 5 fingers and preserves raw ADC counts untouched in .raw.jsonl."""
    eng = CollectorEngine(data_root=tmp_path, mode="genuine_isl_glove")
    eng.record_consent("P01", consented=True)

    open_lines = _make_flex_only_lines([GENUINE_OPEN_1] * 20 + [GENUINE_OPEN_2] * 20, start_ts_ms=1000, start_seq=0)
    finger_streams: dict[str, list[str]] = {}
    for idx, ch in enumerate(FLEX_CHANNELS):
        bent = list(GENUINE_OPEN_1)
        bent[idx] = GENUINE_FIST_1[idx]
        bent2 = list(GENUINE_OPEN_2)
        bent2[idx] = GENUINE_FIST_2[idx]
        finger_streams[ch] = _make_flex_only_lines(
            [bent] * 20 + [bent2] * 20,
            start_ts_ms=3000 + idx * 2000,
            start_seq=100 + idx * 100,
        )

    sens = eng.evaluate_finger_sensitivity(open_lines, finger_streams, protocol_mode="flex_only")
    assert sens["overall_status"] == "WARN"
    assert sens["usable_for_adaptive_calibration"] is True
    assert sens["unresponsive_fingers"] == []
    assert sens["low_range_fingers"] == list(FLEX_CHANNELS)

    # Break one finger -> must FAIL and mark unusable.
    bad_streams = dict(finger_streams)
    bad_streams["flex_thumb"] = _make_flex_only_lines([GENUINE_OPEN_1] * 40, start_ts_ms=20000, start_seq=900)
    bad_sens = eng.evaluate_finger_sensitivity(open_lines, bad_streams, protocol_mode="flex_only")
    assert bad_sens["overall_status"] == "FAIL"
    assert bad_sens["usable_for_adaptive_calibration"] is False
    assert bad_sens["unresponsive_fingers"] == ["flex_thumb"]

    # Calibrate with low-range streams and save a trial -> .raw.jsonl preserves exact raw ADC counts.
    fist_lines = _make_flex_only_lines([GENUINE_FIST_1] * 20 + [GENUINE_FIST_2] * 20, start_ts_ms=4000, start_seq=100)
    rest_lines = _make_flex_only_lines([[258, 178, 145, 155, 147]] * 30, start_ts_ms=7000, start_seq=200)
    eng.calibrate_from_streams(
        open_lines,
        fist_lines,
        rest_lines,
        session_id="S1",
        protocol_mode="flex_only",
        glove_id="G01",
    )
    trial_lines = _make_flex_only_lines([GENUINE_FIST_1] * 35, start_ts_ms=10000, start_seq=300)
    eng.stage_trial_from_lines(
        trial_lines,
        gesture="HELLO",
        session_id="S1",
        split="train",
        protocol_mode="flex_only",
        glove_id="G01",
    )
    csv_p, _ = eng.save_staged_trial()
    raw_p = csv_p.with_suffix(".raw.jsonl")
    assert raw_p.exists()
    first_raw = json.loads(raw_p.read_text(encoding="utf-8").splitlines()[0])
    assert first_raw["flex_adc"] == GENUINE_FIST_1
    assert first_raw["sensor_mode"] == "flex_only"


def test_studio_finger_sensitivity_button_and_cli_calibrate_flex_only(tmp_path: Path, monkeypatch):
    """Tkinter Studio exposes 'Finger Sensitivity Test' and CLI --calibrate works for flex_only."""
    rc = collect_data.main(
        [
            "--calibrate",
            "--mode",
            "simulated",
            "--source",
            "sim",
            "--protocol",
            "flex_only",
            "--participant",
            "P_SIM01",
            "--consent",
            "--session",
            "S_FLEX_CLI",
            "--duration-ms",
            "1000",
            "--data-root",
            str(tmp_path),
        ]
    )
    assert rc == 0
    cal_file = tmp_path / "calibration" / "simulated" / "P_SIM01_S_FLEX_CLI.json"
    assert cal_file.exists()
    prof = CalibrationProfile.load(cal_file)
    assert prof.protocol_mode == "flex_only"

    errors: list[str] = []
    monkeypatch.setattr(messagebox, "showerror", lambda title, msg: errors.append(str(msg)))
    monkeypatch.setattr(messagebox, "askokcancel", lambda title, msg: True)

    orig_mainloop = tk.Tk.mainloop

    def _drive(root: tk.Tk):
        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        btn = next(
            w for w in walk(root) if w.winfo_class() == "TButton" and str(w["text"]) == "Finger Sensitivity Test"
        )
        txt = next(w for w in walk(root) if w.winfo_class() == "Text")

        def run_step():
            btn.invoke()

        def check_done(attempt=0):
            content = txt.get("1.0", "end")
            if '"finger_sensitivity_test"' in content or attempt >= 90:
                assert '"finger_sensitivity_test"' in content
                assert '"usable_for_adaptive_calibration": true' in content
                root.destroy()
                return
            root.after(200, check_done, attempt + 1)

        root.after(100, run_step)
        root.after(400, check_done)
        orig_mainloop(root)

    monkeypatch.setattr(tk.Tk, "mainloop", _drive)
    collect_data.run_tkinter_dashboard(data_root=tmp_path, default_protocol="flex_only")
    assert errors == []


def test_flex_only_and_11ch_pipelines_preserve_prediction_event_contract(tmp_path: Path):
    """5-channel flex_only and 11-channel firmware_v1_raw both train, register, and emit valid PredictionEvent JSON."""
    sim_flex_dir = tmp_path / "data_flex" / "simulated"
    generate_simulated_sessions(
        sim_flex_dir,
        words=["SIM_WORD_01", "SIM_WORD_02", "SIM_WORD_03"],
        trials_per_split={"train": 4, "val": 2, "test": 2},
        duration_ms=2500,
        seed=42,
        protocol_mode="flex_only",
    )
    models_flex = tmp_path / "models_flex"
    flex_summary = run_training_workflow(
        data_dir=sim_flex_dir,
        models_root=models_flex,
        model_version="sim_v1_flex_only",
        feature_config="baseline_66",
        validation_only=True,
        promote=True,
    )
    assert flex_summary["active_channels"] == list(FLEX_CHANNELS)

    # 11-channel pipeline remains completely intact.
    sim_11_dir = tmp_path / "data_11ch" / "simulated"
    generate_simulated_sessions(
        sim_11_dir,
        words=["SIM_WORD_01", "SIM_WORD_02", "SIM_WORD_03"],
        trials_per_split={"train": 4, "val": 2, "test": 2},
        duration_ms=2500,
        seed=42,
        protocol_mode="firmware_v1_raw",
    )
    full_summary = run_training_workflow(
        data_dir=sim_11_dir,
        models_root=tmp_path / "models_11ch",
        model_version="sim_v1_full_11ch",
        feature_config="baseline_66",
        validation_only=True,
        promote=True,
    )
    assert full_summary["active_channels"] == list(ALL_CHANNELS)

    # Signed flex_only model loads into SignBridgePredictor and emits standard PredictionEvent JSON.
    reg = ModelRegistry(models_root=models_flex, track="simulated")
    sim = VirtualGloveSimulator(seed=42)
    cal = CalibrationProfile(
        input_scale_mode="raw_adc",
        protocol_mode="flex_only",
        data_source="simulated",
        flex_open=(float(sim.ADC_OPEN_BASE),) * 5,
        flex_fist=(float(sim.ADC_OPEN_BASE + sim.ADC_SPAN),) * 5,
        gyro_bias=(),
        accel_rest_norm=None,
    )
    pred = SignBridgePredictor.from_registry(
        reg, version="sim_v1_flex_only", calibration=cal, protocol_mode="flex_only"
    )
    assert list(pred.active_channels) == list(FLEX_CHANNELS)
    events = []
    for line in sim.stream_trial("SIM_WORD_01", duration_ms=2500, protocol_mode="flex_only"):
        ev = pred.push_line(line)
        if ev is not None:
            events.append(ev)
    assert len(events) >= 1
    payload = json.loads(events[0].to_json())
    for key in (
        "session_id",
        "event_id",
        "gesture",
        "confidence",
        "text",
        "language",
        "timestamp_ms",
        "data_source",
        "model_version",
        "latency_ms",
    ):
        assert key in payload


def test_repeated_low_range_calibration_mixed_polarity_recalibration_and_report(tmp_path: Path):
    """Latest genuine readings (thumb decreasing, others increasing) pass repeated-pose calibration, tolerate spikes, and allow polarity flip on recalibration."""
    from ml.preprocess import format_calibration_diagnostics

    latest_open_1 = [259, 177, 145, 155, 146]
    latest_fist_1 = [255, 186, 151, 161, 155]
    latest_open_2 = [261, 176, 144, 155, 144]
    latest_fist_2 = [256, 186, 151, 160, 155]

    rng = np.random.default_rng(123)

    def _noisy_hold(center: list[int], n: int = 150, *, add_spikes: bool = True) -> list[list[int]]:
        rows = []
        for i in range(n):
            jitter = rng.choice([-1, 0, 0, 0, 1], size=5)
            row = [int(c + j) for c, j in zip(center, jitter)]
            if add_spikes and i in (3, 70):
                row[0] += 35  # single-sample spike must not defeat MAD noise or 5-sample median
            rows.append(row)
        return rows

    eng = CollectorEngine(data_root=tmp_path, mode="genuine_isl_glove")
    eng.record_consent("P01", consented=True)

    # First calibrate with all-increasing polarity (earlier session)
    o_inc = _make_flex_only_lines([GENUINE_OPEN_1] * 60, start_ts_ms=1000, start_seq=0)
    f_inc = _make_flex_only_lines([GENUINE_FIST_1] * 60, start_ts_ms=3000, start_seq=100)
    r_inc = _make_flex_only_lines([GENUINE_OPEN_1] * 60, start_ts_ms=5000, start_seq=200)
    eng.calibrate_from_streams(
        o_inc,
        f_inc,
        r_inc,
        session_id="S1",
        protocol_mode="flex_only",
        glove_id="G01",
        adc_attenuation="ADC_11db",
    )
    assert eng.calibration is not None
    assert eng.calibration.flex_polarity == ("increasing",) * 5

    # Now recalibrate same session with latest readings where thumb flipped polarity independently!
    open_1_lines = _make_flex_only_lines(_noisy_hold(latest_open_1), start_ts_ms=10_000, start_seq=500)
    fist_1_lines = _make_flex_only_lines(_noisy_hold(latest_fist_1), start_ts_ms=15_000, start_seq=700)
    open_2_lines = _make_flex_only_lines(_noisy_hold(latest_open_2), start_ts_ms=20_000, start_seq=900)
    fist_2_lines = _make_flex_only_lines(_noisy_hold(latest_fist_2), start_ts_ms=25_000, start_seq=1100)

    reports: list[dict] = []
    cal_path = eng.calibrate_from_streams(
        open_1_lines,
        fist_1_lines,
        open_2_lines,
        open_repeat_streams=[open_1_lines, open_2_lines],
        fist_repeat_streams=[fist_1_lines, fist_2_lines],
        on_report=reports.append,
        session_id="S1",
        protocol_mode="flex_only",
        glove_id="G01",
        adc_attenuation="ADC_11db",
    )
    assert cal_path.exists()
    assert len(reports) == 1
    table = format_calibration_diagnostics(reports[0])
    assert "flex_thumb" in table and "FiltSNR" in table
    prof = CalibrationProfile.load(cal_path)
    assert prof.flex_polarity == ("decreasing", "increasing", "increasing", "increasing", "increasing")
    assert prof.median_filter_size == LOW_RANGE_MEDIAN_FILTER_SIZE

    # Signed normalization maps OPEN -> ~0.0 and FIST -> ~1.0 for BOTH decreasing thumb and increasing fingers.
    test_arr = np.asarray([latest_open_1] * 8 + [latest_fist_1] * 8, dtype=np.float64)
    cal_arr = prof.apply_array(test_arr)
    assert np.allclose(cal_arr[6], 0.0, atol=0.25)
    assert np.allclose(cal_arr[-1], 1.0, atol=0.25)

    # Polarity-flipping repeats must STILL emit diagnostics report BEFORE raising CalibrationError.
    bad_reports: list[dict] = []
    bad_open_2 = _make_flex_only_lines([[254, 176, 144, 155, 144]] * 60, start_ts_ms=30_000, start_seq=1300)
    bad_fist_2 = _make_flex_only_lines([[260, 186, 151, 160, 155]] * 60, start_ts_ms=35_000, start_seq=1500)
    with pytest.raises(CalibrationError, match="flex_thumb"):
        eng.calibrate_from_streams(
            open_1_lines,
            fist_1_lines,
            bad_open_2,
            open_repeat_streams=[open_1_lines, bad_open_2],
            fist_repeat_streams=[fist_1_lines, bad_fist_2],
            on_report=bad_reports.append,
            session_id="S1",
            protocol_mode="flex_only",
            glove_id="G01",
            adc_attenuation="ADC_11db",
        )
    assert len(bad_reports) == 1
    assert bad_reports[0]["flex_thumb"]["status"] == "FAIL"


def test_serial_feed_flush_input_clears_stale_uart_and_idle_overrun(monkeypatch):
    """Persistent SerialFeed resets OS UART input buffer and ignores idle-time queue overrun before fresh capture."""
    import sys
    from types import SimpleNamespace
    from ml.serial_io import SerialFeed

    reset_calls = []
    sent_idx = {"n": 0}

    class FakeSerial:
        def __init__(self, *args, **kwargs):
            self.dtr = False
            self.rts = False
            self.port = None
            self._open = False

        def open(self):
            self._open = True

        def close(self):
            self._open = False

        def reset_input_buffer(self):
            reset_calls.append(sent_idx["n"])

        def read_until(self, expected=b"\n", size=2049):
            import time

            time.sleep(0.005)
            i = sent_idx["n"]
            sent_idx["n"] += 1
            pkt = {
                "protocol_version": "1.0",
                "sensor_mode": "flex_only",
                "timestamp_ms": 1000 + i * 20,
                "sequence": i,
                "flex_adc": [259, 177, 145, 155, 146],
            }
            return (json.dumps(pkt) + "\n").encode("utf-8")

    monkeypatch.setitem(sys.modules, "serial", SimpleNamespace(Serial=FakeSerial, SerialException=OSError))
    with SerialFeed("COM7", 115200) as feed:
        # Simulate idle-time overrun while waiting for user prompt.
        feed._publish("status", "overrun: recording interrupted")
        lines = feed.capture(0.15, settle_s=0.05, flush_uart=True)
    assert len(reset_calls) >= 1
    assert len(lines) >= 3
    first_seq = json.loads(lines[0])["sequence"]
    assert first_seq >= reset_calls[-1]

