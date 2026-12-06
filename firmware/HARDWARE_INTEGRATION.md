# SignBridge Hardware Integration and Physical Validation

This document prepares the ESP32 glove for the genuine ISL demonstration. The firmware, simulator, build artifacts and diagnostics are prepared in software. **No physical sensor, wiring, ADC, power or glove validation has been performed yet.** Complete every checklist item with the real hardware before collecting genuine data.

The proposed circuit below must be reviewed and approved by Member 1 (Hardware) before power-on. No approved schematic is currently committed in `hardware/`.

## 1. Hardware requirements

- ESP32 DevKit board matching the PlatformIO `esp32dev` board definition (4 MB flash, USB-to-UART bridge).
- MPU6050 breakout or bare MPU6050 on a 3.3 V-compatible carrier.
- Five flex sensors with fixed divider resistors.
- 3.3 V and GND distribution, common ground between ESP32, MPU6050 and flex dividers.
- USB data cable (not charge-only) and a Windows PC.
- Multimeter for continuity, divider-node voltage and rail checks.
- Optional logic analyser for I2C and UART checks.
- USB serial driver for the actual board: Silicon Labs CP210x or WCH CH340/CH341 are common on ESP32 DevKit boards. Confirm the bridge chip rather than assuming.

## 2. Proposed pin mapping

| Signal | ESP32 pin | Notes |
| --- | ---: | --- |
| Thumb flex | GPIO 32 | ADC1 channel, 12-bit raw |
| Index flex | GPIO 33 | ADC1 channel, 12-bit raw |
| Middle flex | GPIO 34 | Input-only pin, ADC1 channel |
| Ring flex | GPIO 35 | Input-only pin, ADC1 channel |
| Little flex | GPIO 36 | Input-only pin, ADC1 channel |
| MPU6050 SDA | GPIO 21 | I2C data |
| MPU6050 SCL | GPIO 22 | I2C clock |
| MPU6050 AD0 | GND | Address `0x68` |
| MPU6050 VCC | 3.3 V | Verify the breakout regulator and logic levels |
| MPU6050 GND | GND | Common ground |

The pin mapping is centralized in `firmware/include/config.h`. Final wiring must be confirmed with Member 1 before soldering or power-on. If the mapping changes, update `config.h`, this document and the ML handover together.

GPIO 34, 35 and 36 are input-only and do not provide internal pull-ups. Do not rely on internal pull-ups for those pins.

## 3. Proposed flex-sensor circuit

Each flex sensor needs a voltage divider. Do not connect a flex sensor directly between 3.3 V and GND or directly to an ADC pin without a divider.

```text
3.3 V --- R_flex (flex sensor) ---+--- ESP32 ADC pin (GPIO 32/33/34/35/36)
                                  |
                                  R_fixed
                                  |
                                 GND
```

- Choose `R_fixed` from the actual flex-sensor resistance range so the divider node stays inside the ADC's usable range across open and fully bent positions.
- The node voltage must never exceed 3.3 V. The ESP32 ADC is not 5 V tolerant.
- `ADC_11db` attenuation is configured, but it does **not** guarantee safe input voltage or linearity. Measure the actual divider voltages and verify the ESP32 variant's ADC limits.
- Keep divider current within the 3.3 V regulator budget. Five continuously powered dividers still draw current.

## 4. Power and electrical safety

- Power the ESP32 from USB. Power the MPU6050 and flex dividers from the ESP32 3.3 V rail only if the regulator and wiring can supply the total current.
- Connect all grounds together before connecting signal wires.
- Do not feed 5 V into any ESP32 GPIO or the MPU6050 logic pin.
- Verify the MPU6050 carrier accepts 3.3 V. Some carriers include a regulator and level shifting; bare chips do not.
- Verify sensor polarity, divider resistor values and insulation before applying power.
- Disconnect USB before changing wiring.

## 5. Identify the COM port

Connect the ESP32 with a data-capable USB cable, then run one of:

```powershell
[System.IO.Ports.SerialPort]::GetPortNames()
Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'COM\d+' } | Select-Object Name, DeviceID
& .\.venv\Scripts\pio.exe device list
```

Record the actual port. `COM5` in this document is only an example. If no port appears, install the correct CP210x or CH340/CH341 driver and check the cable and board.

## 6. Build and upload the hardware firmware

Run from the `firmware/` directory. The `.venv` PlatformIO executable is used in this workspace; a normal `pio` on `PATH` is equivalent.

```powershell
& ..\.venv\Scripts\pio.exe run -e esp32dev
& ..\.venv\Scripts\pio.exe run -e esp32dev -t upload --upload-port COM5
```

- Use `esp32dev` for the genuine glove. **Never flash `esp32dev_sim` for the demonstration.**
- The simulation build emits `"data_source":"simulated"` in every sensor packet and is rejected by genuine-mode ML ingestion.
- The hardware build does not emit `data_source`.
- Close any serial monitor or ML process before uploading or opening the port. Only one process may own the COM port.

Offline binaries and exact flash offsets are documented in `firmware/OFFLINE_DEPLOYMENT.md`.

## 7. Verify the serial stream

```powershell
& ..\.venv\Scripts\pio.exe device monitor --port COM5 --baud 115200
```

Expected startup status:

```json
{"status":"SignBridge firmware started"}
```

Expected hardware sensor packet (one compact JSON object per line):

```json
{"protocol_version":"1.0","timestamp_ms":1200,"sequence":0,"flex_adc":[1200,1350,1400,1500,1600],"mpu6050_raw":[120,-50,16300,10,-20,5]}
```

The simulation build additionally emits:

```json
{"status":"[SIMULATION MODE] synthetic sensor data"}
```

and every simulated sensor packet ends with:

```json
"data_source":"simulated"
```

The target is 50 Hz with a 20 ms sampling interval. Sequence increases only when a packet is emitted. A sequence gap identifies a missing emitted packet. Timestamp gaps and the effective sampling rate identify missed acquisitions. This distinction is intentional.

## 8. Individual flex-sensor checks

1. Open the serial monitor and confirm valid packets arrive at approximately 50 Hz.
2. Leave the glove open and record each of the five values.
3. Flex only the thumb, then release. Confirm the first `flex_adc` value changes and the other four remain substantially stable.
4. Repeat for index, middle, ring and little in that order.
5. Confirm the channel order is thumb, index, middle, ring, little.
6. Confirm values move smoothly and return near the open reading after release.
7. If a channel does not change, check that sensor's divider, connector, GPIO solder joint and the pin mapping in `config.h`.
8. If a channel is pinned at 0 or 4095, treat it as an electrical/divider problem. Do not mask it in firmware or software.

## 9. MPU6050 checks

1. Place the glove still on a flat surface.
2. Confirm the accelerometer channels are stable and one axis is near `+16384` or `-16384` while the other two are near zero, depending on orientation.
3. Confirm the gyroscope channels are near zero while stationary.
4. Rotate and tilt the board. Confirm accelerometer and gyroscope values change and are not frozen.
5. Move the board and return it to rest. Confirm values settle without a persistent offset that indicates a stale packet.
6. Values are signed 16-bit raw counts. The configured ranges are ±2 g and ±250 degrees/second, so the firmware does not perform SI conversion.
7. If the MPU6050 is not detected, verify 3.3 V, GND, SDA on GPIO 21, SCL on GPIO 22, AD0 to GND and the `0x68` address. Check that the breakout has pull-ups.

## 10. ADC saturation checks

- With the glove in its normal open, half-bent and fully bent positions, no flex channel should sit at `4095`.
- A value of `0` or `4095` on a moving sensor indicates a rail, a wrong divider, a short or an unsafe input voltage.
- `ADC_11db` is only a configuration. Measure the divider node with a multimeter and verify the voltage remains within the ESP32 ADC's actual usable range.
- Adjust `R_fixed` or the sensor excitation rather than changing the agreed 12-bit 0–4095 protocol.

## 11. Runtime failure and recovery behavior

- At startup the firmware verifies `WHO_AM_I`, wakes the MPU6050 and verifies the ±2 g / ±250 dps configuration.
- If initialization fails, the firmware emits `{"status":"sensors_not_ready"}` and retries every 5 seconds.
- After five consecutive failed sample reads, the firmware marks sensors unavailable, emits `{"status":"sensors_not_ready"}`, resets the I2C bus and attempts reinitialization.
- Repeated initialization is supported by the installed Arduino core. The firmware calls `Wire.end()`, pulses SCL to release a stuck bus, then calls `Wire.begin()` again before verifying the device.
- No stale, zero-filled or fabricated replacement measurements are emitted while sensors are unavailable.
- I2C transactions use a bounded 10 ms timeout so a disconnected MPU6050 cannot block the firmware indefinitely.
- A successful read resets the consecutive-failure counter and normal streaming resumes.
- A persistent `sensors_not_ready` stream means the recovery attempts are failing. Check power, ground, SDA/SCL, address, pull-ups and connector continuity.

## 12. Reboot and reconnect checks

1. Press the ESP32 `EN`/reset button.
2. Confirm the startup status appears again.
3. Confirm `sequence` restarts at `0` and `timestamp_ms` restarts from the device uptime.
4. Confirm the ML side treats the sequence reset as a new session rather than a corrupted stream.
5. Close the serial monitor, then run ML diagnostics. Never run both at once.
6. Unplug and reconnect USB. Confirm the COM port returns and a new stream starts after reset.

## 13. ML diagnostics command

Close the firmware serial monitor first. The serial port must have only one owner.

```powershell
python -m ml.diagnostics --source serial --protocol firmware_v1_raw --port COM5 --duration-s 5 --guided-movement
```

Replace `COM5` with the actual detected port. During the guided check, open and close all five fingers repeatedly when prompted. Save the JSON report and confirm:

- `overall_status` is `PASS` or the reason for `WARN`/`FAIL` is understood.
- `valid_packets` is non-zero and `packet_errors` is low.
- `actual_hz` is near 50.
- `baud_utilization_pct` is at or below 80%.
- No flex channel is reported as stuck or saturated during guided movement.
- Accelerometer mean norm is near 9.81 m/s² at rest.

## 14. Physical validation checklist

Record the actual result and the tester's initials for every item.

- [ ] Member 1 has reviewed and approved the final schematic and pin mapping.
- [ ] Continuity checked for every flex divider, MPU6050 connection and ground.
- [ ] No short between 3.3 V and GND.
- [ ] Divider-node voltages measured and within the ESP32 ADC safe range in all positions.
- [ ] MPU6050 powered from the correct voltage and detected at address `0x68`.
- [ ] Hardware firmware built with `esp32dev` and uploaded to the correct COM port.
- [ ] Hardware binary is clearly labeled and is not the simulation binary.
- [ ] Startup status appears and no `[SIMULATION MODE]` frame appears.
- [ ] Sensor packets contain no `data_source` field.
- [ ] All five flex channels respond individually in the agreed order.
- [ ] No flex channel is stuck at 0 or 4095 during normal movement.
- [ ] MPU6050 rest values are stable and approximately 1 g on one axis.
- [ ] MPU6050 values change on movement and settle at rest.
- [ ] Stream runs near 50 Hz with a 20 ms interval.
- [ ] Sequence and timestamp progression match the documented meaning of gaps.
- [ ] Reboot resets sequence and timestamp and streaming resumes.
- [ ] USB unplug/reconnect recovers the COM port and stream.
- [ ] Serial monitor is closed before ML diagnostics starts.
- [ ] ML diagnostics guided-movement report passes with no stuck or saturated channels.
- [ ] UART utilization is at or below 80%.
- [ ] Physical results are dated and attached to the team handover.

Physical verification remains pending until this checklist is completed on the assembled glove. Software compilation and simulator tests are not evidence that real sensors work.
