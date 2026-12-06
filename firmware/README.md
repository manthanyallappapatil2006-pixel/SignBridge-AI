# SignBridge ESP32 Firmware

The firmware emits raw-first protocol v1.0 JSONL over USB serial at 115200 baud. It samples five flex ADC channels and the MPU6050 at 50 Hz. Flex counts remain 12-bit raw ADC values; the IMU is configured for ±2 g and ±250 degrees/second and is emitted as signed raw counts.

## Proposed ESP32 wiring defaults

| Signal | ESP32 pin |
| --- | ---: |
| Thumb flex | GPIO 32 |
| Index flex | GPIO 33 |
| Middle flex | GPIO 34 |
| Ring flex | GPIO 35 |
| Little flex | GPIO 36 |
| MPU6050 SDA | GPIO 21 |
| MPU6050 SCL | GPIO 22 |

All hardware configuration is centralized in `include/config.h`: pins, MPU6050 address, ADC resolution and attenuation, sensor ranges, sampling interval, serial baud rate, I2C clock and timeout, failure threshold and recovery interval. Final wiring and divider values still require confirmation against the assembled glove.

The flex inputs use 12-bit resolution and global `ADC_11db` attenuation. `ADC_11db` does not guarantee safe input voltage or linearity; the divider values and ESP32 ADC limits must be physically verified. Never apply more than 3.3 V to an ADC pin.

The MPU6050 is expected at I2C address `0x68`. Startup verifies `WHO_AM_I`, wakes the device, sets both range registers to `0x00`, and verifies those settings. I2C transactions use a bounded 10 ms timeout so a disconnected device cannot block indefinitely.

## Failure recovery

Startup failure emits `{"status":"sensors_not_ready"}` and retries every five seconds. After five consecutive failed sample reads, the firmware marks sensors unavailable, emits `sensors_not_ready`, resets the I2C bus, and attempts controlled reinitialization. A successful read resets the failure counter. While unavailable, no stale, zero-filled or fabricated measurements are transmitted.

Sequence increases only when a packet is emitted. A sequence gap identifies a missing emitted packet. Timestamp gaps and the effective sampling rate identify missed acquisitions. Timestamps use wrap-safe `uint32_t` arithmetic.

## Build and simulation

From this directory:

```powershell
& ..\.venv\Scripts\pio.exe run -e esp32dev
& ..\.venv\Scripts\pio.exe run -e esp32dev_sim
```

`esp32dev` is the genuine hardware build. `esp32dev_sim` is a compile-time synthetic variant that emits a `[SIMULATION MODE]` status frame and adds `"data_source":"simulated"` to every sensor packet. The hardware build does not include that field. Never flash the simulation build for the genuine demonstration.

The host JSONL simulator is `python ../simulator/sensor_stream.py --count 10`. It writes a simulation warning to stderr, a startup status frame, and compact simulated sensor frames with `"data_source":"simulated"` to stdout. Validate it with:

```powershell
& ..\.venv\Scripts\python.exe -m unittest discover -s ../simulator -p "test_*.py"
```

Compilation and host-side simulated stream checks are not physical firmware validation. Physical verification requires the ESP32, MPU6050, flex sensors, wiring and serial diagnostics.

See `HARDWARE_INTEGRATION.md` for wiring, upload, checks and troubleshooting, and `OFFLINE_DEPLOYMENT.md` for pinned versions, prepared binaries and offline build commands.
