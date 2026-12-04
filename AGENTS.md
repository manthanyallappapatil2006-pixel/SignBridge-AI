# SignBridge AI — Repository Instructions

## Project goal
Build a limited-vocabulary Indian Sign Language (ISL) gesture-to-text-and-speech prototype. This is not unrestricted ISL translation.

## Before making changes
1. Read this file and `docs/protocol.md`.
2. Work only in your assigned folders and feature branch.
3. Check existing code before creating or replacing files.
4. Coordinate interface changes with the members who consume them.

## Team ownership
- Member 1 — Hardware: `hardware/`, branch `feature/hardware`
- Member 2 — Firmware/IoT: `firmware/` and `simulator/`, branch `feature/firmware`
- Member 3 — AI/ML: `ml/`, `data/`, and `models/`, branch `feature/ml`
- Member 4 — Backend/mobile app/TTS: `backend/` and `mobile-app/`, branch `feature/application`

## Engineering rules
- Keep `main` stable. Submit changes through pull requests; do not push feature work directly to `main`.
- Keep commits focused and explain what changed.
- Add or update setup instructions and tests for each module.
- Reuse the shared sensor and prediction contracts in `docs/protocol.md`.
- Do not commit API keys, passwords, tokens, private participant information, or other secrets.
- Do not fabricate datasets, test results, physical validation, or model accuracy.
- Mark mock/simulated inputs and outputs clearly as mock/simulated.
- Do not add optional BLE/mobile inference or extra architecture until the primary USB/laptop/local-Wi-Fi/phone path works.

## Completion standard
Before opening a pull request, run the relevant available checks and report exactly what passed, failed, or could not be tested. Hardware-dependent validation must be identified as pending until real hardware is available.
