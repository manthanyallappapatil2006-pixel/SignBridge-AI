# Five-flex ESP32 fallback

Use the separate esp32dev_flex_only firmware target and select flex_only throughout collection and prediction. This target reads the existing ADC1 pins in thumb-to-little order (32, 33, 34, 35, 36). It uses the existing 20 ms scheduler and 115200 baud serial port. It reads the five ADCs directly and skips I²C and MPU6050 initialization. The original esp32dev target still supplies the eleven-channel stream.

Each fallback JSON line carries protocol_version "1.0", sensor_mode "flex_only", timestamp_ms, sequence and five integer flex_adc counts. Simulated frames additionally carry data_source "simulated". The sensor_mode field distinguishes an intentional five-channel frame from a damaged eleven-channel packet. Open/fist calibration handles either divider polarity independently on each finger. The saved profiles, raw files, CSVs, training features and live windows use the same five-channel order. The baseline Random Forest receives 30 features. PredictionEvent and the phone speech interface stay compatible.

## Compile and upload from PowerShell

Close serial monitors, Studio and the backend before flashing or opening the port. Run the following in one PowerShell window. Set $port to the ESP32 port reported by list_ports.

~~~powershell
Set-Location 'D:\SignBridge-integration'
$py = (Resolve-Path '.venv\Scripts\python.exe').Path
$pio = (Resolve-Path '.venv\Scripts\pio.exe').Path
& $py -m serial.tools.list_ports -v
$port = 'COM5'
& $pio run -d firmware -e esp32dev_flex_only
if ($LASTEXITCODE -ne 0) { throw 'Flex firmware build failed' }
& $pio run -d firmware -e esp32dev_flex_only -t upload --upload-port $port
if ($LASTEXITCODE -ne 0) { throw 'Flex firmware upload failed' }
~~~

For the installed Arduino CLI toolchain on this laptop, the following is an alternative build and upload procedure. It stages the same project sources in an ignored Arduino sketch directory and uses the ESP32 Dev Module board definition. Choose one upload procedure.

~~~powershell
$arduino = 'D:\Fire Guard\data\arduino\arduino-cli.exe'
$env:ARDUINO_DIRECTORIES_DATA = 'D:\Fire Guard\data\arduino\packages'
$sketch = '.offline/flex-firmware/SignBridgeFlex'
$bin = '.offline/flex-firmware/bin'
New-Item -ItemType Directory -Force $sketch | Out-Null
Copy-Item firmware/src/*.cpp,firmware/src/*.h,firmware/include/config.h $sketch
Set-Content "$sketch/SignBridgeFlex.ino" '// setup and loop are in main.cpp'
& $arduino compile --fqbn esp32:esp32:esp32 --build-property 'compiler.cpp.extra_flags=-DSIGNBRIDGE_FLEX_ONLY' --output-dir $bin --jobs 2 $sketch
if ($LASTEXITCODE -ne 0) { throw 'Flex firmware build failed' }
& $arduino upload --fqbn esp32:esp32:esp32 --port $port --input-dir $bin $sketch
~~~

## Check the glove and calibrate

Use an isolated, ignored data directory so older recordings remain available for the eleven-channel model. Move all five fingers through their range during diagnostics. Inspect the five channel spans, stuck or saturated channels, actual_hz and sequence gaps.

~~~powershell
$data = Join-Path $PWD '.offline\flex-glove\data'
& $py -m ml.diagnostics --source serial --protocol flex_only --port $port --baud 115200 --duration-s 8 --guided-movement
if ($LASTEXITCODE -ne 0) { throw 'Inspect the diagnostic report before collecting' }
& $py -m ml.collect_data --gui --mode genuine_isl_glove --protocol flex_only --port $port --adc-attenuation ADC_11db --data-root $data
~~~

In Studio select participant P01, glove G01 and session FLEX_TRAIN. Confirm actual participant consent, connect the COM port and click **Guided Calibration**. Hold open hand, closed fist and relaxed rest when prompted. Only the five ADC values are captured in each pose. Check the saved profile and five live values. Use **Countdown & Record** and **Save Trial**, or close Studio to release the port and use the CLI below.

## Record real trials

Collect distinguishable finger postures that the signer has verified. The example uses HELLO, YES and WATER plus IDLE and OTHER. Record intentional return-to-rest and non-target movements for OTHER. Flex-only sensing cannot distinguish gestures that differ solely in wrist orientation or motion.

Define this function once in the same PowerShell window. Use it after obtaining consent. Each Enter starts one 2.5-second trial. It checks that the matching session calibration exists and stops on a failed capture.

~~~powershell
function Record-FlexSession([string]$sessionId, [string]$partition, [int]$repetitions) {
    $cal = Join-Path $data "calibration\genuine_isl_glove\P01_$sessionId.json"
    if (!(Test-Path -LiteralPath $cal)) { throw "Calibrate $sessionId in Studio first" }
    foreach ($word in @('HELLO','YES','WATER','IDLE','OTHER')) {
        foreach ($trial in 1..$repetitions) {
            Read-Host "Prepare $word ($trial/$repetitions). Press Enter to record" | Out-Null
            & $py -m ml.collect_data --mode genuine_isl_glove --source serial --protocol flex_only --port $port --baud 115200 --participant P01 --session $sessionId --glove G01 --adc-attenuation ADC_11db --calibration $cal --split $partition --gesture $word --duration-ms 2500 --trials 1 --consent --data-root $data
            if ($LASTEXITCODE -ne 0) { throw "Review the failed $word capture and session files" }
        }
    }
}
Record-FlexSession FLEX_TRAIN train 8
~~~

Start a separate glove-wear session for validation. Run the same Studio command, set the session to FLEX_VAL, repeat guided calibration, then close Studio. Record independently:

~~~powershell
Record-FlexSession FLEX_VAL val 4
~~~

The counts above exercise a pilot. Evaluate using independent genuine recordings before reporting recognition accuracy.

## Train and run the backend

Train a new signed version. Review the per-class validation metrics and gate. Use a fresh version name on subsequent runs. Explicit selection keeps the existing active model available.

~~~powershell
$version = 'flex_phase_a_v1'
& $py -m ml.train --data "$data/raw" --phase A --validation-only --no-promote --model-version $version --window-ms 1500 --n-estimators 100
if ($LASTEXITCODE -ne 0) { throw 'Training failed' }
~~~

Calibrate the current wearer/session again in Studio as FLEX_LIVE, then close Studio. Start the existing backend and connect the phone to the laptop IP on port 8000.

~~~powershell
$env:SIGNBRIDGE_TRACK = 'genuine'
$env:SIGNBRIDGE_PROTOCOL = 'flex_only'
$env:SIGNBRIDGE_MODEL_VERSION = $version
$env:SIGNBRIDGE_PORT = $port
$env:SIGNBRIDGE_BAUD = '115200'
$env:SIGNBRIDGE_PARTICIPANT = 'P01'
$env:SIGNBRIDGE_SESSION = 'FLEX_LIVE'
$env:SIGNBRIDGE_GLOVE = 'G01'
$env:SIGNBRIDGE_ADC_ATTENUATION = 'ADC_11db'
$env:SIGNBRIDGE_CALIBRATION = Join-Path $data 'calibration\genuine_isl_glove\P01_FLEX_LIVE.json'
$env:SIGNBRIDGE_HOST = '0.0.0.0'
$env:SIGNBRIDGE_BACKEND_PORT = '8000'
& $py -m backend.server
~~~

From another window use Invoke-RestMethod http://127.0.0.1:8000/health to check the loaded version and increasing event IDs. To return to eleven channels, build and upload esp32dev and launch with firmware_v1_raw, its own signed model and a matching eleven-channel calibration.
