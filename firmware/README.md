# SignBridge ESP32 Firmware

The firmware emits raw-first protocol v1.0 JSONL over USB serial at 115200 baud. It samples five flex ADC channels and the MPU6050 at 50 Hz. Flex counts remain 12-bit raw ADC values; the IMU is configured for +/-2g and +/-250 dps and is emitted as signed raw counts.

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

The flex inputs use 12-bit resolution and global `ADC_11db` attenuation. GPIO assignments and the flex voltage-divider design still require confirmation against the assembled glove. `ADC_11db` is the configured attenuation; actual ADC voltage limits and linearity depend on the ESP32 variant and analog front end.

The MPU6050 is expected at I2C address `0x68`. Startup verifies `WHO_AM_I`, wakes the device, sets both range registers to `0x00`, and verifies those settings. Failed initialization produces `sensors_not_ready` and retries every five seconds. Failed per-sample I2C reads are dropped without advancing the packet sequence.

## Build and simulation

From this directory, build for physical sensors with `pio run`. Build the compile-time synthetic sensor variant with `pio run -e esp32dev_sim`. The latter only verifies compilation; when uploaded, it emits a `[SIMULATION MODE]` status frame and synthetic values, and does not verify physical sensors.

The host JSONL simulator is `python ../simulator/sensor_stream.py --count 10`. It writes a simulation warning to stderr and protocol status/data frames to stdout. Validate its packet generator with `python -m unittest discover -s ../simulator -p "test_*.py"`.

Compilation and host-side simulated stream checks are not physical firmware validation. Physical verification still requires the ESP32, MPU6050, flex sensors, wiring, and serial diagnostics.