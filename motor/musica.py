# MÚSICA DE FUNDO — one bed under the whole video, for any style:
#   the tracks play one after another and the last runs back into the first (one track repeats itself), always through a
#   long equal-power crossfade, so no seam is heard; every track is first brought to the same loudness;
#   under the narration the bed sits at a set distance below the voice, and in the pauses it breathes back up a few dB
#   (fast down when the narrator starts, slow back up); a fade in at the start and a fade out at the end.
# Plain ffmpeg + numpy, written here. Level reference: the user's Premiere test put an ambience at -28 dB of its own
# level under a -14 LUFS voice; `premiere_db` reproduces that under the voice.
#   python musica.py VIDEO.mp4 VOZ.wav SFX.wav OUT.mp4 FAIXA.wav [FAIXA2 ...] [--t 120] [--premiere-db -28]
import argparse
import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 48000
VOZ_LUFS = -14.0                 # the engine masters the narration here (loudnorm I=-14)
BASE_LUFS = -20.0                # every track is brought here before the bed is built


def lufs(path):
    """Integrated loudness of a file (ffmpeg loudnorm's measurement)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(json.loads(err[err.rindex("{"):err.rindex("}") + 1])["input_i"])


def _dur(path):
    import base
    return base.duracao_ffprobe(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                                str(path)], capture_output=True, text=True).stdout)


def miolo(path, queda_db=8.0):
    """(start, end) of a track's body: its own fade in and fade-out tail cut away (a crossfade into a tail that has
    already died leaves a hole — "Judgement on Mankind" fades out over its last 9 seconds)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32)
    n = len(x) // 4000
    db = 20 * np.log10(np.sqrt(np.mean(x[: n * 4000].reshape(n, 4000) ** 2, axis=1)) + 1e-9)   # every 0.5 s
    ok = np.where(db > np.median(db) - queda_db)[0]
    return (float(ok[0]) * .5, float(ok[-1] + 1) * .5) if len(ok) else (0.0, len(x) / 8000)


def cama(faixas, total, out, xfade=7.0, work=None):
    """The bed, `total` seconds long, at BASE_LUFS: the tracks chained by crossfades, then made into a loop whose end
    runs into its own start (so a single 50-second ambience covers half an hour), cut to length, faded in and out."""
    work = Path(work or Path(out).parent)
    ins, fc = [], []
    for k, f in enumerate(faixas):
        ins += ["-i", str(f)]
        g = BASE_LUFS - lufs(f)
        a, b = miolo(f)
        fc.append(f"[{k}:a]atrim={a:.2f}:{b:.2f},asetpts=PTS-STARTPTS,"
                  f"aformat=sample_fmts=fltp:sample_rates={SR}:channel_layouts=stereo,volume={g:.2f}dB[t{k}]")
    cur = "t0"
    for k in range(1, len(faixas)):
        fc.append(f"[{cur}][t{k}]acrossfade=d={xfade}:c1=qsin:c2=qsin[c{k}]")
        cur = f"c{k}"
    chain = work / "_musica_cadeia.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", f"[{cur}]",
                    "-c:a", "pcm_s16le", str(chain)], check=True)
    d = _dur(chain)
    x = min(xfade, d / 4)
    # the loop unit: the chain from x to its end, its last x seconds crossfading into the chain's first x seconds —
    # played again and again it never jumps (each repeat starts exactly where the crossfade left off)
    unit = work / "_musica_loop.wav"
    fc = (f"[0:a]asplit[a][b];[a]atrim={x:.3f}:{d:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={d - 2 * x:.3f}:d={x:.3f}:curve=qsin[body];"
          f"[b]atrim=0:{x:.3f},asetpts=PTS-STARTPTS,afade=t=in:d={x:.3f}:curve=qsin,adelay={int((d - 2 * x) * 1000)}:all=1[head];"
          f"[body][head]amix=inputs=2:normalize=0:duration=first[u]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(chain), "-filter_complex", fc, "-map", "[u]", "-c:a", "pcm_s16le",
                    str(unit)], check=True)
    loops = int(math.ceil(total / (d - x))) + 1                 # the chain's first x seconds, then the unit again and again
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(chain), "-stream_loop", str(loops), "-i", str(unit),
                    "-filter_complex", f"[0:a]atrim=0:{x:.3f}[s];[s][1:a]concat=n=2:v=0:a=1,atrim=0:{total:.3f},"
                    f"afade=t=in:d=2.5,afade=t=out:st={max(0.0, total - 5):.3f}:d=5[m]",
                    "-map", "[m]", "-c:a", "pcm_s16le", str(out)], check=True)
    for f in (chain, unit):
        f.unlink(missing_ok=True)
    return out


def respiro(voz, n_blocks, blk, duck_db=-6.0, rel_db=-24.0, hold=0.35, desce=0.08, sobe=0.6):
    """Gain per 10-ms block for the bed: 1 in the pauses, duck_db while the narrator speaks. Speech = within rel_db of
    the voice's loud blocks, held for `hold` s so the gaps between words don't pump it; falls in ~desce s, rises in
    ~sobe s. The voice is read at a low rate (only its timing matters)."""
    sr = 8000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(voz), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    b = sr * blk // SR
    v = np.frombuffer(raw, np.float32)
    v = np.pad(v, (0, max(0, n_blocks * b - len(v))))[: n_blocks * b]
    rms = np.sqrt(np.mean(v.reshape(n_blocks, b) ** 2, axis=1) + 1e-12)
    fala = 20 * np.log10(rms / np.percentile(rms, 95)) > rel_db
    h = max(1, int(hold * SR / blk))
    fala = np.convolve(fala.astype(np.float32), np.ones(h), mode="full")[:n_blocks] > 0
    alvo = np.where(fala, 10 ** (duck_db / 20), 1.0)
    dt = blk / SR
    a_down, a_up = 1 - math.exp(-dt / desce), 1 - math.exp(-dt / sobe)
    g, out = 1.0, np.empty(n_blocks, np.float32)
    for k in range(n_blocks):
        g += (alvo[k] - g) * (a_down if alvo[k] < g else a_up)
        out[k] = g
    return out


def aplicar_respiro(bed, voz, out, duck_db=-6.0, hook_s=None, hook_db=6.0, desce_s=5.0):
    """The bed with its breathing applied: 16-bit stereo wav in and out, a minute at a time (a half-hour video stays
    light on memory), the block gains interpolated sample by sample (no zipper noise)."""
    blk = SR // 100
    with wave.open(str(bed), "rb") as r, wave.open(str(out), "wb") as w:
        n = r.getnframes()
        nb = int(math.ceil(n / blk))
        gains = respiro(voz, nb, blk, duck_db)
        centers = (np.arange(nb) + .5) * blk
        if hook_s:                                             # the hook carries the music higher, then it settles
            t = centers / SR
            up = 10 ** (hook_db / 20)
            gains = gains * np.where(t < hook_s, up, 1 + (up - 1) * np.clip(1 - (t - hook_s) / desce_s, 0, 1) ** 2)
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        pos, step = 0, SR * 60
        while pos < n:
            frames = r.readframes(step)
            data = np.frombuffer(frames, np.int16).reshape(-1, 2).astype(np.float32)
            g = np.interp(np.arange(pos, pos + len(data)), centers, gains).astype(np.float32)
            w.writeframes(np.clip(data * g[:, None], -32768, 32767).astype(np.int16).tobytes())
            pos += len(data)
    return out


def faixas_de(caminho):
    """A track, or every track in a folder (sorted by name)."""
    p = Path(caminho)
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.suffix.lower() in (".wav", ".mp3", ".m4a", ".ogg", ".flac"))
    return [p]


def cama_pronta(faixas, voz, total, work, premiere_db=-28.0, duck_db=-6.0, intro=0.0, hook_s=None, hook_db=6.0):
    """The finished bed for a mux: (wav, gain_db, level under the voice, level in the pauses). The wav already breathes
    with the voice (delayed by `intro` when the video opens with seconds of its own); `gain_db` puts it where the user's
    Premiere test put the music under the voice (premiere_db of the tracks' own loudness)."""
    work = Path(work)
    bed, bed2, voz_cut = work / "_musica_cama.wav", work / "_musica_cama_resp.wav", work / "_musica_voz.wav"
    cama(faixas, total, bed, work=work)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(voz), "-t", f"{total:.3f}",
                    "-af", f"adelay={int(intro * 1000)}:all=1" if intro else "anull", str(voz_cut)], check=True)
    aplicar_respiro(bed, voz_cut, bed2, duck_db, hook_s, hook_db)
    for f in (bed, voz_cut):
        f.unlink(missing_ok=True)
    under = float(np.mean([lufs(f) for f in faixas])) + premiere_db     # where the bed sits under the voice (LUFS)
    return bed2, under - duck_db - BASE_LUFS, round(under, 1), round(under - duck_db, 1)


def mixar(video, voz, sfx, faixas, out, t=None, premiere_db=-28.0, duck_db=-6.0, intro=0.0):
    """The video's picture as it is + voice (mastered -14 LUFS) + sound effects + the music bed (a quick remix of a
    finished video: only the sound is made again)."""
    out = Path(out)
    total = t or _dur(voz) + intro
    bed, g, under, pausa = cama_pronta(faixas, voz, total, out.parent, premiere_db, duck_db, intro)
    fc = (f"[1:a]{f'adelay={int(intro * 1000)}:all=1,' if intro else ''}loudnorm=I={VOZ_LUFS}:TP=-1.5:LRA=11,aresample={SR}[v];"
          f"[2:a]volume=1.6,aresample={SR}[s];[3:a]volume={g:.2f}dB[m];"
          f"[v][s][m]amix=inputs=3:normalize=0:duration=longest,alimiter=limit=0.95[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-t", f"{total:.3f}", "-i", str(voz), "-t", f"{total:.3f}",
                    "-i", str(sfx), "-i", str(bed), "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)],
                   check=True)
    bed.unlink(missing_ok=True)
    return out, under, pausa


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video"), ap.add_argument("voz"), ap.add_argument("sfx"), ap.add_argument("out"), ap.add_argument("faixas", nargs="+")
    ap.add_argument("--t", type=float), ap.add_argument("--premiere-db", type=float, default=-28.0)
    ap.add_argument("--duck-db", type=float, default=-6.0), ap.add_argument("--intro", type=float, default=0.0)
    a = ap.parse_args()
    o, u, p = mixar(a.video, a.voz, a.sfx, a.faixas, a.out, a.t, a.premiere_db, a.duck_db, a.intro)
    print(f"{o}  música: {u} LUFS sob a voz, {p} LUFS nas pausas")
