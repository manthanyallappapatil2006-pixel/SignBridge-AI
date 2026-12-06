# Offline Hardware Deployment Preparation

This document records the tested build environment and the local backup required to compile and upload the ESP32 firmware without internet access. Physical upload and sensor validation remain pending until the glove hardware is available.

## 1. Exact tested versions

| Component | Version |
| --- | --- |
| PlatformIO Core | 6.2.0 |
| Platform | espressif32 9.0.0 (pinned in `platformio.ini`) |
| Arduino framework package | framework-arduinoespressif32 4.40000.0 |
| Arduino core | 4.0.0 |
| Framework libraries | framework-arduinoespressif32-esp32-libs 4.0.0 |
| Xtensa toolchain | toolchain-xtensa-esp-elf 15.2.0+20251204 |
| RISC-V toolchain (platform dependency) | toolchain-riscv32-esp 15.2.0+20251204 |
| SCons | tool-scons 4.41101.0 |
| esptool | tool-esptool 2.50400.0 (esptool 5.4.0) |

The platform version is pinned in `firmware/platformio.ini`. The framework version is fixed by that platform release and is recorded above.

## 2. Local toolchain cache

The working PlatformIO cache is:

```text
C:\Users\DELL\.platformio
```

The separate local backup is:

```text
C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup
```

Backup contents:

```text
hardware/        labeled genuine-glove firmware, bootloader, partitions, boot_app0
simulation/      labeled simulation-only firmware and support images
toolchain/       offline copy of the platform, framework, esptool and compilers
python-venv/     offline copy of the PlatformIO Core virtual environment
manifest.json    versions, flash offsets and SHA-256 hashes
README.txt       flashing warning and quick commands
```

Nothing in that backup is committed to GitHub. The repository's `firmware/.gitignore` excludes `.pio/`.

## 3. Build commands

From `firmware/`:

```powershell
& ..\.venv\Scripts\pio.exe run -e esp32dev
& ..\.venv\Scripts\pio.exe run -e esp32dev_sim
```

The hardware environment must be used for the genuine glove. The simulation environment exists only for compile-time synthetic testing.

If the repository `.venv` is unavailable, use the backup:

```powershell
$env:PLATFORMIO_CORE_DIR = 'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\toolchain'
& 'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\python-venv\Scripts\pio.exe' run -e esp32dev
& 'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\python-venv\Scripts\pio.exe' run -e esp32dev_sim
```

`PLATFORMIO_CORE_DIR` points PlatformIO at the backed-up platform and packages. This backup build path was tested successfully with network access blocked.

## 4. Upload commands

```powershell
& ..\.venv\Scripts\pio.exe run -e esp32dev -t upload --upload-port COM5
```

Replace `COM5` with the detected port. PlatformIO selects the correct bootloader, partition table, boot_app0 and application offsets automatically. If the board or cable is unreliable at 460800 baud, retry with `--upload-speed 115200`.

Never run:

```powershell
& ..\.venv\Scripts\pio.exe run -e esp32dev_sim -t upload --upload-port COM5
```

for the genuine demonstration. The simulation binary emits `"data_source":"simulated"` on every packet and genuine-mode ML ingestion rejects it.

## 5. Prepared binaries

| Label | File | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| HARDWARE - GENUINE GLOVE | `hardware/firmware-hardware-esp32dev.bin` | 324016 | `394fa3d36b8215c4556f5da48c81017a7daf0f89a188b5a4ac715f72d20972ce` |
| HARDWARE bootloader | `hardware/bootloader-esp32dev.bin` | 23584 | `5ec0756f2ef2b3c921799e02d9df74613eb7a3ae37b4c7f668c13390e41433c1` |
| HARDWARE partitions | `hardware/partitions-esp32dev.bin` | 3072 | `148b959cbff1c38aa8e1d5c0ba9d612c54997b945e56a63f41223eef650653a1` |
| HARDWARE boot_app0 | `hardware/boot_app0.bin` | 8192 | `f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0` |
| SIMULATION ONLY | `simulation/firmware-simulation-esp32dev_sim.bin` | 296176 | `48902202e5e0bde00ab6e6dfab077d4ffcd7a04a9aaaffb5a9332ea30faba344` |
| SIMULATION bootloader | `simulation/bootloader-esp32dev_sim.bin` | 23584 | `5ec0756f2ef2b3c921799e02d9df74613eb7a3ae37b4c7f668c13390e41433c1` |
| SIMULATION partitions | `simulation/partitions-esp32dev_sim.bin` | 3072 | `148b959cbff1c38aa8e1d5c0ba9d612c54997b945e56a63f41223eef650653a1` |
| SIMULATION boot_app0 | `simulation/boot_app0.bin` | 8192 | `f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0` |

The hardware image does not contain the string `data_source`. The simulation image does contain it.

## 6. Manual flash fallback

Use PlatformIO upload first. If a manual flash is required, the standard ESP32 4 MB layout is:

| Offset | File |
| ---: | --- |
| `0x1000` | `bootloader-esp32dev.bin` |
| `0x8000` | `partitions-esp32dev.bin` |
| `0xe000` | `boot_app0.bin` |
| `0x10000` | `firmware-hardware-esp32dev.bin` |

Example with the backed-up esptool:

```powershell
& 'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\toolchain\packages\tool-esptool\esptool.exe' `
  --chip esp32 --port COM5 --baud 460800 write_flash -z `
  0x1000  'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\hardware\bootloader-esp32dev.bin' `
  0x8000  'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\hardware\partitions-esp32dev.bin' `
  0xe000  'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\hardware\boot_app0.bin' `
  0x10000 'C:\Users\DELL\Documents\spectrum-bidar\signbridge-offline-backup\hardware\firmware-hardware-esp32dev.bin'
```

Hold the ESP32 `BOOT` button if the board does not enter the bootloader automatically. Do not use the simulation files.

## 7. USB serial drivers

The required driver depends on the USB-to-UART bridge on the actual board:

- Silicon Labs CP210x for CP2102/CP2104 boards.
- WCH CH340/CH341 for CH340 boards.

Identify the bridge from the board silkscreen and Windows Device Manager before installing anything. Install the matching vendor driver once while internet is available, or keep the installer in the local backup. Drivers are intentionally not committed to this repository because the board model is not final. A board with native USB rather than a UART bridge needs the matching framework configuration and is not part of the current `esp32dev` target.

## 8. Offline verification performed

The following checks were completed on 2026-12-06:

- `esp32dev` compiled successfully.
- `esp32dev_sim` compiled successfully.
- Both environments were cleaned and rebuilt with `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY` pointed at a closed local port; both succeeded.
- A second clean rebuild used only the backed-up PlatformIO cache via `PLATFORMIO_CORE_DIR` and the backed-up virtual environment; both succeeded with the network blocked.
- The hardware image does not contain the `data_source` marker.
- The simulation image contains the marker.

No upload to a physical ESP32 has been performed. The final upload, boot, sensor and glove checks remain in `firmware/HARDWARE_INTEGRATION.md`.
