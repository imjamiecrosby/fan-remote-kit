# Fan remote bridge

Control RF ceiling fans (the kind with a little handheld remote) from
[Home Assistant](https://www.home-assistant.io). A small ESP32 board and a
CC1101 radio module pretend to be your fans' remotes. It talks to Home
Assistant over **Thread**, so there's no Wi-Fi on it.

- **Sends** your remotes' buttons, so each fan gets a light and buttons in
  Home Assistant.
- **Listens** too: if someone uses the real remote, Home Assistant sees it, so
  the light's on/off state stays in sync.
- **Learns** new remotes: switch on Learn Remotes, press a button, and the
  code shows up in Home Assistant.
- **Ignores** the other 433 MHz gadgets around you (weather sensors,
  doorbells).

Built and proven on Hunter fans (remote FCC ID IN2TX45). For other brands,
you **train it on one remote first**. That takes about 10 minutes, and after
that it can learn every remote that uses the same kind of signal.

## What you need

- Seeed Studio **XIAO ESP32-C6**
- **CC1101 module** for your remote's frequency (the Ebyte E07-M1101D-SMA is a
  433 MHz one). Look up the FCC ID on your remote at [fccid.io](https://fccid.io).
- 8 female-female jumper wires, plus a USB-C cable and power brick
- Home Assistant with a **Thread border router** and the **ESPHome Device
  Builder** app (no Thread? Wi-Fi works too, see the guide)

## Setup

1. **Wire it.** CC1101 pin 1 is the square pad.

   | XIAO | GND | 3V3 | D0 | D3 | D8 | D10 | D9 | D1 |
   |---|---|---|---|---|---|---|---|---|
   | **CC1101** | 1 GND | 2 VCC | 3 GDO0 | 4 CSN | 5 SCK | 6 MOSI | 7 MISO | 8 GDO2 |

2. **Add secrets.** In the Device Builder, open Secrets and add `thread_tlv` and
   `api_key` (see [`firmware/secrets.example.yaml`](firmware/secrets.example.yaml)).
3. **Install once by USB.** Set a permanent `name:` in
   [`firmware/bridge.yaml`](firmware/bridge.yaml), create a device in the Device
   Builder with that file, and install it over USB. Every install after that
   goes **wirelessly**.
4. **Train it** (skip this for Hunter IN2TX45 remotes). Turn on **Capture Raw**,
   press one button a few times, save the logs, then run:
   ```
   python3 tools/analyze.py capture.txt
   ```
   Paste the numbers it prints into `bridge.yaml` and install wirelessly.
5. **Learn your remotes.** Turn on **Learn Remotes** and press each button on
   each remote. Codes appear in **Last Remote Code**. **Send Test Code** checks
   that the signal reaches each fan's room.
6. **Add your fans.** Paste the codes into the "Your fans" block of
   `bridge.yaml`, copy the block for each fan, and install wirelessly.

The full step-by-step, with troubleshooting, is in
[docs/setup-guide.md](docs/setup-guide.md).

## Files

| File | What it is |
|---|---|
| [`firmware/bridge.yaml`](firmware/bridge.yaml) | the ESPHome firmware: capture, learn, test, your fans |
| [`firmware/secrets.example.yaml`](firmware/secrets.example.yaml) | the two secrets it needs |
| [`tools/analyze.py`](tools/analyze.py) | training: capture log in, protocol settings out |
| [`tools/test_analyze.py`](tools/test_analyze.py) | tests for the training tool |
| [`tools/check_secrets.py`](tools/check_secrets.py) | pre-commit guard that blocks keys and personal details |
| [`docs/setup-guide.md`](docs/setup-guide.md) | the full walk-through |
| [`CLAUDE.md`](CLAUDE.md) | notes for [Claude Code](https://claude.com/claude-code), if you use it to help |

## Status

Working with Hunter fans on Thread. Training on other brands works on test
captures but hasn't been tried on real hardware yet. If you try it, please
open an issue with how it went.

## License

[MIT](LICENSE)
