"""Bench fixtures for the physical five-ADC protocol. Nothing here is glove evidence."""
import json

import numpy as np
import pytest

from ml.collect_data import CollectorEngine
from ml.dataset import load_trial_pair
from ml.diagnostics import analyze_sensor_stream
from ml.firmware_adapter import parse_firmware_line
from ml.predict import SignBridgePredictor
from ml.preprocess import CalibrationError, CalibrationProfile
from ml.protocol import FLEX_CHANNELS, ProvenanceError
from ml.registry import ModelRegistry
from ml.train import run_training_workflow


def frames(start, position, count=125):
    # Both divider polarities occur on real assemblies.
    adc = [position, 3500-position, position+50, 3600-position, position+100]
    return [json.dumps(dict(protocol_version="1.0", sensor_mode="flex_only", sequence=i,
                            timestamp_ms=i*20, flex_adc=adc)) for i in range(start, start+count)]


def test_flex_frame_is_explicit_and_strict():
    obj = json.loads(frames(0, 1000, 1)[0])
    assert parse_firmware_line(json.dumps(obj), protocol_mode="firmware_v1_raw").packet is None
    for bad in [dict(obj, mpu6050_raw=[0]*6), dict(obj, sensor_mode="other"),
                dict(obj, flex_adc=[0]*4), dict(obj, flex_adc=[4096]*5), dict(obj, flex_adc=[True]*5)]:
        assert parse_firmware_line(json.dumps(bad), protocol_mode="flex_only").packet is None


def test_flex_calibrate_record_train_predict(tmp_path, monkeypatch):
    from ml import registry
    monkeypatch.setattr(registry, "TRUST_KEY", tmp_path/"test.key")
    root = tmp_path/"data"
    models = tmp_path/"models"
    opts = dict(glove_id="G01", protocol_mode="flex_only", adc_attenuation="ADC_11db")
    for split in ("train", "val"):
        engine = CollectorEngine(data_root=root, mode="genuine_isl_glove")
        engine.record_consent("P01", consented=True)
        path = engine.calibrate_from_streams(frames(0,500), frames(125,3000), frames(250,800),
                                             session_id=split, **opts)
        cal = CalibrationProfile.load(path)
        assert cal.gyro_bias == () and cal.accel_rest_norm is None
        np.testing.assert_allclose(cal.apply_values(json.loads(frames(0,3000,1)[0])["flex_adc"]), 1)
        with pytest.raises(CalibrationError):
            cal.apply_values([500]*11)
        for label, pos in [("WATER",2300), ("IDLE",700), ("OTHER",1400)]:
            lines = frames(375,pos)
            stage = engine.stage_trial_from_lines(lines, gesture=label, split=split, session_id=split, **opts)
            assert stage["values"].shape == (125,5)
            csv, _ = engine.save_staged_trial()
            rec = load_trial_pair(csv, require_genuine=True)
            assert rec.values.shape == (125,5)
            assert "mpu6050_raw" not in csv.with_suffix(".raw.jsonl").read_text()
        with pytest.raises(ProvenanceError):
            engine.stage_trial_from_lines([json.dumps(dict(json.loads(lines[0]), data_source="simulated"))],
                                          gesture="IDLE", split=split, session_id=split, **opts)
    diag = analyze_sensor_stream(lines, protocol_mode="flex_only")
    assert diag["actual_hz"] == 50 and set(diag["channel_stats"]) == set(FLEX_CHANNELS)
    assert diag["accel_mean_norm_ms2"] is None and diag["gyro_rms_rads"] is None
    result = run_training_workflow(data_dir=root/"raw", models_root=models, model_version="bench",
                                   validation_only=True, promote=False, n_estimators=20)
    assert result["active_channels"] == list(FLEX_CHANNELS)
    reg = ModelRegistry(models_root=models, track="genuine")
    pred = SignBridgePredictor.from_registry(reg, version="bench", calibration=cal,
        protocol_mode="flex_only", event_state_path=tmp_path/"counter")
    assert pred.estimator.n_features_in_ == 30
    events = [ev for line in frames(500,2300) if (ev := pred.push_line(line, already_calibrated=False))]
    assert events and events[0].gesture == "WATER" and events[0].language == "en-IN"
    with pytest.raises(CalibrationError):
        SignBridgePredictor.from_registry(reg, version="bench", calibration=cal, protocol_mode="firmware_v1_raw")
