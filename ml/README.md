
# SignBridge AI — Machine Learning Module

## Overview

SignBridge AI is a wearable ISL gesture recognition project.

The glove collects sensor readings using:
- 5 Flex sensors
- MPU6050 accelerometer
- MPU6050 gyroscope
- ESP32 microcontroller

The ML module converts sensor readings into gesture predictions.
The predicted text can later be converted into speech through
the connected mobile application.

## ML Architecture

ESP32 Raw Sensor Data
        |
        v
Data Collection
        |
        v
Preprocessing
        |
        v
Feature Extraction
        |
        v
Random Forest Classifier
        |
        v
Gesture Prediction
        |
        v
Text Output

## Sensor Configuration

| Sensor | Channels | ML Input |
|---|---:|---|
| Flex sensors | 5 | Normalized 0–1 |
| Accelerometer | 3 | m/s² |
| Gyroscope | 3 | rad/s |

Sampling rate: 50 Hz

Window duration: 2 seconds

Expected samples per window: 100

## Project Structure

ml/
    config.py
    collect_data.py
    preprocess.py
    features.py
    train.py
    evaluate.py
    predict.py

data/
    raw/
    processed/

models/
notebooks/
tests/
docs/
    protocol.md

## Installation

Create and activate a virtual environment:

Windows PowerShell:

    py -3.11 -m venv .venv
    .venv\Scripts\Activate.ps1

Install dependencies:

    python -m pip install -r requirements.txt

## Run Tests

    python -m pytest -q

## Data Collection

After connecting compatible ESP32 firmware:

    python -m ml.collect_data --port COM3 --participant P01 --trial T01 --label idle --glove G01 --calibration calibration.json --duration 5

Replace COM3 with the actual serial port.

The calibration file must contain straight_adc and bent_adc
values for all five fingers.

## Model Training

The training module expects a processed feature CSV containing:

- participant_id
- trial_id
- label
- 66 extracted features

Run:

    python -m ml.train --dataset data/processed/features.csv

## Prediction

After training and preparing a recording:

    python -m ml.predict --input recording.jsonl --calibration calibration.json

Prediction requires a trained model and matching calibration.

## Current Development Status

- [x] ML project structure
- [x] Sensor protocol documentation
- [x] Raw sensor preprocessing
- [x] Flex calibration and normalization
- [x] Statistical feature extraction
- [x] Serial data collector implementation
- [x] Random Forest training module
- [x] Evaluation module
- [x] Prediction module
- [x] Initial synthetic software tests
- [ ] Genuine ISL sensor dataset collection
- [ ] Real hardware integration
- [ ] Held-out participant evaluation

## Important

Synthetic tests validate software functionality only.
They do not establish real-world ISL recognition accuracy.

Real model evaluation requires genuine, labelled ISL sensor recordings.
