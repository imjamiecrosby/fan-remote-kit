"""Train the bridge on one remote: raw capture log in, protocol settings out.

    python3 tools/analyze.py my_capture.txt
    python3 tools/analyze.py my_capture.txt --check     # also decode with the settings already in firmware/bridge.yaml

Feed it the log from the bridge with "Capture Raw" switched on while you
pressed ONE button on ONE remote a few times. Logs from ESPHome's own
`dump: raw` work too. It works out the shape of the remote's frames:

    [preamble: N short high/low pairs] [sync: one long low] [bits] [trailer]

and prints a `substitutions:` block to paste into firmware/bridge.yaml, plus
the codes it decoded with those numbers. Other 433 MHz gadgets that were
talking at the same time are ignored: only the most common frame shape counts.

It only understands fixed-code remotes that send each bit as a high pulse and
a low gap of two different lengths (PWM, the most common kind for fans). If it
says "not PWM", the remote uses something else (Manchester, rolling codes) and
the decoder in bridge.yaml needs changing by hand.

The decoder here (`decode_frames`) is a line-for-line copy of the lambda in
bridge.yaml, so what decodes here decodes on the device.
"""
import collections
import re
import statistics
import sys

TOL = 0.35  # +/-35 %, same as the firmware


def frames(path):
    """Raw timing lists from 'Received Raw:' log lines, continuation lines included."""
    out, cur = [], None
    for line in open(path, errors="replace").read().splitlines():
        if "]:" not in line:
            continue
        body = line.split("]:", 1)[1]
        if "Received Raw:" in body:
            cur = []
            out.append(cur)
            body = body.split("Received Raw:", 1)[1]
        elif cur is None or not body.startswith("   "):
            cur = None  # some other log line: the frame is over
            continue
        cur += [int(v) for v in re.findall(r"-?\d+", body)]
    return [f for f in out if len(f) >= 16]


def near(v, want):
    return want > 0 and want * (1 - TOL) < v < want * (1 + TOL)


def decode_frames(x, p):
    """Every code in one raw frame list, using protocol settings p. Mirrors bridge.yaml."""
    codes, s = [], 0
    while s < len(x):
        if not (x[s] < 0 and near(-x[s], p["sync_low"])):
            s += 1
            continue
        # Preamble: short highs (and lows between them) right before the sync.
        pre = 0
        if s >= 1 and near(x[s - 1], p["preamble_high"]):
            pre = 1
            j = s - 2
            while j >= 1 and near(-x[j], p["preamble_low"]) and near(x[j - 1], p["preamble_high"]):
                pre += 1
                j -= 2
        if pre < p["preamble_pulses"] * 2 // 3:
            s += 1
            continue
        bits, i, ok = "", s + 1, True
        while len(bits) < p["bit_count"]:
            if i + 1 < len(x):
                h, l = x[i], -x[i + 1]
                if near(h, p["zero_high"]) and near(l, p["zero_low"]):
                    bits += "0"
                elif near(h, p["one_high"]) and near(l, p["one_low"]):
                    bits += "1"
                else:
                    ok = False
                    break
                i += 2
            elif i < len(x) and p["trailer_high"] == 0 and len(bits) == p["bit_count"] - 1:
                # Last bit of the last frame: its low gap is swallowed by the idle timeout.
                if near(x[i], p["zero_high"]):
                    bits += "0"
                elif near(x[i], p["one_high"]):
                    bits += "1"
                else:
                    ok = False
                    break
                i += 1
            else:
                ok = False
                break
        if ok and p["trailer_high"] > 0:
            ok = i < len(x) and near(x[i], p["trailer_high"])
        if ok:
            codes.append(bits)
            s = i
        else:
            s += 1
    return codes


def to_raw(bits, p):
    """The frame the bridge sends for a code. Mirrors the send_code script in bridge.yaml."""
    f = []
    n = max(p["preamble_pulses"], 1)
    for k in range(n):
        f += [p["preamble_high"], -(p["preamble_low"] if k < n - 1 else p["sync_low"])]
    for b in bits:
        f += [p["one_high"], -p["one_low"]] if b == "1" else [p["zero_high"], -p["zero_low"]]
    if p["trailer_high"] > 0:
        f.append(p["trailer_high"])
    return f


def split2(values):
    """Split durations into a short and a long group at the biggest jump."""
    v = sorted(values)
    gaps = [(v[k + 1] / max(v[k], 1), k) for k in range(len(v) - 1)]
    ratio, k = max(gaps)
    return v[: k + 1], v[k + 1:], ratio


def analyze(fs):
    med_all = statistics.median(abs(v) for f in fs for v in f)
    shapes, n_with_sync = [], 0
    for f in fs:
        lows = [k for k, v in enumerate(f) if v < 0]
        if not lows:
            continue
        longest = -min(f[k] for k in lows)
        if longest < 4 * med_all:
            continue
        n_with_sync += 1
        # Every low close to the longest one is a sync (repeats can arrive glued
        # together in one raw frame). Each sync starts a segment.
        syncs = [k for k in lows if near(-f[k], longest)]
        for s in syncs:
            pairs, i = [], s + 1
            while i + 1 < len(f) and -f[i + 1] < 4 * med_all:
                pairs.append((f[i], -f[i + 1]))
                i += 2
            # A lone high at the end is a trailer or the last bit, unless it's
            # the high that belongs to the next sync.
            tail = None
            if i == len(f) - 1 or (i + 1 < len(f) and not near(-f[i + 1], longest)):
                tail = f[i]
            # Preamble run before the sync.
            pre_h, pre_l = [], []
            if s >= 1:
                pre_h.append(f[s - 1])
                j = s - 2
                while j >= 1 and near(-f[j], f[s - 1]) and near(f[j - 1], f[s - 1]):
                    pre_l.append(-f[j])
                    pre_h.append(f[j - 1])
                    j -= 2
            shapes.append(dict(sync=-f[s], pairs=pairs, tail=tail, pre_h=pre_h, pre_l=pre_l))
    if not shapes:
        sys.exit("No frame has a sync gap (one low much longer than the rest).\n"
                 "Try a bigger `rx_idle` in bridge.yaml so the gap stays inside one frame, then capture again.")

    # The remote's frames all have the same length; stray gadgets don't match it.
    lengths = collections.Counter(len(sh["pairs"]) for sh in shapes)
    n_pairs, n = lengths.most_common(1)[0]
    main = [sh for sh in shapes if len(sh["pairs"]) == n_pairs]
    if n < 3:
        print(f"Warning: only {n} frames share a shape. Press the button a few more times and capture again.\n")

    highs = [h for sh in main for h, _ in sh["pairs"]]
    lows = [l for sh in main for _, l in sh["pairs"]]
    sh_hi, lo_hi, r1 = split2(highs)
    sh_lo, lo_lo, r2 = split2(lows)
    if r1 < 1.4 or r2 < 1.4:
        sys.exit("Not PWM: the bit pulses don't fall into a short and a long length.\n"
                 "This remote needs a hand-written decoder (see CLAUDE.md).")
    t_hi, t_lo = (max(sh_hi) + min(lo_hi)) / 2, (max(sh_lo) + min(lo_lo)) / 2
    zero = [(h, l) for sh in main for h, l in sh["pairs"] if h < t_hi and l > t_lo]
    one = [(h, l) for sh in main for h, l in sh["pairs"] if h > t_hi and l < t_lo]
    odd = len(highs) - len(zero) - len(one)
    if odd > len(highs) * 0.05:
        sys.exit("Not PWM: many bits have both pulses short or both long.\n"
                 "This remote needs a hand-written decoder (see CLAUDE.md).")

    # The frame ends in one lone high pulse. If it matches neither bit's high it's
    # a trailer. If it does, it's ambiguous (trailer, or the last bit with its low
    # gap swallowed by the idle timeout); count it as the last bit. Both replay fine.
    tails = [sh["tail"] for sh in main if sh["tail"] is not None]
    trailer, ambiguous = 0, False
    if tails:
        med_t = statistics.median(tails)
        z_h, o_h = statistics.median(h for h, _ in zero), statistics.median(h for h, _ in one)
        if not near(med_t, z_h) and not near(med_t, o_h):
            trailer = round(med_t)
        else:
            ambiguous = True
    bit_count = n_pairs + (1 if trailer == 0 and tails else 0)

    r = lambda xs: int(round(statistics.median(xs)))
    # preamble_pulses counts the highs before the sync, including the one right
    # before it (which every remote has: a low can't start a frame). 1 = no preamble.
    pre_counts = [len(sh["pre_h"]) for sh in main]
    pre_l = [v for sh in main for v in sh["pre_l"]]
    p = dict(
        preamble_pulses=max(pre_counts),
        preamble_high=r([v for sh in main for v in sh["pre_h"]]),
        preamble_low=r(pre_l) if pre_l else 0,
        sync_low=r([sh["sync"] for sh in main]),
        bit_count=bit_count,
        zero_high=r([h for h, _ in zero]), zero_low=r([l for _, l in zero]),
        one_high=r([h for h, _ in one]), one_low=r([l for _, l in one]),
        trailer_high=trailer,
    )
    return p, len(main), len(shapes) - len(main), len(fs) - n_with_sync, ambiguous


YAML_KEYS = ["preamble_pulses", "preamble_high", "preamble_low", "sync_low", "bit_count",
             "zero_high", "zero_low", "one_high", "one_low", "trailer_high"]


def from_yaml(path):
    text = open(path).read()
    return {k: int(re.search(rf'^\s+{k}:\s*"?(\d+)"?', text, re.M).group(1)) for k in YAML_KEYS}


def report(fs, p):
    counts = collections.Counter(c for f in fs for c in decode_frames(f, p))
    total = sum(counts.values())
    print(f"Decoded {total} frames:")
    for code, k in counts.most_common():
        print(f"  {k:3d} x  {code}")
    return counts


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    fs = [f for path in args for f in frames(path)]
    if not fs:
        sys.exit("No 'Received Raw:' lines found. Was Capture Raw on while you pressed the button?")
    if "--check" in sys.argv:
        import os
        yaml = os.path.join(os.path.dirname(__file__), "..", "firmware", "bridge.yaml")
        p = from_yaml(yaml)
        print("Using the settings in firmware/bridge.yaml")
        report(fs, p)
        sys.exit()
    p, n_main, n_other, n_nosync, ambiguous = analyze(fs)
    print(f"{len(fs)} frames: {n_main} from the remote, {n_other + n_nosync} other (ignored)\n")
    if ambiguous:
        print("Note: each frame ends in a short pulse that could be a trailer or the last bit.\n"
              "It's counted as the last bit (trailer_high 0). Sending works either way.\n")
    print("Paste these into the substitutions: block of firmware/bridge.yaml:\n")
    for k in YAML_KEYS:
        print(f'  {k}: "{p[k]}"')
    print()
    counts = report(fs, p)
    if counts and counts.most_common(1)[0][1] >= 3:
        print("\nLooks good: the same code came through several times. That's one button's code.")
    else:
        print("\nNo code repeated 3 times. Capture again, pressing one button 3-4 times.")
