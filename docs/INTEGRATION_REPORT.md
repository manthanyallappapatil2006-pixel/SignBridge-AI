# SignBridge pre-hardware integration audit

**Review status, 9 December 2026.** The simulated path passed from raw synthetic gestures through the signed Random Forest, FastAPI, WebSocket and production mobile event handler to a recorded en-IN speech invocation. The laptop can switch to the genuine serial configuration through environment variables. Physical commissioning, genuine recognition accuracy and audible phone speech remain pending.

## Source and ownership

| Source | Verified GitHub commit |
|---|---|
| Shared main | 4a2a83326fe76892575b0b428433fc691a7dce87 |
| Member 2 firmware-final | f833c95e1dc4fcb89e829881fcc2c86d8943f3ef |
| Member 3 ml-final | b27143d12eb92c84c58f6deef65e3e938d7d24ac |
| Member 4 application-final | feae1e2b18684fdf5e0b33749c08f9beedc4831a |

Local clone D:\SignBridge-integration, branch integration/hackathon. Remote heads matched at entry and at final check. No remote integration branch was present. The firmware head fast-forwarded shared main, followed by local merges of the two other approved heads. The sole textual conflict was the root .gitignore. The resolved file retains both branches' rules and adds exclusions for dependency trees, deployment caches, binary images and Android signing artifacts. Representative private, generated and toolchain paths passed git check-ignore. The frozen D:\hand gesture checkout retained its original feature/ml status and two pre-existing untracked entries. Member 2 files match the approved head.

## Corrections for review

- **Member 4 backend.** Configuration selects an explicit track, source, protocol and model. Genuine launch passes all identity, serial and calibration arguments to ml.predict. ML verifies the signed registry entry and calibration compatibility. Startup and error records are available at /health. One supervised predictor feeds independent 16-event client queues with two-second send deadlines. Slow or overflowing clients disconnect. Shutdown reaps the interpreter. The unused placeholder POST /sensor now returns 404.
- **Member 4 mobile.** The production socket handler validates frames and reconnects after two seconds. Changing the address closes the previous connection. The handler checks the event ID before display, history or speech. New IDs with identical text are accepted. History holds 20 events. One active utterance and up to eight queued events preserve speech order. At capacity, the app reports that automatic speech was skipped. Stop clears the queue. Manual replay goes through the same speech controller. The last accepted provenance remains visible when the five-second gesture display clears.
- **Member 3 collector.** A CLI invocation test reproduced Studio dropping --adc-attenuation. Guided calibration therefore saved the default unverified value, incompatible with an explicitly configured ADC_11db backend. The integration change threads the existing option into the GUI's calibration and capture calls. The original default is retained. A regression test checks the CLI handoff, and a driven Tk session checks the saved profile and trial capture. Member 3 should review this small collector change.
- **Shared protocol.** docs/protocol.md reconciles the Member 3 proposal with the firmware emitter, adapter and relay. Members 1–4 should review before publication.

## Executed checks

| Check | Result |
|---|---|
| Existing Windows ML environment | CPython 3.14.6 x64. Full existing ML suite plus four Member 2 simulator tests passed, 143 tests in 155.71 s. |
| Offline Python rebuild | Created a fresh venv, installed pinned ML plus backend wheels with --no-index, and pip check found no broken requirements. FastAPI 0.166.0, Uvicorn 0.56.0 and websockets 17.4. Complete backend pins are in backend/requirements.txt. The local wheelhouse contains 41 archives, including surplus cached versions. Checksum replay passed for all 41 wheels and the Expo Go APK. |
| Source suite plus integration | 148 tests passed in 135.47 s in the offline-built venv before the new Studio regression. After the collector fix, ML and firmware suites passed 144 tests in 77.88 s. The strengthened raw Studio calibration test also passed separately in 14.67 s. Final repository-wide run on the complete tree: 149 passed in 134.96 s, including the live pipeline in 41.74 s. The ML suites produced 1,313 warnings, including the joblib/NumPy shape deprecation. |
| Transport and provenance | 50 actual packets from Member 2's generator passed the raw v1 adapter and retained simulated provenance. The genuine predictor ingestion guard rejected each. The four firmware host tests also covered channel bounds, sequence and UART budget. |
| Training and restore | Member 3's raw gesture simulator generated 80 trials. Validation-only training wrote signed simulated version member4_raw_demo with 100 trees, 66 features and a 1,500 ms window. The backend loaded the explicitly selected version. A separate temporary restore loaded the registry and copied signing key. A different key was rejected. |
| Targeted integration suite | Five tests passed in 66.48 s. The live pipeline took 45.42 s, retry exhaustion 7.25 s, genuine configuration checks 6.21 s and blocked-sender isolation 2.03 s. Tests use explicit assertions and deadlines. |
| WebSocket and mobile | Two simultaneous clients received identical accepted frames with increasing IDs and identical text. Killing the predictor triggered one restart and subsequent higher IDs. A reconnected client received a new event. The production TypeScript socket client then connected to the same live relay under Node. Its handler invoked the speech recorder with en-IN. Duplicate deliveries, IDLE, OTHER, malformed payloads, same-text repeats, manual replay, stop, queue overflow, bounded history and stale socket callbacks were exercised. |
| Genuine fail-closed | Missing profile returned HTTP 503 with its path and no predictor. Genuine command assembly used serial and the configured COM, baud, identity and attenuation. A missing genuine registry version and a participant mismatch produced explicit predictor errors and empty stdout. Negative fixtures did not create a genuine model. |
| Shutdown and health | Full process-tree assertions passed after forced predictor failure and graceful server exit. A separate invocation of python -m backend.server reached HTTP 200 and streaming with the selected signed version. POST /sensor returned 404. After Ctrl+C, Uvicorn logged completed shutdown and both the predictor PID and listener were gone. The terminal returned code 1 on interrupt. |
| Mobile dependencies and bundle | With Node 24.16.0 and npm 11.13.0, npm ci --offline installed 477 packages from the staged Windows cache. TypeScript no-emit passed. ESLint using the SDK 58 Expo flat configuration passed with zero warnings. Offline Android export bundled 605 modules in 5.304 s, producing a 1,527,396-byte Hermes bundle. |
| Expo Go local serving | The offline Metro command served the Android SDK 58 manifest and a 3,953,182-byte launch bundle on loopback in 2.95 s. Metro warned about optional manifest asset resolution during verification. The complete SDK 58 Expo Go 58.0.6 APK matched the official release SHA-256, d15a4e02fc97ac4d86b8bfa4bde9dad377359fa26a42f40ff84a1f718bd70fb8. |

The live test uses the gesture simulator for classification. The Member 2 host generator exercises sensor transport. Slow-client isolation was tested with a deterministically blocked send alongside a responsive sender. Speech completion and stop callbacks were supplied by a test double. Test logs, deployable caches, installer, checksums and Android bundle remain local under .offline/. Source and executable tests are in Git.

## Failures encountered and disposition

The initial Python package-index attempt could not resolve FastAPI. Download through the public PyPI index succeeded, followed by a local-only install. The first npm install lost a network connection. An offline retry exposed uncached package archives. The lockfile-integrity-checked cache was completed and replayed successfully. The first monolithic Expo Go download stalled. The staged sdk58.apk was assembled from verified byte ranges and matched against the publisher digest. Only sdk58.apk is the validated installer.

A Windows venv launcher could disappear while its interpreter remained alive. A PID-only check missed this. The backend now starts the base Windows interpreter with the venv launcher environment, and the test checks descendants. A redundant WebSocket close initially logged a disconnect traceback. The corrected shutdown accepts an already disconnected peer. The first Metro launch rejected combined --offline and --lan options. The verified instructions use --offline alone. Lint surfaced an effect resetting UI state synchronously. The address-change handler now performs the reset.

## Pending acceptance

- Neither PlatformIO nor the documented Member 2 binary/toolchain backup was found on this laptop. Neither firmware environment was compiled in this audit. Member 2's published filenames, versions and hashes are recorded in firmware/OFFLINE_DEPLOYMENT.md. Obtain the kit and verify hashes, compile both targets, then upload the hardware build to the actual board.
- No assembled glove, genuine signed model, genuine live-session calibration or consented physical test set was available. Confirm ADC pin wiring and attenuation, divider values, IMU mounting, sustained sampling and real-device disconnect recovery before claiming hardware readiness.
- No physical Android speech or phone-to-laptop hotspot traversal was verified. Install the cached Expo Go APK, verify an offline en-IN voice on the target phone, then follow the two-gesture and manual stop/replay checks in the runbook. Firewall commands are documented for the venue laptop. No firewall settings were changed during this audit.
- The first accepted event supplies the phone's provenance banner. A reconnect receives future events only. A waiting health state indicates predictor availability, and a streaming state records receipt of accepted events. Neither measures sensor health or speech audibility.
- Publication requires review of this report, the shared protocol and owner-specific corrections, followed by team approval.
