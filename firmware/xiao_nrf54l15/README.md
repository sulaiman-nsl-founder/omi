# Omi Firmware for Seeed Studio XIAO nRF54L15 Sense (Phase 0)

Standalone Zephyr / nRF Connect SDK (`v3.2.1`) firmware targeting `xiao_nrf54l15/nrf54l15/cpuapp`. It captures 16 kHz mono PCM audio from the onboard PDM microphone (`pdm20` powered via `pdm_imu_pwr`), encodes 20 ms frames (`320` samples) using Opus 1.2.1 (`OPUS_APPLICATION_RESTRICTED_LOWDELAY`, 32 kbps VBR), and streams them over the standard Omi BLE Audio GATT Service (`opusFS320`, Codec ID `21`).

## Build Model

This firmware is built in GitHub Actions (`.github/workflows/build-firmware.yml`) using `ghcr.io/nrfconnect/sdk-nrf-toolchain:v3.2.1`, producing `omi-xiao-nrf54l15.hex`.

## Flashing with pyOCD (Windows)

Use the workspace Python virtual environment's `pyocd.exe` (`E:\note-taker-tools\.venv\Scripts\pyocd.exe`).

1. **Connect the XIAO nRF54L15 Sense** via USB-C (onboard CMSIS-DAP / SWD probe).
2. **Verify the debug probe is detected**:
   ```powershell
   E:\note-taker-tools\.venv\Scripts\pyocd.exe list
   ```
3. **Confirm built-in `nrf54l` target support** (`pyocd 0.47.0` includes `nrf54l (Nordic Semiconductor NRF54L15)` as a **built-in** target, so no separate CMSIS pack install is required):
   ```powershell
   E:\note-taker-tools\.venv\Scripts\pyocd.exe list --targets | findstr -i nrf54l
   ```
   *(If you ever want optional CMSIS packs, run `E:\note-taker-tools\.venv\Scripts\pyocd.exe pack update` followed by `E:\note-taker-tools\.venv\Scripts\pyocd.exe pack find nrf54l` to look up exact pack IDs.)*
4. **Flash the compiled `.hex` image**:
   ```powershell
   E:\note-taker-tools\.venv\Scripts\pyocd.exe flash -t nrf54l path\to\omi-xiao-nrf54l15.hex
   ```
5. **Reset the board** (if not automatically reset after flashing):
   ```powershell
   E:\note-taker-tools\.venv\Scripts\pyocd.exe reset -t nrf54l
   ```

## Pairing with the Omi Android App

1. Power on or reset the XIAO nRF54L15 Sense. Confirm the status LED (`led0`) is doing a slow blink (advertising).
2. Enable **Bluetooth** and **Location** permissions on your Android phone and open the official **Omi** app.
3. Navigate to **Connect Device / Pair Omi**.
4. Select **`Omi XIAO`** from the discovered BLE devices list.
5. Once connected, the Omi app reads the Audio Codec characteristic (`19B10002-E8F2-537E-4F6C-D104768A1214` -> `21` / `opusFS320`), Device Information Service (`0x180A`), and subscribes to Audio Data notifications (`19B10001-E8F2-537E-4F6C-D104768A1214`).
6. Speak near the XIAO Sense PDM microphone and confirm live transcription appears in the app.

## Status LED Legend (`led0`)

| LED Pattern | State | Description |
|---|---|---|
| **Slow blink** (100 ms ON, 900 ms OFF) | Advertising | BLE advertising active, waiting for Omi app connection |
| **Solid ON** | Connected Idle | Connected to host, Audio Data CCC notifications not yet subscribed |
| **Fast pulse** (50 ms ON, 200 ms OFF) | Streaming | Connected, subscribed, and actively streaming Opus audio frames |
