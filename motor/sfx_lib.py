# Our own sound design, synthesised here (numpy + scipy): no sample packs, no licences, nothing paid.
# Each animation on screen can ask for a sound at its exact time; the engine mixes them under the voice.
#   mix(events, total_s, out_wav)   events = [[t_seconds, name, {extra}], ...]
#   python sfx_lib.py               -> sfx_amostras.wav: every sound once, one second apart, to listen to
# Sounds: whoosh (block change to a graphic) · swish (photo cut / card) · pop (tag, badge) · tick (check) · thud (stamp)
#         marker (highlighter) · zip (a big X stroke) · pen (thin line) · rise (title lines) · count (counter + ding) · bell
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
RNG = np.random.default_rng(7)


def _env(n, a, peak_at=None, curve=3.0):
    """Fast attack (a seconds), exponential-ish release; or a rise-and-fall with the peak at peak_at (0–1)."""
    x = np.linspace(0, 1, n, endpoint=False)
    if peak_at is not None:
        up = np.clip(x / peak_at, 0, 1) ** 2
        down = np.clip((1 - x) / (1 - peak_at), 0, 1) ** curve
        return np.where(x < peak_at, up, down)
    na = max(1, int(a * SR))
    e = np.exp(-curve * x)
    e[:na] *= np.linspace(0, 1, na)
    return e


def _band(sig, lo, hi, order=2):
    sos = butter(order, [max(20, lo), min(SR / 2 - 100, hi)], btype="band", fs=SR, output="sos")
    return sosfilt(sos, sig)


def _sweep_noise(dur, f0, f1, f2=None, width=1.0):
    """Noise through a band that sweeps f0 -> f1 (-> f2), made of short overlapping filtered chunks."""
    n = int(dur * SR)
    noise = RNG.standard_normal(n + SR // 10)
    out = np.zeros(n)
    hop = 480
    win = np.hanning(hop * 2)
    for s in range(0, n, hop):
        u = s / n
        fc = (f0 + (f1 - f0) * (u / .5) if u < .5 else f1 + (f2 - f1) * ((u - .5) / .5)) if f2 else f0 + (f1 - f0) * u
        lo, hi = fc / (2 ** (width / 2)), fc * (2 ** (width / 2))
        seg = _band(noise[s:s + hop * 2 + 2048], lo, hi)[2048 - hop:2048 + hop] if s + hop * 2 + 2048 <= len(noise) else None
        if seg is None or len(seg) != hop * 2:
            seg = _band(noise[s:s + hop * 2], lo, hi)
            seg = np.pad(seg, (0, hop * 2 - len(seg)))
        e = min(n, s + hop * 2)
        out[s:e] += (seg * win)[:e - s]
    return out


def _norm(x, db):
    p = np.max(np.abs(x)) or 1
    return x / p * (10 ** (db / 20))


def _stereo(x, pan0=0.0, pan1=None):
    pan1 = pan0 if pan1 is None else pan1
    p = np.linspace(pan0, pan1, len(x))
    l, r = np.cos((p + 1) * np.pi / 4), np.sin((p + 1) * np.pi / 4)
    return np.stack([x * l, x * r], axis=1)


def _tone(dur, f0, f1=None, decay=8.0, partials=((1, 1.0),)):
    n = int(dur * SR)
    f1 = f0 if f1 is None else f1
    freq = f0 * (f1 / f0) ** np.linspace(0, 1, n)
    ph = 2 * np.pi * np.cumsum(freq) / SR
    x = sum(a * np.sin(ph * m) for m, a in partials)
    return x * _env(n, .002, curve=decay)


def whoosh(d=.55):
    return _stereo(_norm(_sweep_noise(d, 350, 2200, 700, 1.2) * _env(int(d * SR), 0, peak_at=.5, curve=2), -17), -.5, .5)


def swish(d=.3):
    return _stereo(_norm(_sweep_noise(d, 1400, 4200, None, 1.0) * _env(int(d * SR), 0, peak_at=.35, curve=2.5), -24), .2, -.2)


def pop():
    x = _tone(.09, 1150, 520, 14) + .3 * _band(RNG.standard_normal(int(.09 * SR)), 2000, 7000) * _env(int(.09 * SR), .001, curve=60)
    return _stereo(_norm(x, -19))


def tick():
    click = _band(RNG.standard_normal(int(.02 * SR)), 2500, 9000) * _env(int(.02 * SR), .0005, curve=30)
    ding = _tone(.35, 1760, 1760, 9, ((1, 1), (1.5, .35), (2.01, .2)))
    x = np.zeros(int(.35 * SR))
    x[:len(click)] += click * .6
    x += ding * .5
    return _stereo(_norm(x, -21), .15)


def thud():
    n = int(.32 * SR)
    body = _tone(.32, 120, 46, 10)
    slap = _band(RNG.standard_normal(n), 900, 3800) * _env(n, .001, curve=38)
    return _stereo(_norm(body + .55 * slap, -13))


def marker(d=.24):
    n = int(d * SR)
    scratch = _band(RNG.standard_normal(n), 2600, 7000) * (0.6 + 0.4 * np.abs(np.sin(np.linspace(0, d * 55 * np.pi, n))))
    return _stereo(_norm(scratch * _env(n, 0, peak_at=.2, curve=1.5), -27), -.1, .25)


def zip_(d=.35):
    return _stereo(_norm(_sweep_noise(d, 1200, 5200, None, .8) * _env(int(d * SR), 0, peak_at=.7, curve=4), -21), -.3, .3)


def pen(d=.5):
    n = int(d * SR)
    x = _band(RNG.standard_normal(n), 3000, 8000) * (0.5 + 0.5 * np.abs(np.sin(np.linspace(0, d * 30 * np.pi, n))))
    return _stereo(_norm(x * _env(n, 0, peak_at=.3, curve=1.2), -32))


def rise(d=.6):
    return _stereo(_norm(_sweep_noise(d, 220, 900, None, 1.4) * _env(int(d * SR), 0, peak_at=.75, curve=3), -27))


def count(d=1.6):
    n = int((d + .6) * SR)
    x = np.zeros(n)
    k = 16
    for j in range(k):                                         # ticks slow down as the number settles
        u = j / (k - 1)
        t = d * (1 - (1 - u) ** 2.2)
        s = int(t * SR)
        c = _band(RNG.standard_normal(int(.012 * SR)), 2800, 8000) * _env(int(.012 * SR), .0005, curve=25)
        x[s:s + len(c)] += c * (.35 + .25 * u)
    ding = _tone(.6, 1568, 1568, 7, ((1, 1), (1.5, .4), (2.0, .25)))
    s = int(d * SR)
    x[s:s + len(ding)] += ding[:n - s] * .55
    return _stereo(_norm(x, -20))


def bell():
    x = _tone(1.3, 880, 880, 4.5, ((1, 1), (2.76, .45), (5.4, .25), (8.93, .12)))
    return _stereo(_norm(x, -20), .2)


# ── sounds for the other styles ─────────────────────────────────────────────────────────────────────
def page():
    """A sheet of paper turning: a papery flutter that rises and falls."""
    n = int(.55 * SR)
    x = _band(RNG.standard_normal(n), 900, 6500) * (0.55 + 0.45 * np.abs(np.sin(np.linspace(0, 11 * np.pi, n))))
    return _stereo(_norm(x * _env(n, 0, peak_at=.45, curve=2.2), -24), .3, -.3)


def curtain(d=1.1):
    """Heavy fabric drawn across a stage: a long, low, soft swish."""
    return _stereo(_norm(_sweep_noise(d, 180, 700, 260, 1.6) * _env(int(d * SR), 0, peak_at=.4, curve=2), -21), -.4, .4)


def flame():
    """A candle or lamp catching: a soft low 'fwoomp'."""
    n = int(.6 * SR)
    x = _band(RNG.standard_normal(n), 90, 900) * _env(n, 0, peak_at=.18, curve=3.5)
    return _stereo(_norm(x + .25 * _tone(.6, 70, 110, 6), -20))


def puff():
    """A candle blown out: a short breath."""
    n = int(.3 * SR)
    return _stereo(_norm(_band(RNG.standard_normal(n), 600, 3200) * _env(n, 0, peak_at=.25, curve=4), -25))


def chime():
    x = _tone(1.1, 1318, 1318, 5, ((1, 1), (2.0, .3), (3.01, .12))) + .6 * _tone(1.1, 1975, 1975, 6)
    return _stereo(_norm(x, -24), -.2)


def knock():
    """Wood on wood."""
    x = _tone(.18, 420, 300, 22, ((1, 1), (2.3, .4))) + .4 * _band(RNG.standard_normal(int(.18 * SR)), 800, 2500) * _env(int(.18 * SR), .0005, curve=40)
    return _stereo(_norm(x, -18))


def boing():
    """A cartoon spring."""
    n = int(.5 * SR)
    t = np.linspace(0, .5, n, endpoint=False)
    f = 260 + 140 * np.exp(-6 * t) * np.sin(2 * np.pi * 14 * t) + 120 * np.exp(-3 * t)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-5.5 * t)
    return _stereo(_norm(x, -20))


def slide():
    """A little slide whistle going up."""
    n = int(.45 * SR)
    f = np.linspace(520, 1250, n) * (1 + .02 * np.sin(np.linspace(0, 40 * np.pi, n)))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, .02, peak_at=.7, curve=3)
    return _stereo(_norm(x + .08 * _band(RNG.standard_normal(n), 1500, 5000) * _env(n, .02, peak_at=.7), -24))


def tear():
    """Paper torn in one pull: a crackly band of noise that jitters."""
    n = int(.5 * SR)
    jit = np.repeat(RNG.uniform(.2, 1, n // 240 + 1), 240)[:n]
    x = _band(RNG.standard_normal(n), 1400, 7000) * jit * _env(n, 0, peak_at=.3, curve=2.5)
    return _stereo(_norm(x, -21), -.3, .3)


def crackle():
    """Confetti: dozens of tiny paper ticks."""
    n = int(.9 * SR)
    x = np.zeros(n)
    for _ in range(46):
        s = int(RNG.uniform(0, .8) * SR)
        c = _band(RNG.standard_normal(int(.008 * SR)), 2500, 9000) * _env(int(.008 * SR), .0003, curve=30)
        x[s:s + len(c)] += c * RNG.uniform(.3, 1)
    return _stereo(_norm(x, -25))


def type_(d=1.0):
    """A typewriter: a key every ~80 ms while the text types."""
    n = int((d + .2) * SR)
    x = np.zeros(n)
    t = 0.0
    while t < d:
        s = int(t * SR)
        c = _band(RNG.standard_normal(int(.018 * SR)), 1200, 6000) * _env(int(.018 * SR), .0005, curve=28) + \
            .5 * _tone(.018, 180, 120, 30)
        x[s:s + len(c)] += c * RNG.uniform(.6, 1)
        t += RNG.uniform(.06, .11)
    return _stereo(_norm(x, -22))


def clap():
    """A clapperboard: one sharp wooden clack."""
    n = int(.15 * SR)
    x = _band(RNG.standard_normal(n), 900, 6000) * _env(n, .0003, curve=45) + .6 * _tone(.15, 900, 600, 35)
    return _stereo(_norm(x, -15))


def static(d=1.7):
    """The opening of a webdoc: an old recording being found — analog static, a tuning whistle, clicks, then a deep hit."""
    n = int(d * SR)
    hiss = _band(RNG.standard_normal(n), 700, 7500)
    flutter = .55 + .45 * np.abs(np.sin(np.linspace(0, d * 23, n))) * (RNG.uniform(.6, 1, n // 480 + 1).repeat(480)[:n])
    fade = np.clip(np.linspace(1.2, -.1, n), 0, 1) ** .8
    x = hiss * flutter * fade
    t = np.arange(n) / SR
    whistle = np.sin(2 * np.pi * np.cumsum(1500 * (0.62 ** (t / d)) + 18 * np.sin(2 * np.pi * 5.5 * t)) / SR)
    x += .22 * whistle * _env(n, .05, peak_at=.35, curve=2.0)
    for _ in range(26):
        k = int(RNG.uniform(0, d * .8) * SR)
        c = _band(RNG.standard_normal(int(.006 * SR)), 1500, 9000) * _env(int(.006 * SR), .0003, curve=26)
        x[k:k + len(c)] += c * RNG.uniform(.6, 1.6)
    x = _norm(x, -17)
    h = _norm(_tone(1.1, 72, 34, 4) + .35 * _band(RNG.standard_normal(int(1.1 * SR)), 60, 400) * _env(int(1.1 * SR), .002, curve=6), -10)
    k = int((d - .32) * SR)
    out = np.zeros(k + len(h))
    out[:n] += x
    out[k:] += h
    return _stereo(out, -.15, .15)


def blip():
    """A clip cuts in: a short projector click with a breath of film crackle."""
    n = int(.22 * SR)
    click = _band(RNG.standard_normal(int(.004 * SR)), 1200, 6000) * _env(int(.004 * SR), .0002, curve=20)
    x = np.zeros(n)
    x[:len(click)] += click
    x += .5 * _band(RNG.standard_normal(n), 2000, 8000) * _env(n, .001, curve=14)
    return _stereo(_norm(x, -24))


def hit():
    """The documentary hook's deep hit: a sub drop with a short cracked transient and a long dark tail (first frame, title)."""
    n = int(1.8 * SR)
    sub = _tone(1.8, 64, 30, 3.2, ((1, 1.0), (2, .25)))
    crack = _band(RNG.standard_normal(n), 150, 2500) * _env(n, .001, curve=40)
    air = _band(RNG.standard_normal(n), 60, 600) * _env(n, .004, curve=5)
    return _stereo(_norm(sub + .45 * crack + .5 * air, -9), -.1, .1)


def riser(d=1.8):
    """Tension climbing into a cut: a noise band and a detuned tone sweeping up, cut dead at the top (the hit follows)."""
    n = int(d * SR)
    noise = _sweep_noise(d, 180, 3200, None, 1.3)
    t = np.arange(n) / SR
    f = 110 * (8 ** (t / d))
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) + .5 * np.sin(2 * np.pi * np.cumsum(f * 1.012) / SR)
    shape = (t / d) ** 2.2
    return _stereo(_norm((noise + .35 * tone) * shape, -15), -.4, .4)


# ── Mac (14/nov): the 3D scenes' sounds (doc_cena3d) ─────────────────────────────────────────────────────────────────
def explosao():
    """A blast: a sharp crack, a deep sub boom falling in pitch, and a long rumbling debris tail."""
    n = int(3.2 * SR)
    crack = _band(RNG.standard_normal(n), 300, 6000) * _env(n, .0005, curve=28)
    boom = _tone(3.2, 70, 26, 2.6, ((1, 1.0), (1.5, .35), (2, .2)))
    rumble = _band(RNG.standard_normal(n), 40, 400) * _env(n, .01, curve=2.2)
    debris = _band(RNG.standard_normal(n), 1500, 7000) * _env(n, .05, peak_at=.18, curve=4) * .25
    return _stereo(_norm(.8 * crack + boom + .9 * rumble + debris, -6), -.15, .15)


def tiro():
    """A gunshot: a very short loud transient and a quick room/outdoor echo."""
    n = int(1.1 * SR)
    snap = _band(RNG.standard_normal(n), 800, 9000) * _env(n, .0002, curve=90)
    body = _tone(1.1, 160, 60, 22)
    eco = np.zeros(n)
    d = int(.09 * SR)
    eco[d:] = (snap[:-d] * .35 + _band(RNG.standard_normal(n - d), 200, 2500) * _env(n - d, .001, curve=9) * .25)
    return _stereo(_norm(snap + .7 * body + eco, -7), .1, -.1)


def turbina(d=3.2):
    """A jet engine passing: a broadband roar with a rising whine, swelling and fading (Doppler-ish)."""
    n = int(d * SR)
    t = np.arange(n) / SR
    roar = _sweep_noise(d, 200, 900, 300, 1.4)
    whine = np.sin(2 * np.pi * np.cumsum(2400 + 900 * np.sin(np.pi * t / d)) / SR) * .12
    return _stereo(_norm((roar + whine) * _env(n, 0, peak_at=.55, curve=1.6), -12), -.7, .7)


def foguete(d=3.6):
    """A rocket launch: a crackling low roar that grows and stays."""
    n = int(d * SR)
    roar = _band(RNG.standard_normal(n), 35, 700)
    crack = _band(RNG.standard_normal(n), 1200, 5000) * (RNG.random(n) > .985) * 3
    shape = np.minimum(1, np.arange(n) / (SR * .8)) * np.minimum(1, (n - np.arange(n)) / (SR * .5))
    return _stereo(_norm((roar + .4 * crack) * shape, -9))


def motor(d=3.0):
    """An engine passing by: a low rumble with its firing rhythm, rising and falling in pitch."""
    n = int(d * SR)
    t = np.arange(n) / SR
    f = 55 + 35 * np.sin(np.pi * t / d)
    base_ = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * .5 + np.sin(2 * np.pi * np.cumsum(f * 2) / SR) * .3
    x = _band(base_ + .3 * RNG.standard_normal(n), 40, 900) * _env(n, 0, peak_at=.5, curve=1.5)
    return _stereo(_norm(x, -13), -.6, .6)


def helice(d=3.0):
    """Helicopter blades: a fast thumping of filtered noise."""
    n = int(d * SR)
    t = np.arange(n) / SR
    thump = (np.sin(2 * np.pi * 11 * t) > .6).astype(float)
    x = _band(RNG.standard_normal(n), 60, 500) * (.35 + thump) * _env(n, 0, peak_at=.5, curve=1.2)
    return _stereo(_norm(x, -13))


BANK = {"whoosh": whoosh, "swish": swish, "pop": pop, "tick": tick, "thud": thud, "marker": marker, "zip": zip_, "pen": pen,
        "rise": rise, "count": count, "bell": bell, "page": page, "curtain": curtain, "flame": flame, "puff": puff, "chime": chime,
        "knock": knock, "boing": boing, "slide": slide, "tear": tear, "crackle": crackle, "type": type_, "clap": clap, "static": static,
        "blip": blip, "hit": hit, "riser": riser,
        "explosao": explosao, "tiro": tiro, "turbina": turbina, "foguete": foguete, "motor": motor, "helice": helice}
PRIORITY = {"thud": 9, "clap": 9, "count": 8, "whoosh": 7, "bell": 7, "curtain": 7, "tear": 7, "boing": 6, "zip": 6, "flame": 6,
            "knock": 6, "slide": 6, "tick": 5, "pop": 5, "page": 5, "chime": 5, "puff": 5, "crackle": 4, "type": 4, "marker": 4,
            "swish": 3, "rise": 2, "pen": 1, "static": 10, "blip": 3, "hit": 10, "riser": 8,
            "explosao": 10, "tiro": 10, "turbina": 8, "foguete": 9, "motor": 8, "helice": 8}
_CACHE = {}


def sound(name, extra=None):
    d = (extra or {}).get("d")
    key = (name, round(d, 2) if d else None)
    if key not in _CACHE:
        f = BANK[name]
        _CACHE[key] = f(d) if d and name in ("count", "zip", "pen", "marker", "type", "curtain", "static", "riser") else f()
    return _CACHE[key]


def tidy(events):
    """Fewer, cleaner sounds: the same sound twice within 0.2 s plays once, and two sounds within 0.07 s keep the stronger."""
    ev = sorted(([float(t), n, x or {}] for t, n, x in events if n in BANK and t >= 0), key=lambda e: e[0])
    out = []
    for e in ev:
        if any(o[1] == e[1] and abs(o[0] - e[0]) < .2 for o in out[-6:]):
            continue
        if out and abs(out[-1][0] - e[0]) < .07:
            if PRIORITY[e[1]] > PRIORITY[out[-1][1]]:
                out[-1] = e
            continue
        out.append(e)
    return out


def mix(events, total_s, out_wav):
    n = int((total_s + 2) * SR)
    buf = np.zeros((n, 2))
    ev = tidy(events)
    for t, name, x in ev:
        s = sound(name, x)
        i = int(t * SR)
        if i >= n:
            continue
        m = min(len(s), n - i)
        buf[i:i + m] += s[:m]
    buf = np.tanh(buf * 1.2) / 1.2                             # a soft ceiling if sounds pile up
    pcm = (np.clip(buf, -1, 1) * 32767).astype("<i2")
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return len(ev)


if __name__ == "__main__":
    names = list(BANK)
    mix([[1 + k * 1.2, nm, {}] for k, nm in enumerate(names)], 1 + len(names) * 1.2 + 1, Path(__file__).with_name("sfx_amostras.wav"))
    print("sfx_amostras.wav:", ", ".join(names))
