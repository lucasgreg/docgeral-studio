"""vinheta.py - acha telas de desenho chapado (vinheta de abertura, tela final "SUBSCRIBE") dentro dos videos do YouTube.
Sem IA: uma filmagem de verdade sempre tem textura e ruido; a vinheta e quase toda de cor chapada e viva."""
import subprocess

import numpy as np

W, H, FPS = 160, 90, 4
MARGEM = 0.5                                   # folga em volta da vinheta (a cortina de entrada/saida)
MINIMO = 2.0                                   # trecho limpo menor que isto nao serve
FIM = 12.0                                     # tela final (inscreva-se, proximos videos): os ultimos segundos de video longo
VIDEO_LONGO = 90.0


def chapada(q):
    """q = quadro RGB (H, W, 3). True quando a maior parte e cor viva sem nenhuma variacao."""
    a = q.astype(np.int16)
    liso = (np.abs(np.diff(a, axis=1)).max(axis=2)[:-1] <= 2) & (np.abs(np.diff(a, axis=0)).max(axis=2)[:, :-1] <= 2)
    mx, mn = a.max(axis=2)[:-1, :-1], a.min(axis=2)[:-1, :-1]
    viva = (mx >= 90) & (mx - mn >= 0.6 * mx)
    return float((liso & viva).mean()) >= 0.6


def instantes(caminho):
    """Os segundos do video em que aparece uma tela chapada."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(caminho), "-vf", f"fps={FPS},scale={W}:{H}", "-an",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    q = np.frombuffer(r[:len(r) // (W * H * 3) * W * H * 3], np.uint8).reshape(-1, H, W, 3)
    ruins = [i / FPS for i in range(len(q)) if chapada(q[i])]
    dur = len(q) / FPS
    if dur >= VIDEO_LONGO:
        ruins += [i / FPS for i in range(int((dur - FIM) * FPS), len(q))]
    return sorted(set(ruins))


def limpa(ss, dur, ruins):
    """(inicio, duracao) do maior pedaco de [ss, ss+dur] sem vinheta; None quando nao sobra o bastante."""
    dentro = [t for t in ruins if ss - MARGEM < t < ss + dur + MARGEM]
    if not dentro:
        return ss, dur
    livres, ini = [], ss
    for t in dentro:
        livres.append((ini, t - MARGEM))
        ini = max(ini, t + MARGEM)
    livres.append((ini, ss + dur))
    a, b = max(livres, key=lambda x: x[1] - x[0])
    return (round(a, 2), round(b - a, 2)) if b - a >= MINIMO else None
