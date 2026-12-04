"""Checks for analyze.py. Run: python3 tools/test_analyze.py

Uses made-up captures (no real remote's codes) in two common shapes, with a
stray gadget's frames mixed in, written in ESPHome's log format.
"""
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
import analyze  # noqa: E402

HUNTER = dict(preamble_pulses=12, preamble_high=385, preamble_low=385, sync_low=4920, bit_count=65,
              zero_high=400, zero_low=760, one_high=790, one_low=370, trailer_high=410)
# EV1527-style: no preamble, 24 bits, sync before each repeat, repeats back to back
# (all repeats land in one raw frame), no trailer.
EV1527 = dict(preamble_pulses=1, preamble_high=350, preamble_low=0, sync_low=10850, bit_count=24,
              zero_high=350, zero_low=1050, one_high=1050, one_low=350, trailer_high=0)

# A neighbour's sensor: ~500/1000 us pulses, no sync gap. Shape copied from a real stray frame.
STRAY = [450, -3537, 344, -644, 344, -624, 258, -1811, 226, -1116, 859, -1055, 923, -1018,
         466, -515, 923, -542, 444, -993, 506, -473, 971, -990, 489, -471, 999, -972]


def jitter(v, rng):
    return int(v * rng.uniform(0.93, 1.07)) * (1 if v > 0 else 1)


def hunter_frame(bits, rng):
    f = []
    for _ in range(11):
        f += [385, -385]
    f += [385, -4920]
    for b in bits:
        f += [790, -370] if b == "1" else [400, -760]
    f += [410]
    return [jitter(v, rng) for v in f]


def ev1527_burst(bits, rng, repeats=5):
    # The receiver splits frames at the idle timeout; with rx_idle above the sync
    # gap, a burst arrives as: bits, sync, bits, sync, ... bits (last low lost).
    f = []
    for r in range(repeats):
        f += [350, -10850]
        for b in bits:
            f += [1050, -350] if b == "1" else [350, -1050]
    f = f[:-1]  # final low swallowed by idle
    return [jitter(v, rng) for v in f]


def write_log(frames_):
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "w") as out:
        for f in frames_:
            vals = [str(v) for v in f]
            out.write("[12:00:00][I][capture:001]: Received Raw: " + ", ".join(vals[:20]) + "\n")
            for k in range(20, len(vals), 20):
                out.write("[12:00:00][I][capture:001]:   " + ", ".join(vals[k:k + 20]) + "\n")
            out.write("[12:00:01][D][sensor:093]: unrelated log line\n")
    return path


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    return cond


def main():
    rng = random.Random(1)
    code65 = "".join(rng.choice("01") for _ in range(65))
    code24 = "".join(rng.choice("01") for _ in range(24))
    good = True

    # 1. Hunter shape, exact settings: every remote frame decodes, strays don't.
    hf = [hunter_frame(code65, rng) for _ in range(9)]
    good &= check(all(analyze.decode_frames(f, HUNTER) == [code65] for f in hf), "Hunter frames decode with known settings")
    good &= check(analyze.decode_frames(STRAY, HUNTER) == [], "stray frame rejected (Hunter settings)")

    # 2. Training on a Hunter-shape capture with strays mixed in.
    path = write_log(hf[:5] + [STRAY] + hf[5:] + [STRAY])
    fs = analyze.frames(path)
    good &= check(len(fs) == 11, f"log parser found 11 frames (got {len(fs)})")
    p, n_main, *_ = analyze.analyze(fs)
    good &= check(n_main == 9, "trainer picked the 9 remote frames")
    good &= check(abs(p["sync_low"] - 4920) < 200 and p["preamble_pulses"] == 12, "trainer found sync and preamble")
    decoded = [c for f in fs for c in analyze.decode_frames(f, p)]
    good &= check(len(decoded) == 9 and all(c[:65] == code65 for c in decoded), "trained settings decode the code")

    # 3. EV1527 shape: no preamble, repeats glued together, no trailer.
    bursts = [ev1527_burst(code24, rng) for _ in range(3)]
    good &= check(all(analyze.decode_frames(b, EV1527) == [code24] * 5 for b in bursts), "EV1527 bursts decode (5 repeats per burst)")
    good &= check(analyze.decode_frames(STRAY, EV1527) == [], "stray frame rejected (EV1527 settings)")
    path = write_log(bursts + [STRAY])
    fs = analyze.frames(path)
    p, *_ = analyze.analyze(fs)
    good &= check(p["preamble_pulses"] == 1 and p["bit_count"] == 24 and p["trailer_high"] == 0,
                  f"trainer found EV1527 shape (got {p['preamble_pulses']} preamble, {p['bit_count']} bits, trailer {p['trailer_high']})")
    decoded = [c for f in fs for c in analyze.decode_frames(f, p)]
    good &= check(decoded and all(c == code24 for c in decoded), "trained settings decode the EV1527 code")

    # 4. What the bridge sends decodes back to the same code, for both shapes.
    for name, prot, code in (("Hunter", HUNTER, code65), ("EV1527", EV1527, code24)):
        good &= check(analyze.decode_frames(analyze.to_raw(code, prot), prot) == [code], f"{name}: sent frame decodes back")
    hunter_known = [385, -385] * 11 + [385, -4920] + [v for b in code65 for v in ([790, -370] if b == "1" else [400, -760])] + [410]
    good &= check(analyze.to_raw(code65, HUNTER) == hunter_known, "Hunter: sent frame matches the proven working timings")

    print("\nall passed" if good else "\nSOME CHECKS FAILED")
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
