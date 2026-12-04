# Setup guide

The full walk-through. The [README](../README.md) has the short version.

## What you need

| Part | Notes |
|---|---|
| Seeed Studio **XIAO ESP32-C6** | Has Thread built in |
| **CC1101 radio module** for your remote's frequency | The Ebyte E07-M1101D-SMA (blue, with antenna) is a 433 MHz one. **Check your frequency first** (step 1) |
| 8 female-female **Dupont jumper wires** | |
| USB-C cable and a USB power brick | |
| **Home Assistant** with a **Thread border router** | Home Assistant Connect ZBT-1 / SkyConnect, or similar. No Thread? See "No Thread?" below |
| The **ESPHome Device Builder** app in Home Assistant | Settings → Apps |

## Steps

### 1. Check your remote's frequency

Look on the back of the remote (or inside the battery cover) for an **FCC ID**.
Look it up on [fccid.io](https://fccid.io). It'll say the frequency.

- **433.92 MHz**: this kit works as-is.
- **303.9 / 315 / 350 MHz** (common on US fans): you need a CC1101 module made
  for that band, and you set `rf_frequency` in [`firmware/bridge.yaml`](../firmware/bridge.yaml). A
  433 MHz module will barely reach on 315.

### 2. Wire it

Pin 1 on the CC1101 is the **square** solder pad.

| XIAO pin | CC1101 pin | |
|---|---|---|
| GND | 1 | GND |
| 3V3 | 2 | VCC |
| D0 | 3 | GDO0 (send) |
| D3 | 4 | CSN |
| D8 | 5 | SCK |
| D10 | 6 | MOSI |
| D9 | 7 | MISO |
| D1 | 8 | GDO2 (receive) |

### 3. Secrets

In the ESPHome Device Builder, open **Secrets** (top-right menu) and add the
two lines from [`firmware/secrets.example.yaml`](../firmware/secrets.example.yaml): your Thread dataset and a new
API key. **Never change that key later**, or Home Assistant loses the device.

### 4. First install (by USB, once)

1. Open `firmware/bridge.yaml`. Change `name:` at the top to what you want it called
   **for good**, for example `living-room-fan-bridge`. Renaming it later is painful.
2. In the Device Builder: **+ New device** → skip → paste all of `bridge.yaml` → Save.
3. Plug the XIAO into the Home Assistant machine by USB (or use ESPHome Web
   from your computer) and **Install**.
4. Home Assistant should find it under Settings → Devices. If it doesn't, add
   the ESPHome integration by hand using the address in its "Thread IP
   Address" sensor or the Device Builder logs.

**From now on, only install wirelessly** (Install → Wirelessly). Installing
by USB again can make the device show up twice on the Thread network, and Home
Assistant stops finding it.

### 5. Train it on one remote (once)

This teaches the bridge what your fans' signal looks like.

1. In Home Assistant, open the bridge device and turn on **Capture Raw**.
2. In the Device Builder, open the bridge's **Logs** (wirelessly).
3. Stand near the bridge. Press **one button** on **one remote** 4–5 times,
   about 2 seconds apart.
4. Copy everything in the log window into a text file, `capture.txt`.
5. On your computer, in this folder, run:
   ```
   python3 tools/analyze.py capture.txt
   ```
   It prints a block of numbers and the code it decoded. Other 433 MHz gadgets
   in the log (weather stations, doorbells) are ignored automatically.
6. Paste those numbers over the matching lines in the "Protocol" block of
   `bridge.yaml` in the Device Builder. Save, then **Install → Wirelessly**.

If `analyze.py` says "Not PWM" or finds no sync gap, your remote uses an
unusual signal. Claude Code can usually sort that out from your capture file
(see [CLAUDE.md](../CLAUDE.md)).

### 6. Learn every remote

1. Turn on **Learn Remotes**. It turns itself off after 5 minutes.
2. Take one remote to the bridge. Press each button once, a couple of seconds
   apart. After each press the code shows up in **Last Remote Code**.
   Write each one down (or read them later from the sensor's history).
3. Repeat for every remote.

### 7. Test range

Each code you learn is also copied into **Test Code**. Go to that fan's room
and press **Send Test Code** on your phone. If the fan reacts, the bridge
reaches it. If not, that fan needs a second bridge closer to it.

### 8. Add your fans

In `bridge.yaml`, paste codes into the "Your fans" block (`fan1_light`,
`fan1_power`). For more fans, copy every block marked `fan1` and rename it
`fan2`, and so on. Install wirelessly. Each fan gets a light (with on/off state)
and buttons.

## No Thread?

Delete the `network:` and `openthread:` blocks in `bridge.yaml` and add a normal
`wifi:` block instead. Everything else works the same.

## Keeping your keys out of git

If you keep your own copy in git, run this once in the folder:

```
python3 tools/check_secrets.py --install
```

After that, every commit is checked first. A commit that contains an API key,
a Thread dataset, a Wi-Fi password, a home network address or an email gets
blocked. Put your own private words (your name, your street, your fan codes)
one per line in `.secrets-check-words`. Git ignores that file, so the list
stays on your machine. `secrets.yaml`, build output and capture files are
ignored too (see `.gitignore`).
