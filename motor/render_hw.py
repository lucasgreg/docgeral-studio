# -*- coding: utf-8 -*-
"""render_hw.py - A MAQUINA DO RENDER: quadros por segundo, encoder (GPU ou CPU) e quantos
processos. Nasceu da queixa de um aluno (23/09): "80 GB de RAM so'?? nao ta' usando GPU, so'
processador" - RTX 4090 parada em 13%, RAM em 84%.

O QUE ESTAVA ERRADO (medido na copia do Studio, ver o relatorio `leve`):
  * o render era `libx264` em QUALQUER maquina - a placa de video nunca era usada;
  * `--workers-render 8` fixo, sem olhar RAM nem nucleos: 8 renders, cada um com o seu
    decodificador e o seu encoder no numero de threads "auto" da maquina inteira;
  * o cache de light leak guardava ate' 240 quadros 1920x1080 INTEIROS por processo.

O QUE ESTE MODULO DECIDE (uma vez por run, no `render_par.py`, e passa aos processos pelo
ambiente - `ESP_RENDER_ENCODER`, `ESP_FPS`):
  FPS       `ESP_FPS=24|30` (padrao 24, ordem do dono: "a gente renderiza com GPU, 24 fps").
  ENCODER   `ESP_RENDER_GPU=auto|nao` (padrao auto). auto = NVIDIA -> h264_nvenc, AMD -> h264_amf,
            Intel -> h264_qsv, senao libx264. A escolha e' por ENCODE DE TESTE de 1 s com os
            MESMOS parametros do render (listar encoders mente: o ffmpeg "full" lista nvenc
            numa maquina sem NVIDIA). Encoder de GPU que falhar no meio de um clipe -> aquele
            clipe e' refeito em libx264 e a run segue.
  PROCESSOS `ESP_RENDER_PROCESSOS=auto|N` (padrao auto) = o minimo entre os nucleos uteis e a
            RAM livre / RAM medida por processo (com folga), nunca passando de 60% da RAM
            total. O log diz: "render: N processos (RAM X GB livre, CPU Y nucleos)".

NAO EXIGE CUDA, torch nem nada alem do ffmpeg e do driver de video: o NVENC/AMF/QSV sao
chamados pelo proprio ffmpeg (o build "full" do gyan.dev / `winget install Gyan.FFmpeg`).

Uso:  python render_hw.py            # mostra o que a maquina tem e o que o render vai usar
      python render_hw.py --json
"""
from __future__ import annotations
import os
import re
import sys
import json
import math
import shutil
import subprocess

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)     # (v21 had 0 here: a black window could flash; not brought)
FFMPEG =os.environ.get("ESP_FFMPEG") or "ffmpeg"

# ------------------------------------------------------------------ FPS
FPS_OK = (24, 30)
FPS_PADRAO = 24


def fps():
    """`ESP_FPS` (24 ou 30). Qualquer outra coisa volta ao padrao (24)."""
    v = (os.environ.get("ESP_FPS") or "").strip()
    try:
        n = int(round(float(v)))
    except ValueError:
        return FPS_PADRAO
    return n if n in FPS_OK else FPS_PADRAO


# ------------------------------------------------------------------ ENCODERS
# Qualidade CALIBRADA contra o libx264 do filme aprovado (crf 18 no clipe, crf 19 na montagem),
# medida em 23/09 (`leve`): 4 beats reais (banco sepia, cartela, memory clara, graphic) desenhados
# SEM PERDA, a MESMA referencia encodada por cada um, SSIM/PSNR contra a referencia + erro medio
# nas areas ESCURAS (Y<48, onde a faixa do degrade aparece):
#   libx264 crf18 2,8 Mb/s SSIM 0,9930 PSNR 42,23 escuro 0,27 | crf19 2,4 Mb/s 0,9925 42,16 0,29
#   NVENC   cq19  5,4 Mb/s SSIM 0,9944 PSNR 42,42 escuro 0,16 | cq21  3,9 Mb/s 0,9936 42,31 0,19
# => NVENC cq19 no clipe e cq21 na montagem ficam ACIMA do libx264 em tudo (e com menos faixa).
# AMF (Radeon): sem desvio de cor (dif. media Y 0,01); qp 16/18. QSV: nao havia Intel para medir -
# global_quality 20/22 e' o equivalente documentado; o encode de teste de 1 s continua valendo.
QUALIDADE = {"libx264": (18, 19), "h264_nvenc": (19, 21), "h264_amf": (16, 18),
             "h264_qsv": (20, 22), "h264_videotoolbox": (72, 68)}   # Mac: -q:v (13/nov: com poeira em tudo, q76 dava 27 Mb/s; 68 fica perto do x264 crf19 em tamanho)
ENCODERS = {
    "h264_nvenc": dict(
        nome="NVIDIA (NVENC)",
        args=lambda q: ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr",
                        "-cq", str(q), "-b:v", "0", "-spatial-aq", "1", "-aq-strength", "8",
                        "-bf", "3", "-profile:v", "high", "-pix_fmt", "yuv420p"]),
    "h264_amf": dict(
        nome="AMD (AMF)",
        args=lambda q: ["-c:v", "h264_amf", "-usage", "transcoding", "-quality", "quality",
                        "-rc", "cqp", "-qp_i", str(q), "-qp_p", str(q + 1),
                        "-profile:v", "high", "-pix_fmt", "yuv420p"]),
    "h264_qsv": dict(
        nome="Intel (Quick Sync)",
        args=lambda q: ["-c:v", "h264_qsv", "-preset", "slow", "-global_quality", str(q),
                        "-profile:v", "high", "-pix_fmt", "nv12"]),
    "h264_videotoolbox": dict(                         # Mac (adaptacao local): o chip de video da Apple
        nome="Apple (VideoToolbox)",
        args=lambda q: ["-c:v", "h264_videotoolbox", "-q:v", str(q), "-profile:v", "high", "-allow_sw", "0",
                        "-pix_fmt", "yuv420p"]),
    "libx264": dict(
        nome="CPU (libx264)",
        args=lambda q: ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(q)]),
}
ORDEM_GPU = ("h264_nvenc", "h264_amf", "h264_qsv")
VENDOR = {"h264_nvenc": "nvidia", "h264_amf": "amd", "h264_qsv": "intel", "h264_videotoolbox": "apple"}


def args_encoder(enc, final=False, threads=0):
    """Os argumentos de saida de video do `enc` (clipe ou montagem)."""
    e = ENCODERS.get(enc) or ENCODERS["libx264"]
    q_clipe, q_final = QUALIDADE.get(enc, QUALIDADE["libx264"])
    a = list(e["args"](q_final if final else q_clipe))
    if enc == "libx264" and threads:
        a = ["-threads", str(int(threads))] + a
    return a


# Mensagens do ffmpeg quando o problema e' DRIVER (a GPU existe, o driver e' velho demais)
RX_DRIVER = re.compile(r"driver does not support|minimum required nvidia driver|"
                       r"nvenc api version|required:\s*\d+\.\d+\s*found|"
                       r"update your (?:nvidia )?driver|amf.*(?:runtime|driver).*(?:version|old)|"
                       r"unsupported (?:driver|runtime) version", re.I)
RX_SEM_GPU = re.compile(r"cannot load (?:nvcuda|nvencodeapi|amfrt|libmfx|libvpl)|"
                        r"no (?:nvenc )?capable devices? found|no device available|"
                        r"device (?:not found|creation failed)|failed to (?:create|initiali[sz]e) "
                        r"(?:device|session|context)|unsupported device|no amd|"
                        r"error creating a mfx session|dll.*not found", re.I)
RX_SESSOES = re.compile(r"openencodesessionex failed: out of memory|incompatible client key|"
                        r"too many (?:concurrent )?sessions|maximum number of sessions", re.I)


def motivo_falha(enc, saida):
    """Frase em PORTUGUES para o aluno a partir do erro do ffmpeg (sem jargao quando da')."""
    s = saida or ""
    marca = {"h264_nvenc": "NVIDIA", "h264_amf": "AMD", "h264_qsv": "Intel"}.get(enc, "")
    if RX_DRIVER.search(s):
        if enc == "h264_nvenc":
            return ("driver da NVIDIA antigo: atualize o driver da NVIDIA (GeForce Experience / "
                    "site da NVIDIA) - por enquanto o render segue na CPU")
        return ("driver da placa %s antigo: atualize o driver de video - por enquanto o render "
                "segue na CPU" % (marca or "de video"))
    if RX_SESSOES.search(s):
        return ("a placa %s recusou mais uma sessao de encode (outro programa usando a GPU?)"
                % (marca or "de video"))
    if RX_SEM_GPU.search(s):
        return "sem placa %s utilizavel nesta maquina" % (marca or "de video")
    if re.search(r"unknown encoder|encoder not found", s, re.I):
        return ("o ffmpeg instalado nao tem o encoder %s - instale o build \"full\" "
                "(winget install Gyan.FFmpeg)" % enc)
    linhas = [l.strip() for l in s.splitlines() if l.strip()]
    return (linhas[-1][:160] if linhas else "encode de teste falhou")


def _roda(argv, timeout=60):
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout, creationflags=NOWIN,
                           stdin=subprocess.DEVNULL)
        return r.returncode, (r.stderr or b"").decode("utf-8", "replace") + \
            (r.stdout or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:
        return 127, "%s: %s" % (type(e).__name__, e)


def encoders_listados(ffmpeg=None):
    """O que o ffmpeg DIZ que tem (nao prova nada - so' orienta a mensagem)."""
    rc, s = _roda([ffmpeg or FFMPEG, "-hide_banner", "-encoders"], 30)
    if rc:
        return set()
    return {e for e in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_videotoolbox", "libx264") if (" %s " % e) in s}


def testa_encoder(enc, fps_=None, ffmpeg=None, timeout=45):
    """ENCODE DE TESTE de 1 s em 1920x1080 com os MESMOS parametros do render. (ok, motivo)."""
    f = fps_ or fps()
    # o render entrega rgb24 pelo pipe: o teste faz o mesmo caminho (rgb24 -> conversao ->
    # encoder), numa passada so' via filtro, sem pipe.
    argv = [ffmpeg or FFMPEG, "-hide_banner", "-v", "error", "-nostdin",
            "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=%d,format=rgb24" % f,
            "-t", "1"] + args_encoder(enc) + ["-f", "null", "-"]
    rc, s = _roda(argv, timeout)
    if rc == 0:
        return True, "ok"
    return False, motivo_falha(enc, s)


def nomes_gpu():
    """Nomes das placas de video (so' para mostrar). nvidia-smi primeiro; senao o Windows."""
    nomes = []
    smi = shutil.which("nvidia-smi")
    if smi:
        rc, s = _roda([smi, "--query-gpu=name,driver_version", "--format=csv,noheader"], 20)
        if rc == 0:
            for ln in s.splitlines():
                if ln.strip() and "," in ln:
                    n, d = [x.strip() for x in ln.split(",", 1)]
                    nomes.append(dict(nome=n, driver=d, vendor="nvidia"))
    # (no PowerShell here: without nvidia-smi the list stays empty and the 1-second test encode decides)
    return nomes


def escolhe_encoder(pedido=None, gpus=None, ffmpeg=None, testa=None):
    """(encoder, info). `pedido` = ESP_RENDER_GPU (auto|nao|nvenc|amf|qsv). `testa` injeta o
    encode de teste (o harness usa um duble). A ordem segue as placas achadas: NVIDIA antes,
    depois AMD, depois Intel - uma maquina com Radeon integrada E GeForce usa a GeForce."""
    pedido = (pedido if pedido is not None else os.environ.get("ESP_RENDER_GPU", "auto"))
    pedido = (pedido or "auto").strip().lower()
    testa = testa or (lambda e: testa_encoder(e, ffmpeg=ffmpeg))
    info = dict(pedido=pedido, tentativas=[], gpus=gpus if gpus is not None else [])
    if pedido in ("nao", "não", "no", "0", "off", "cpu", "libx264", "false"):
        info["motivo"] = "ESP_RENDER_GPU=nao: render na CPU por escolha"
        return "libx264", info
    fixo = {"nvenc": "h264_nvenc", "nvidia": "h264_nvenc", "h264_nvenc": "h264_nvenc",
            "amf": "h264_amf", "amd": "h264_amf", "h264_amf": "h264_amf",
            "qsv": "h264_qsv", "intel": "h264_qsv", "h264_qsv": "h264_qsv"}.get(pedido)
    if fixo:
        ordem = [fixo]
    else:
        if gpus is None:
            gpus = nomes_gpu()
            info["gpus"] = gpus
        vend = [g.get("vendor") for g in gpus]
        ordem = [e for e in ORDEM_GPU if VENDOR[e] in vend]
        # placa nao identificada (Linux, driver generico): tenta as tres, o teste decide
        if not gpus:
            ordem = list(ORDEM_GPU)
        if sys.platform == "darwin":                   # Mac: so' o VideoToolbox existe ali
            ordem = ["h264_videotoolbox"]
    for e in ordem:
        ok, motivo = testa(e)
        info["tentativas"].append(dict(encoder=e, ok=bool(ok), motivo=motivo))
        if ok:
            info["motivo"] = "encode de teste de 1 s na GPU passou"
            return e, info
    ruins = [t for t in info["tentativas"] if not t["ok"]]
    info["motivo"] = (ruins[0]["motivo"] if ruins else "nenhuma placa de video com encoder")
    return "libx264", info


def descreve(enc, info):
    """A linha do log/check: 'GPU: NVIDIA GeForce RTX 4090 - render na GPU (h264_nvenc)'."""
    gp = [g for g in (info.get("gpus") or []) if g.get("vendor") == VENDOR.get(enc)]
    if enc != "libx264":
        return "GPU: %s - render na GPU (%s)" % (gp[0]["nome"] if gp else ENCODERS[enc]["nome"],
                                                   enc)
    return "render na CPU (libx264): %s" % (info.get("motivo") or "sem GPU")


# ------------------------------------------------------------------ MAQUINA
def memoria_gb():
    """(total, livre) em GB. Windows pelo GlobalMemoryStatusEx; senao sysconf/psutil."""
    t_sim = os.environ.get("ESP_RENDER_RAM_TOTAL_GB")      # SO' teste/simulacao
    l_sim = os.environ.get("ESP_RENDER_RAM_LIVRE_GB")
    total = livre = 0.0
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                total, livre = m.ullTotalPhys / 2.0 ** 30, m.ullAvailPhys / 2.0 ** 30
        else:
            pg = os.sysconf("SC_PAGE_SIZE")
            total = pg * os.sysconf("SC_PHYS_PAGES") / 2.0 ** 30
            try:
                livre = pg * os.sysconf("SC_AVPHYS_PAGES") / 2.0 ** 30
            except (ValueError, OSError):            # macOS has no SC_AVPHYS_PAGES (it raised: free RAM read 0.0 GB)
                livre = 0.0
            if sys.platform == "darwin":                 # Mac 14/nov: macOS keeps RAM "in use" as cache - the free
                livre = _livre_mac() or livre            # pages alone read 0.0 GB; vm_stat counts what can be given back
    except Exception:
        pass
    if not total:
        try:
            import psutil
            vm = psutil.virtual_memory()
            total, livre = vm.total / 2.0 ** 30, vm.available / 2.0 ** 30
        except Exception:
            total, livre = 8.0, 4.0
    if t_sim:
        total = float(t_sim)
        livre = min(livre, total)
    if l_sim:
        livre = float(l_sim)
    return round(total, 1), round(livre, 1)


def _livre_mac():
    """GB macOS can hand out now: free + inactive + speculative + purgeable pages (vm_stat)."""
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
        pg = int(re.search(r"page size of (\d+)", out).group(1))
        n = sum(int(m.group(2)) for m in re.finditer(r"Pages (free|inactive|speculative|purgeable):\s+(\d+)", out))
        return n * pg / 2.0 ** 30
    except Exception:
        return 0.0


def _fisicos_windows():
    import ctypes
    k = ctypes.windll.kernel32
    n = ctypes.c_ulong(0)
    k.GetLogicalProcessorInformationEx(0, None, ctypes.byref(n))     # RelationProcessorCore
    if not n.value:
        return 0
    buf = ctypes.create_string_buffer(n.value)
    if not k.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(n)):
        return 0
    off, cores = 0, 0
    while off < n.value:
        rel = ctypes.c_ulong.from_buffer_copy(buf.raw[off:off + 4]).value
        tam = ctypes.c_ulong.from_buffer_copy(buf.raw[off + 4:off + 8]).value
        if tam <= 0:
            break
        if rel == 0:
            cores += 1
        off += tam
    return cores


def _logicos_da_afinidade():
    """Quantas CPUs ESTE processo pode usar (respeita afinidade - e' o que o harness usa para
    simular um PC de 4 nucleos)."""
    if hasattr(os, "sched_getaffinity"):
        try:
            return len(os.sched_getaffinity(0))
        except Exception:
            pass
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            # os tipos EXPLICITOS importam: sem eles o pseudo-handle (-1) do processo chega
            # truncado em 32 bits e a chamada falha em silencio (medido 23/09)
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.GetProcessAffinityMask.argtypes = [wintypes.HANDLE,
                                                 ctypes.POINTER(ctypes.c_size_t),
                                                 ctypes.POINTER(ctypes.c_size_t)]
            proc, sis = ctypes.c_size_t(0), ctypes.c_size_t(0)
            if k.GetProcessAffinityMask(k.GetCurrentProcess(), ctypes.byref(proc),
                                        ctypes.byref(sis)):
                return bin(proc.value).count("1") or None
        except Exception:
            pass
    return None


def nucleos():
    """(fisicos_uteis, logicos_uteis). `ESP_RENDER_NUCLEOS` simula (so' teste)."""
    sim = os.environ.get("ESP_RENDER_NUCLEOS")
    logicos = os.cpu_count() or 4
    fisicos = 0
    try:
        if os.name == "nt":
            fisicos = _fisicos_windows()
    except Exception:
        fisicos = 0
    if not fisicos:
        try:
            import psutil
            fisicos = psutil.cpu_count(logical=False) or 0
        except Exception:
            fisicos = 0
    if not fisicos and sys.platform == "darwin":       # Mac 14/nov: Apple chips have no hyperthreading (M3: 8, not 4)
        try:
            fisicos = int(subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True,
                                         timeout=5).stdout.strip() or 0)
        except Exception:
            fisicos = 0
    if not fisicos:
        fisicos = max(1, logicos // 2) if logicos >= 4 else logicos
    uteis_l = _logicos_da_afinidade() or logicos
    if uteis_l < logicos:            # afinidade restrita: escala os fisicos na mesma proporcao
        fisicos = max(1, int(round(fisicos * uteis_l / float(logicos))))
        logicos = uteis_l
    if sim:
        try:
            fisicos = max(1, int(sim))
            logicos = min(logicos, fisicos * 2)
        except ValueError:
            pass
    return fisicos, logicos


# RAM MEDIDA por processo de render (python + decodificador do clipe de banco + encoder),
# com o conserto do cache de leak e dos threads (ver `leve` 23/09), e a FOLGA de 1,5x.
RAM_POR_PROCESSO_GB = {"gpu": 0.9, "cpu": 1.2}
FOLGA = 1.5
TETO_RAM_FRAC = 0.60          # nunca passar de 60% da RAM total
RESERVA_GB = 1.5              # o que fica livre para o Windows e o resto do Studio
TETO_PROCESSOS = 8            # o numero medido como bom na maquina da casa (32 threads)
# com GPU cada processo abre UMA sessao de encode na placa. GeForce aceita 8 sessoes ao mesmo
# tempo nos drivers novos (3 a 5 nos antigos). 24/09 (dono: "6 processos e' pouco"): 6 -> 8.
# Sessao recusada (driver antigo, OBS/outra pipeline usando a placa) nao derruba nada: aquele
# processo cai no libx264 e a run segue.
TETO_PROCESSOS_GPU = 8


def plano_processos(pedido=None, gpu=True, total_gb=None, livre_gb=None, fisicos=None,
                    logicos=None, por_proc_gb=None):
    """(n, info) - quantos processos de render. FUNCAO PURA quando tudo vem por argumento.

    n = min(nucleos uteis, RAM que cabe / RAM por processo, 8). `pedido` = ESP_RENDER_PROCESSOS
    (auto|N): um N pedido e' respeitado, mas nunca acima do que a RAM aguenta."""
    if total_gb is None or livre_gb is None:
        t, l = memoria_gb()
        total_gb = t if total_gb is None else total_gb
        livre_gb = l if livre_gb is None else livre_gb
    if fisicos is None or logicos is None:
        f, lg = nucleos()
        fisicos = f if fisicos is None else fisicos
        logicos = lg if logicos is None else logicos
    por = float(por_proc_gb or RAM_POR_PROCESSO_GB["gpu" if gpu else "cpu"]) * FOLGA
    teto_ram = max(0.0, min(livre_gb - RESERVA_GB, TETO_RAM_FRAC * total_gb))
    por_ram = max(1, int(math.floor(teto_ram / por))) if por > 0 else 1
    # nucleos uteis: 1 processo por nucleo FISICO, deixando 1 para o Windows a partir de 6
    uteis = fisicos if fisicos <= 4 else fisicos - 1
    por_cpu = max(1, uteis)
    auto = max(1, min(por_cpu, por_ram, TETO_PROCESSOS_GPU if gpu else TETO_PROCESSOS))
    ped = (str(pedido if pedido is not None else os.environ.get("ESP_RENDER_PROCESSOS", "auto"))
           .strip().lower())
    n, origem = auto, "auto"
    if ped not in ("", "auto", "0"):
        try:
            n = max(1, min(int(ped), por_ram))
            origem = "pedido %s" % ped + ("" if int(ped) <= por_ram else " (limitado pela RAM)")
        except ValueError:
            n, origem = auto, "auto (ESP_RENDER_PROCESSOS=%r invalido)" % ped
    # threads do x264 por processo: sem isto 8 encoders x 48 threads brigam por 32 CPUs
    threads_x264 = max(1, int(logicos // max(1, n)))
    info = dict(n=n, origem=origem, total_gb=round(total_gb, 1), livre_gb=round(livre_gb, 1),
                fisicos=fisicos, logicos=logicos, por_proc_gb=round(por, 2),
                teto_ram_gb=round(teto_ram, 1), por_ram=por_ram, por_cpu=por_cpu,
                threads_x264=threads_x264)
    return n, info


def linha_log(n, info, enc=None):
    s = ("render: %d processos (RAM %.1f GB livre de %.1f, CPU %d nucleos/%d threads)"
         % (n, info["livre_gb"], info["total_gb"], info["fisicos"], info["logicos"]))
    if enc:
        s += " | encoder %s" % enc
    if info.get("origem", "auto") != "auto":
        s += " | %s" % info["origem"]
    return s


def plano(pedido_proc=None, pedido_gpu=None):
    """Tudo de uma vez (o `render_par.py` e o `check.py` chamam isto)."""
    enc, einfo = escolhe_encoder(pedido_gpu)
    n, pinfo = plano_processos(pedido_proc, gpu=(enc != "libx264"))
    return dict(encoder=enc, encoder_info=einfo, processos=n, processos_info=pinfo, fps=fps(),
                linha=linha_log(n, pinfo, enc), gpu=descreve(enc, einfo))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    p = plano()
    if "--json" in sys.argv:
        print(json.dumps(p, ensure_ascii=False, indent=1))
    else:
        print("fps: %d" % p["fps"])
        print(p["gpu"])
        for t in p["encoder_info"].get("tentativas", []):
            print("  teste %-11s %s" % (t["encoder"], "ok" if t["ok"] else "FALHOU: " + t["motivo"]))
        print(p["linha"])
