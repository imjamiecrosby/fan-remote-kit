# Fan remote bridge (RF ceiling fans → Home Assistant over Thread)

A Seeed XIAO ESP32-C6 plus a CC1101 sub-GHz radio pretends to be the RF remotes
for the owner's ceiling fans. ESPHome firmware, Home Assistant over Thread.
`README.md` is the short overview and `docs/setup-guide.md` the owner's step-by-step guide; this file is for you.

This kit was built and proven on Hunter fans (remote FCC ID IN2TX45, 433.92 MHz,
fixed codes). **Other brands use other signals.** The firmware ships
with Hunter protocol numbers as a worked example, so **it can't hear a non-Hunter
remote until it's trained on one of them** (setup guide step 5). Training gives the
firmware the protocol shape. After that, "Learn Remotes" picks up every other
remote that uses the same protocol, with no more training.

## Files

| File | What it is |
|---|---|
| `firmware/bridge.yaml` | the one firmware: Capture Raw (train), Learn Remotes, Test Code / Send Test Code, per-fan entities |
| `firmware/secrets.example.yaml` | `thread_tlv`, `api_key` |
| `tools/analyze.py` | `frames()` parses ESPHome raw logs, `analyze()` infers protocol numbers, `decode_frames()` mirrors the firmware decoder, `to_raw()` mirrors the firmware sender |
| `tools/test_analyze.py` | proves the tool on synthetic Hunter-shaped and EV1527-shaped captures with stray frames mixed in, plus send→receive round trips |
| `tools/check_secrets.py` | pre-commit guard (`--install`): blocks keys, Thread datasets, passwords, IPv6 addresses, emails and the git-ignored `.secrets-check-words`. Keep it passing; this repo is public |
| `docs/setup-guide.md` | the owner's full walk-through; `README.md` is the short overview |

## Protocol model

Fixed-code PWM, which covers most fan remotes:

```
[preamble: preamble_pulses × (preamble_high, -preamble_low), the last low
 replaced by -sync_low] [bit_count × bit] [trailer_high, optional]
bit 0 = (zero_high, -zero_low)   bit 1 = (one_high, -one_low)
```

`preamble_pulses` counts the highs before the sync gap, including the one
right before it (1 = no preamble, just a sync pulse). Matching is ±35 %.
These are `substitutions:` in `bridge.yaml`, used by both the `on_raw` decoder
lambda and the `send_code` script.

**Invariant:** `decode_frames()` in `analyze.py` is a line-for-line port of the
`on_raw` lambda, and `to_raw()` of `send_code`. Change one, change the other,
then run `python3 tools/test_analyze.py`.

## Training (do this first with the owner)

1. Owner turns on **Capture Raw** (auto-off 5 min). The `on_raw` lambda then
   logs every frame of 16+ pulses as `Received Raw: …` lines, which is
   ESPHome's own raw-dump format.
2. Owner presses one button 4–5 times near the bridge and saves the
   Device Builder log as a text file.
3. `python3 tools/analyze.py capture.txt` picks the most common frame shape
   (stray gadgets on the same band are common and get ignored), prints the
   substitutions, and decodes the capture with them. The same code repeated
   means it worked. `--check` decodes with the numbers already in `bridge.yaml`.
4. Paste the numbers into `bridge.yaml`, then install wirelessly.

When it fails:
- **"No frame has a sync gap"**: the remote's sync gap is longer than
  `rx_idle`, so the receiver splits frames there. Raise `rx_idle` above the
  longest gap (try 15–20 ms), install, capture again. Glued-together repeats
  are fine: both decoders handle several frames in one raw list.
- **"Not PWM"**: Manchester or another encoding. Write a decoder for it in the
  `on_raw` lambda and in `decode_frames()`, plus an encoder in `send_code` and
  `to_raw()`, keeping the same filters (sync, preamble, exact bit count).
  Test it against the owner's capture before installing.
- **Codes change on every press of the same button**: a rolling code. Replay
  won't work; tell the owner plainly.
- **Ambiguous last pulse**: if the frame ends in a lone short high that matches
  a bit's high, `analyze.py` counts it as the last bit (bit_count +1,
  `trailer_high: 0`). Sending works either way, but a known trailer
  (`trailer_high` set, bit_count one less) gives cleaner codes.
- **Nothing at all in the logs**: wrong frequency or a module for the wrong
  band. Check the remote's FCC ID on fccid.io.

## Adding fans

Copy every `fan1` block in `bridge.yaml` (the substitutions, the branch in the
`on_raw` lambda, the 4 globals, the interval, the output, the light, the
buttons) and rename `fan1` → `fanN`. Each fan needs its own globals and its own
branch.

- The light's RF command is a **toggle**, and the state is **assumed** (the fan
  can't report back). The template output only sends when the requested state
  differs from `fanN_light_on`, so HA "turn on" when it's already on sends
  nothing. The receiver branch flips the state when the real remote's light
  code is heard: short press = toggle, held over 1.2 s = a dimming hold (no
  change). Check how the owner's remote dims before trusting that rule.
- One bridge usually reaches several rooms. Range-test with Send Test Code
  before suggesting more hardware.

## Flashing and Home Assistant

- **USB-flash exactly once.** Later installs go wirelessly (Device Builder →
  Install → Wirelessly). Re-flashing by USB can leave a duplicate SRP
  registration on the Thread network ("Duplicated"), and HA stops discovering
  the device. If that happens: rename the device, install once more, then add
  it to HA by its Thread IPv6 address.
- **Never change the `api_key` secret's value.** HA pairs with that key.
- Validate before installing: `esphome config firmware/bridge.yaml` (needs a
  `secrets.yaml` beside it; dummy values are fine for validation).
- If the owner has the ha-mcp server, you can read and write the Device
  Builder without a browser. ESPHome 2026.10+ serves an MCP endpoint: call
  `ha_manage_app` with the ESPHome app's slug (find it with `ha_get_app`),
  `POST /api/mcp`, and tools `get_config`, `update_config` (needs the file's
  exact current text as `expected`), `validate_config`, `install`, `get_job`.
  Ask the owner before every install: a bad flash means USB recovery.
- Keep any `wifi:` block out unless the owner has no Thread. The design
  assumes Thread.

## Hardware notes

- XIAO ESP32-C6: ESPHome board `esp32-c6-devkitm-1`, variant `esp32c6`, ESP-IDF.
- GPIO3 and GPIO14 are the XIAO's own antenna switch for Thread. Both held LOW =
  onboard ceramic antenna. Leave them.
- GPIO9 is the XIAO's BOOT button, mapped to toggle fan1's light.
- After any wiring change, the cc1101 component logs a chip ID at boot.
  `0x0000` means the wiring is wrong (mirrored header rows are the usual cause).
  A working module reads a non-zero ID (`0x0014` on the one this was built with).
