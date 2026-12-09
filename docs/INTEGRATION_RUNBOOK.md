# SignBridge integration runbook

Run PowerShell from the integration repository root. Use one backend worker and one serial owner. The demo uses local Wi-Fi and USB. The tested laptop platform is 64-bit Windows and CPython 3.14.6. See INTEGRATION_REPORT.md for the boundaries of offline and device verification.

## Prepare the laptop

Keep the same Python installer, Node 24.16.0 with npm 11.13.0, source checkout, .offline/wheelhouse, mobile dependency cache, compatible Expo Go for Android SDK 58 and the firmware team's offline kit on local storage before travelling. The wheelhouse in this checkout includes both Python dependency sets. To refill it on a connected Windows x64 laptop using the matching Python version:

~~~powershell
python -m pip download --only-binary=:all: -d .offline/wheelhouse -r ml/requirements-lock.txt -r backend/requirements.txt
~~~

On the staging laptop, the offline installer and wheels have a local SHA256SUMS.txt. Verify the copied kit before installation.

~~~powershell
Get-Content .offline/SHA256SUMS.txt | ForEach-Object {
    $expected, $name = $_ -split '  ', 2
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path .offline $name)).Hash
    if ($actual -ne $expected) { throw "Checksum mismatch for $name" }
}
~~~

On the destination, create a fresh virtual environment using the matching local interpreter. Run the following from the root in each new shell. Verify the executable and version.

~~~powershell
python --version
python -m venv .venv
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -m pip install --no-index --find-links .offline/wheelhouse -r ml/requirements-lock.txt -r backend/requirements.txt
& $py -m pip check
~~~

## Run a simulated demonstration

Generate these private local artifacts once per new registry. The supplied integration checkout already contains the signed member4_raw_demo version. Existing versions are immutable.

~~~powershell
& $py -m ml.simulator --protocol firmware_v1_raw --generate-dataset data/simulated/member4_demo
& $py -m ml.train --data data/simulated/member4_demo --phase A --validation-only --no-promote --model-version member4_raw_demo
~~~

Connect both devices to the same local network. For a phone hotspot, connect the laptop to that hotspot, run ipconfig and use the laptop's IPv4 address on the hotspot adapter. Bind to that address or use 0.0.0.0 to listen on all interfaces. The default bind is loopback. Select a Private network profile for the trusted hotspot. If inbound traffic is blocked, an administrator can add a scoped rule, then remove it after the demonstration:

~~~powershell
New-NetFirewallRule -DisplayName 'SignBridge demo LAN' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000,8081 -RemoteAddress LocalSubnet -Profile Private
# After the demonstration:
# Remove-NetFirewallRule -DisplayName 'SignBridge demo LAN'
~~~

~~~powershell
$env:SIGNBRIDGE_TRACK='simulated'
$env:SIGNBRIDGE_MODEL_VERSION='member4_raw_demo'
$env:SIGNBRIDGE_PROTOCOL='firmware_v1_raw'
$env:SIGNBRIDGE_HOST='0.0.0.0'
$env:SIGNBRIDGE_BACKEND_PORT='8000'
& $py -m backend.server
~~~

In another shell, run Invoke-RestMethod http://127.0.0.1:8000/health. Check the selected track, loaded version and last_event_id. The simulator alternates a three-second foreground gesture with three seconds of IDLE. The ML predictor emits accepted events only. Ctrl+C releases the predictor and COM port. A worker can restart three times with 1, 2 and 4 seconds of backoff. Inspect ml_stream.last_error on HTTP 503 before restarting the backend. A client that disconnects may miss gestures while offline.

## Android and speech

Before losing internet, install the cached .offline/sdk58.apk (Expo Go 58.0.6) on the Android phone and download an English (India) voice in the system text-to-speech engine. Preview that voice with mobile data and internet Wi-Fi disabled. Preserve the installer and the Node dependency cache for the target OS and architecture. Expo Go serves as the native runtime for this deployment. [Expo SDK 58 Android installation](https://expo.dev/go?platform=android&device=true&sdkVersion=58) · [Expo Speech](https://docs.expo.dev/versions/v58.0.0/sdk/speech/)

~~~powershell
cd mobile-app
npm.cmd ci --offline --cache ../.offline/npm-cache --no-audit --no-fund
$env:EXPO_OFFLINE='1'
.\node_modules\.bin\expo.cmd start --offline --port 8081
~~~

If preparing a replacement cache while online, run npm.cmd ci --cache ../.offline/npm-cache --no-audit --no-fund from mobile-app first. Rehearse the offline install before travelling.

Scan the local Metro QR code with Expo Go or enter the printed exp:// address manually. In the app enter the laptop IP with optional backend port, then save. Check the simulation banner, wait for two matching gestures and confirm two history entries and two spoken phrases. Tap Speak Again while the gesture is displayed. Stop Speaking clears the active and queued speech. Disable mobile data while retaining hotspot connectivity, then repeat. Turn the hotspot off and on and confirm reconnection. Record the phone, Android version, engine, voice and audible outcome. For connectivity checks, open the laptop /health URL in the phone browser. The laptop must remain on the LAN and run Metro and the backend.

## Physical bring-up, calibration and genuine operation

1. Members 1 and 2 confirm actual ADC1 pins, voltage divider values and MPU6050 axes, gains and address against firmware/include/config.h. Inspect wiring and supply levels before connecting the board. Use firmware/HARDWARE_INTEGRATION.md.
2. Restore the Member 2 kit containing hardware/, simulation/, toolchain/ and manifest.json. Verify each image with Get-FileHash against firmware/OFFLINE_DEPLOYMENT.md and the manifest. Install PlatformIO Core 6.2.0 into a fresh compatible Python environment using a prepared wheel cache. Set PLATFORMIO_CORE_DIR to the restored toolchain directory. The project pins espressif32 9.0.0. Keep the two sets of binary images separately labelled.
3. From the repo root compile both environments with the following commands. Use the actual port from Device Manager. Upload only the hardware environment for the physical glove.

~~~powershell
pio run -d firmware -e esp32dev
pio run -d firmware -e esp32dev_sim
pio run -d firmware -e esp32dev -t upload --upload-port COM5
& $py -m ml.diagnostics --source serial --protocol firmware_v1_raw --port COM5 --duration-s 5 --guided-movement
& $py -m ml.collect_data --gui --port COM5 --adc-attenuation ADC_11db
~~~

4. Inspect raw channel order, 40–60 Hz measured rate, gaps, motion response and sensor status. In Studio select genuine_isl_glove, record consent and enter wearer, session, glove and launch Studio with the verified attenuation shown above. Connect the COM port. Run Guided Calibration through open hand, fist and relaxed rest for each glove fit/session. Validate pilot signs with the signer and capture separate train, validation and reserved test sessions with IDLE and OTHER. Follow the sample counts, pilot checks and promotion gates in ml/HACKATHON_RUNBOOK.md.
5. After validation selects settings, train a uniquely named local signed genuine model. The following is a Phase A example. Use the selected settings for that phase, and score the frozen version only after selection.

~~~powershell
& $py -m ml.train --track genuine --data data/raw --phase A --validation-only --model-version phase_A_selected --window-ms 1500 --feature-config baseline_66 --n-estimators 100
& $py -m ml.train --track genuine --data data/raw --phase A --evaluate-frozen phase_A_selected
~~~

6. Run guided calibration for the live session. Close Studio/diagnostics to release the COM port. Stop the simulated backend. In the same shell as the bind settings above, set these example values to match the actual profile and installed registry version exactly.

~~~powershell
$env:SIGNBRIDGE_TRACK='genuine'
$env:SIGNBRIDGE_MODEL_VERSION='phase_A_selected'
$env:SIGNBRIDGE_PROTOCOL='firmware_v1_raw'
$env:SIGNBRIDGE_PORT='COM5'
$env:SIGNBRIDGE_BAUD='115200'
$env:SIGNBRIDGE_PARTICIPANT='P01'
$env:SIGNBRIDGE_SESSION='LIVE'
$env:SIGNBRIDGE_GLOVE='G01'
$env:SIGNBRIDGE_ADC_ATTENUATION='ADC_11db'
$env:SIGNBRIDGE_CALIBRATION='data/calibration/genuine_isl_glove/P01_LIVE.json'
& $py -m backend.server
~~~

7. Read /health, verify the loaded model, check actual gesture, ID and provenance on the phone, and repeat after deliberate USB reconnect and glove refit/recalibration. Record genuine accuracy separately using the frozen holdout.

## Backup and restore

With collection, training and inference stopped, back up the complete models/<track>/ registry, bundle and metadata, models/.last_event_id.json, and matching calibration profiles on access-controlled offline media. Preserve ml/.local-signing-key separately under restricted access. Restore that exact HMAC key before loading backed-up models. Protect consent and private recordings according to participant permissions. Verify backup checksums privately and rehearse a simulated restore before restoring genuine assets. Keep wheelhouses, binaries, dependency caches and all participant/model materials outside Git.

## Repeat the software audit

~~~powershell
& $py -m pytest ml/tests simulator -q
& $py -m pytest backend/test_websocket.py -q -s --durations=5
~~~

Use the signed simulated demo and Node 24 for the second command. Tests use an ephemeral loopback port, kill only their test predictor, and exercise the production mobile handler with a speech-call recorder.
