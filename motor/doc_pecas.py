# DOC GERAL — our general web documentary style (mysteries, history, science, places): wide and calm, soft noir,
# real footage first. Ideas studied on mystery/history explainer channels, rebuilt in our own design:
# charcoal ground, a faint grid, archival photos in black & white, one colour per job — amber for the words that matter
# (written in Caveat, the hand of our Caderno style), teal for callouts and lines, coral for names, ivory for dates.
# Type: Inter ExtraBold (statements, numbers), Barlow Condensed (labels), Caveat (highlights), Courier Prime (dates,
# typed documents), EB Garamond (titles of documents and quotes). Motion: the shared runtime of our styles (webdoc_anim).
#   html(code, content=None, anim=False, plan=None) -> a 1920x1080 page
import base64
import io
import json
import os
import re
import sys
from pathlib import Path

from PIL import ImageFont

HERE = Path(__file__).resolve().parent
import base  # noqa: E402,F401  (the package's folders)
import webdoc_assets as WA  # noqa: E402
from webdoc_anim import RUNTIME  # noqa: E402

WA.IMG_DIRS.insert(0, base.ASSETS / "img")                            # this style's own example photos first

FONTS = base.FONTS
W, H = 1920, 1080
BG, IVORY, DIM, INK = "#0F1115", "#EFE9DD", "rgba(239,233,221,.62)", "#15130F"
AMBAR, PETRO, CORAL = "#F4B942", "#36C5B4", "#FF6F59"
OLD = "grayscale(1) contrast(1.08) brightness(.8)"            # archival: black & white
NEW = "saturate(.82) contrast(1.04) brightness(.88)"           # today: colour, a little quieter
MODE = {"anim": False, "plan": None}
LOC = "en-US"
PAPER, PAPER_INK = "#F3EFE6", "#1B1A17"            # light graph paper for charts and timelines (theme "dia")
# Themes: "dia" (default) — bright colour photos, light overlays, paper graphics, livelier accents;
#         "noite" — the darker look (archival B&W, heavy vignette) for sombre subjects.
THEMES = {
    "dia": {"bg": "#161A20", "bgc": "#222730", "old": "grayscale(1) contrast(1.06) brightness(.98)",
            "new": "saturate(1.08) contrast(1.04) brightness(1.02)", "dark": .42, "grain": .16, "vig": .26, "paper": True, "photo": "new",
            "amb": "#FFC23D", "pet": "#2FD3BE", "cor": "#FF6B57"},
    # "grafite" (Mac, 13/nov): the listicle look - graphite ground, orange accent, colour footage, light grain
    "grafite": {"bg": "#1B2026", "bgc": "#2B323B", "old": "grayscale(1) contrast(1.06) brightness(.95)",
                "new": "saturate(1.06) contrast(1.06) brightness(.98)", "dark": .55, "grain": .08, "vig": .34, "paper": False,
                "photo": "new", "amb": "#F7931E", "pet": "#FFB25B", "cor": "#FF6B57"},
    # "dossie" (Mac, 14/nov): the investigative documentary - graphite, red accent, quieter footage, cream paper labels
    "dossie": {"bg": "#141619", "bgc": "#22262B", "old": "grayscale(1) contrast(1.12) brightness(.85)",
               "new": "saturate(.62) contrast(1.1) brightness(.86)", "dark": .7, "grain": .2, "vig": .5, "paper": False,
               "photo": "new", "amb": "#D23B2E", "pet": "#EFE8D6", "cor": "#D23B2E"},
    # "casofile" (Mac, 14/dez): the true-crime reference - teal-black, gold + red, keywords on marker strokes (doc_pecas9)
    "casofile": {"bg": "#0A0F11", "bgc": "#142429", "old": "grayscale(1) contrast(1.14) brightness(.9)",
                 "new": "saturate(.66) contrast(1.1) brightness(.9)", "dark": .6, "grain": .16, "vig": .52, "paper": False,
                 "photo": "new", "amb": "#EBB437", "pet": "#F0E9D2", "cor": "#D0252F"},
    # "antigo" (Mac, 24/dez): the old-archive documentary - all black and white, warm black ground, amber marker (doc_pecas10)
    "antigo": {"bg": "#16130F", "bgc": "#241F18", "old": "grayscale(1) contrast(1.06) brightness(.96)",
               "new": "grayscale(1) contrast(1.06) brightness(.96)", "dark": .2, "grain": .11, "vig": .2, "paper": False,
               "photo": "new", "amb": "#E0A95B", "pet": "#EAE3D2", "cor": "#8E2F22"},
    # Mac (14/nov): more kinds of documentary
    "arquivo": {"bg": "#1C1712", "bgc": "#2C241B", "old": "sepia(.6) contrast(1.08) brightness(.9)",
                "new": "sepia(.38) saturate(.8) contrast(1.05) brightness(.92)", "dark": .6, "grain": .32, "vig": .58, "paper": True,
                "photo": "new", "amb": "#C9A227", "pet": "#E8DCC0", "cor": "#A2452E"},          # history: sepia, parchment, gold
    "natureza": {"bg": "#0F1A14", "bgc": "#1D2E24", "old": "grayscale(1) contrast(1.05)",
                 "new": "saturate(1.15) contrast(1.05) brightness(1.02)", "dark": .35, "grain": .06, "vig": .25, "paper": False,
                 "photo": "new", "amb": "#8BC34A", "pet": "#E8F0E0", "cor": "#F2A33A"},        # nature: vivid, clean, green
    "ciencia": {"bg": "#0A1020", "bgc": "#14203A", "old": "grayscale(1) contrast(1.1) brightness(.9)",
                "new": "saturate(1.05) contrast(1.06) brightness(.98)", "dark": .5, "grain": .05, "vig": .3, "paper": False,
                "photo": "new", "amb": "#29B6F6", "pet": "#B3E5FC", "cor": "#FF6B57"},          # science, space, tech: deep blue + cyan
    "noite": {"bg": "#0F1115", "bgc": "#171A20", "old": "grayscale(1) contrast(1.08) brightness(.8)",
              "new": "saturate(.82) contrast(1.04) brightness(.88)", "dark": 1.0, "grain": .32, "vig": .55, "paper": False, "photo": "old",
              "amb": "#F4B942", "pet": "#36C5B4", "cor": "#FF6F59"},
}
THEME = {}


def set_theme(name="dia"):
    """Switch the whole style between "dia" and "noite" (photo treatment, overlays, grain, paper graphics, accents)."""
    global BG, OLD, NEW, AMBAR, PETRO, CORAL
    t = THEMES[name]
    THEME.clear()
    THEME.update(t, name=name)
    BG, OLD, NEW, AMBAR, PETRO, CORAL = t["bg"], t["old"], t["new"], t["amb"], t["pet"], t["cor"]
    import os
    cor = os.environ.get("DOCGERAL_COR", "")                        # Mac (13/nov): the video's accent, chosen by the AI
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", cor):
        AMBAR = cor
        THEME["amb"] = cor


set_theme("dia")
FACES = {"Sans": ("Inter-ExtraBold.ttf", None), "Cond": ("BarlowCondensed-Bold.ttf", None), "Hand": ("Caveat.ttf", 700),
         "Mono": ("CourierPrime-Bold.ttf", None), "Doc": ("CourierPrime.ttf", None), "Ser": ("EB-Garamond.ttf", 600)}


def rgba(hex_, a):
    h = hex_.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"


def url(p):
    return Path(p).resolve().as_uri()


def pic(name):
    return url(WA.src(name))


def cut(name):
    return url(WA.cut_path(name))


def cfg(c, **d):
    d.update({k: v for k, v in (c or {}).items() if v is not None})
    return d


# languages that write 1,234.5 (the others write 1.234,5 on screen)
PONTO_DECIMAL = {"en", "ja", "zh", "ko", "he", "th", "hi", "bn", "ta", "te", "ur", "ms", "tl", "sw", "ga", "mt", "cy", "my",
                 "km", "lo", "ne", "si", "mn", "gu", "kn", "ml", "mr", "pa", "yo", "zu", "xh", "sn", "am"}


def num(v, dec=0):
    t = f"{v:,.{dec}f}"
    return t if LOC.split("-")[0] in PONTO_DECIMAL else t.replace(",", "§").replace(".", ",").replace("§", ".")


_F = {}


def tw(text, size, face="Sans"):
    if (face, size) not in _F:
        f = ImageFont.truetype(str(FONTS / FACES[face][0]), size)
        if FACES[face][1]:
            try:
                f.set_variation_by_axes([FACES[face][1]])
            except Exception:
                pass
        _F[(face, size)] = f
    return max(_F[(face, size)].getlength(re.sub(r"<[^>]+>", "", l)) for l in str(text).split("<br>"))


def fit(text, max_w, size, face="Sans", floor=22):
    while size > floor and tw(text, size, face) > max_w:
        size -= 2
    return size


def A(kind, t0=None, dur=None, **kw):
    t = f" data-t0='{t0}'" if t0 is not None else ""
    d = f" data-dur='{dur}'" if dur is not None else ""
    return f"data-a='{kind}'{t}{d} " + " ".join(f"data-{k.rstrip('_').replace('_', '-')}='{v}'" for k, v in kw.items() if v is not None)


def css():
    f = {k: url(FONTS / v[0]) for k, v in FACES.items()}
    return f"""
@font-face{{font-family:Sans;src:url('{f["Sans"]}')}}
@font-face{{font-family:Cond;src:url('{f["Cond"]}')}}
@font-face{{font-family:Hand;src:url('{f["Hand"]}');font-weight:400 700}}
@font-face{{font-family:Mono;src:url('{f["Mono"]}')}}
@font-face{{font-family:Doc;src:url('{f["Doc"]}')}}
@font-face{{font-family:Ser;src:url('{f["Ser"]}');font-weight:400 800}}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden;background:{BG}}}
.bgp{{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 40%,{THEME["bgc"]} 0%,{BG} 62%,#08090B 100%)}}
.sans{{position:absolute;font-family:Sans;color:{IVORY};line-height:1.08}}
.cond{{position:absolute;font-family:Cond;color:{DIM};letter-spacing:.08em;text-transform:uppercase;line-height:1.05}}
.hand{{font-family:Hand;font-weight:700}}
.mono{{position:absolute;font-family:Mono;color:{IVORY};line-height:1.25}}
.doc{{position:absolute;font-family:Doc;color:{INK};line-height:1.5}}
.ser{{position:absolute;font-family:Ser;font-weight:600;color:{IVORY};line-height:1.1}}
.full{{position:absolute;inset:0;overflow:hidden;background:#000}}
.full img,.card img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
.card{{position:absolute;overflow:hidden;background:#222}}
.grid{{position:absolute;inset:0;background-image:linear-gradient(rgba(239,233,221,.07) 1px,transparent 1px),
  linear-gradient(90deg,rgba(239,233,221,.07) 1px,transparent 1px);background-size:48px 48px}}
.hl{{display:inline-block;background:{AMBAR};color:{INK};border-radius:8px;padding:0 .22em .08em;margin:0 .06em;box-shadow:0 10px 30px -12px rgba(0,0,0,.7)}}
.tag{{position:absolute;font-family:Cond;text-transform:uppercase;letter-spacing:.06em;color:{PETRO};background:rgba(9,11,13,.86);
  border:2px solid rgba(239,233,221,.82);border-radius:10px;padding:6px 18px 5px;white-space:nowrap}}
#film{{position:absolute;inset:0;pointer-events:none;z-index:900}}
"""


def film():
    return (f"<div id='film'><svg width='1920' height='1080' style='position:absolute;inset:0;mix-blend-mode:overlay;opacity:{THEME['grain']}'>"
            "<filter id='gr'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' seed='3'/>"
            "<feColorMatrix values='0 0 0 0 .5  0 0 0 0 .5  0 0 0 0 .5  0 0 0 .5 0'/></filter><rect width='1920' height='1080' filter='url(#gr)'/></svg>"
            f"<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 58%,rgba(0,0,0,{THEME['vig']}) 100%)'></div></div>")


def paper_bg():
    """Light graph paper (theme "dia") for charts and timelines."""
    return (f"<div style='position:absolute;inset:0;background:{PAPER}'></div><div style='position:absolute;inset:0;background-image:"
            "linear-gradient(rgba(27,26,23,.09) 1px,transparent 1px),linear-gradient(90deg,rgba(27,26,23,.09) 1px,transparent 1px);"
            "background-size:48px 48px'></div><div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%,"
            "rgba(0,0,0,0) 60%,rgba(60,50,30,.18) 100%)'></div>")


_ALTA = {}
_IMG = re.compile(r"<img\b[^>]*>")
TOPO = "object-position:50% 22%;"


def _alta(u):
    """Is the photo behind this file URI standing up (height >= 0.9 x width)? Cached; unreadable = no."""
    if u not in _ALTA:
        try:
            from urllib.parse import unquote, urlparse
            from urllib.request import url2pathname
            from PIL import Image
            with Image.open(url2pathname(unquote(urlparse(u).path))) as im:
                w, h = im.size
            _ALTA[u] = h >= .9 * w
        except Exception:                                              # noqa: BLE001 - keeps the centre cut
            _ALTA[u] = False
    return _ALTA[u]


def _enquadra(body):
    """27/set (measured, 'Final 5min GPT'): object-fit:cover cuts in the CENTRE; on a bust or portrait standing up the
    centre is the chin and chest, and Giuseppe Fiorelli's face came out cut above the nose. A standing photo is cut from
    its top third (where faces are); wide photos and footage frames keep the centre."""
    def um(m):
        tag = m.group(0)
        s = re.search(r"src='(file:[^']+)'", tag)
        if "object-position" in tag or not s or not _alta(s.group(1)):
            return tag
        if "style='" in tag:
            return tag.replace("style='", "style='" + TOPO, 1)
        return tag[:-1] + f" style='{TOPO}'>"
    return _IMG.sub(um, body)


def _qr_code_overlay():
    """Generates QR code overlay HTML from DG_QR_CODE env var. Returns empty string if not configured.
    Features: glassmorphism frame, smart auto-positioning, native subscribe text, highlight on 'subscribe' mention.
    Modos: 'sempre' (padrão), 'final' (últimos 20%), 'narracao' (quando diz inscrever), 'intervalos' (a cada 2 min)."""
    qr_env = os.environ.get("DG_QR_CODE")
    if not qr_env or qr_env == "{}":
        return ""
    try:
        qr = json.loads(qr_env)
    except Exception:
        return ""
    if not qr.get("ativo") == "true":
        return ""
    handle = qr.get("handle", "").strip()
    if not handle:
        return ""
    # Build subscribe link
    import qr_canal                                              # 21/dez: @nome, nome, URL ou codigo UC...
    link = qr_canal.url(handle) or handle
    # Generate QR code as base64 PNG (high contrast for video)
    try:
        import qrcode
        qr_img = qrcode.make(link, box_size=8, border=3)
        buf = io.BytesIO()
        qr_img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()
        qr_data_uri = f"data:image/png;base64,{b64}"
    except Exception:
        return ""
    # Native "Subscribe" text by language
    lang = (LOC or "en-US").split("-")[0]
    txt_map = {
        "pt": "Inscreva-se no canal",
        "en": "Subscribe to channel",
        "es": "Suscríbete al canal",
        "fr": "Abonnez-vous à la chaîne",
        "de": "Kanal abonnieren",
        "it": "Iscriviti al canale",
        "ru": "Подпишись на канал",
        "ja": "チャンネル登録",
        "ko": "채널 구독",
        "zh": "订阅频道",
        "ar": "اشترك في القناة",
        "hi": "चैनल को सब्सक्राइब करें",
        "tr": "Kanalına abone ol",
        "pl": "Zasubskrybuj kanał",
    }
    texto = qr.get("texto_personalizado", "").strip() or txt_map.get(lang, "Subscribe to channel")
    # Size from config (clamped)
    size = qr.get("tamanho", "140")
    try:
        size_px = max(100, min(220, int(size)))
    except Exception:
        size_px = 140
    # QR code display size (smaller than frame)
    qr_display = max(80, min(180, size_px - 24))
    # Modo de exibição - fixo em "narracao" para ativar no "inscrever"
    modo = "narracao"

    # JS code with all braces escaped for Python f-string
    js_code = r"""
(function() {
  const SUB_WORDS = ['inscrever','subscribe','suscribir','abonner','abonnieren','iscriviti','подписать','登録','구독','订阅','اشترك','सब्सक्राइब','abone','subskrybовать'];
  const overlay = document.getElementById('qr-overlay');
  if (!overlay) return;

  const MODO = "{{MODO}}";
  const CTA_AGRESSIVA = "{{CTA_AGRESSIVA}}";
  const CTA_VALOR = "{{CTA_VALOR}}";
  const CTA_DESTAQUE = "{{CTA_DESTAQUE}}";
  let modoAtivo = true;
  let ctaAgressivaAtiva = false;
  let ctaTimeout = null;

  function checkModo() {
    if (MODO === "sempre") return true;
    if (MODO === "final") {
      // Show only in last 20% of video
      const video = document.querySelector('video') || document.querySelector('video[src]');
      if (!video) return true;
      const current = video.currentTime || 0;
      const duration = video.duration || 1;
      return (current / duration) >= 0.8;
    }
    if (MODO === "narracao") {
      // Show only when narrator says subscribe words
      return modoAtivo;
    }
    if (MODO === "intervalos") {
      // Show for 15s every 2 minutes
      const video = document.querySelector('video') || document.querySelector('video[src]');
      if (!video) return true;
      const current = video.currentTime || 0;
      const cycle = Math.floor(current / 120); // 2 min cycles
      const posInCycle = current - cycle * 120;
      return posInCycle < 15; // show for 15s
    }
    return true;
  }

  const overlay = document.getElementById('qr-overlay');
  if (!overlay) return;

  const CTA_AGRESSIVA_ATIVA = CTA_AGRESSIVA === "true";
  const CTA_VALOR_TEXTO = CTA_VALOR || "";
  const CTA_DESTAQUE_ATIVO = CTA_DESTAQUE === "true";

  let ctaAgressivaAtiva = false;
  let ctaTimeout = null;
  let ctaAgressivaElement = null;

  // --- CTA AGRESSIVA (MODO METRALHADORA) ---
  function ativarCtaAgressiva() {
    if (!CTA_AGRESSIVA_ATIVA || ctaAgressivaAtiva) return;

    ctaAgressivaAtiva = true;
    const frame = overlay.querySelector('.qr-frame');
    if (!frame) return;

    // Criar elemento de proposta de valor agressiva
    if (CTA_VALOR_TEXTO) {
      ctaAgressivaElement = document.createElement('div');
      ctaAgressivaElement.id = 'cta-agressiva-valor';
      ctaAgressivaElement.style.cssText = `
        position: absolute;
        top: -80px;
        left: 50%;
        transform: translateX(-50%);
        width: 90%;
        max-width: 600px;
        background: linear-gradient(135deg, rgba(255,215,0,0.95), rgba(255,185,73,0.95));
        color: #000;
        padding: 16px 24px;
        border-radius: 16px;
        font-size: clamp(18px, 3.5vw, 28px);
        font-weight: 900;
        text-align: center;
        text-shadow: 0 2px 4px rgba(255,255,255,0.5);
        box-shadow:
          0 8px 32px rgba(0,0,0,0.6),
          0 0 0 3px rgba(255,215,0,0.8),
          inset 0 1px 0 rgba(255,255,255,0.6);
        z-index: 10000;
        animation: ctaPulse 0.8s ease-out infinite alternate;
        pointer-events: none;
      `;
      ctaAgressivaElement.innerHTML = CTA_VALOR_TEXTO.replace(/\\n/g, '<br>');
      frame.parentNode.insertBefore(ctaAgressivaElement, frame);
    }

    // Estilos CSS para animação agressiva
    const style = document.createElement('style');
    style.id = 'cta-agressiva-styles';
    style.textContent = `
      @keyframes ctaPulse {
        0% { transform: translateX(-50%) scale(1); box-shadow: 0 8px 32px rgba(0,0,0,0.6), 0 0 0 3px rgba(255,215,0,0.8), inset 0 1px 0 rgba(255,255,255,0.6); }
        100% { transform: translateX(-50%) scale(1.02); box-shadow: 0 12px 48px rgba(0,0,0,0.7), 0 0 0 5px rgba(255,215,0,1), inset 0 1px 0 rgba(255,255,255,0.8); }
      }
      @keyframes ctaShake {
        0%, 100% { transform: translateX(-50%) translateX(0); }
        10%, 30%, 50%, 70%, 90% { transform: translateX(-50%) translateX(-8px); }
        20%, 40%, 60%, 80% { transform: translateX(-50%) translateX(8px); }
      }
      @keyframes ctaFadeIn {
        0% { opacity: 0; transform: translateX(-50%) translateY(20px) scale(0.9); }
        100% { opacity: 1; transform: translateX(-50%) translateY(0) scale(1); }
      }
      @keyframes ctaFadeOut {
        0% { opacity: 1; transform: translateX(-50%) translateY(0) scale(1); }
        100% { opacity: 0; transform: translateX(-50%) translateY(-20px) scale(0.9); }
      }
      #cta-agressiva-valor { animation: ctaFadeIn 0.4s cubic-bezier(0.34, 1.56, 0.64, 1), ctaPulse 0.8s ease-out infinite alternate 0.4s; }
      #cta-agressiva-valor.fade-out { animation: ctaFadeOut 0.3s ease-in forwards; }
    `;
    document.head.appendChild(style);

    // Aplicar destaque extremo no QR Code
    const frameEl = overlay.querySelector('.qr-frame');
    if (frameEl) {
      frameEl.style.transition = 'all 0.3s cubic-bezier(0.34, 1.56, 0.64, 1)';
      frameEl.style.transform = 'scale(1.15)';
      frameEl.style.boxShadow = '0 20px 60px rgba(0,0,0,0.7), 0 0 0 6px rgba(255,215,0,0.9), inset 0 2px 0 rgba(255,255,255,0.5)';
      frameEl.style.zIndex = '99999';
    }

    // Overlay de fundo escuro 80%
    const bgOverlay = document.createElement('div');
    bgOverlay.id = 'cta-agressiva-bg';
    bgOverlay.style.cssText = `
      position: fixed;
      inset: 0;
      background: rgba(0,0,0,0.8);
      z-index: 99998;
      pointer-events: none;
      opacity: 0;
      transition: opacity 0.3s ease;
    `;
    document.body.appendChild(bgOverlay);
    requestAnimationFrame(() => { bgOverlay.style.opacity = '1'; });

    // Shake na entrada
    const overlayEl = document.getElementById('qr-overlay');
    if (overlayEl) {
      overlayEl.style.animation = 'ctaShake 0.5s cubic-bezier(0.36, 0.07, 0.19, 0.97)';
    }

    // Auto-desativar após 4 segundos
    ctaTimeout = setTimeout(desativarCtaAgressiva, 4000);
  }

  function desativarCtaAgressiva() {
    if (!ctaAgressivaAtiva) return;
    ctaAgressivaAtiva = false;

    if (ctaTimeout) { clearTimeout(ctaTimeout); ctaTimeout = null; }

    // Fade out proposta de valor
    const ctaEl = document.getElementById('cta-agressiva-valor');
    if (ctaEl) {
      ctaEl.classList.add('fade-out');
      setTimeout(() => { if (ctaEl.parentNode) ctaEl.remove(); }, 300);
    }

    // Remove estilos
    const styleEl = document.getElementById('cta-agressiva-styles');
    if (styleEl) styleEl.remove();

    // Restaura QR Code
    const frameEl = overlay.querySelector('.qr-frame');
    if (frameEl) {
      frameEl.style.transition = 'all 0.4s cubic-bezier(0.25, 0.46, 0.45, 0.94)';
      frameEl.style.transform = 'scale(1)';
      frameEl.style.boxShadow = '';
      frameEl.style.zIndex = '';
    }

    // Remove background overlay
    const bgOverlay = document.getElementById('cta-agressiva-bg');
    if (bgOverlay) {
      bgOverlay.style.opacity = '0';
      setTimeout(() => { if (bgOverlay.parentNode) bgOverlay.remove(); }, 300);
    }

    // Remove shake
    const overlayEl = document.getElementById('qr-overlay');
    if (overlayEl) {
      overlayEl.style.animation = '';
    }

    // Remove styles
    const styleEl = document.getElementById('cta-agressiva-styles');
    if (styleEl) styleEl.remove();

    // Remove background overlay element
    const bgOverlayEl = document.getElementById('cta-agressiva-bg');
    if (bgOverlayEl) bgOverlayEl.remove();

    ctaAgressivaAtiva = false;
  }

  const overlay = document.getElementById('qr-overlay');
  if (!overlay) return;

  const MODO = "{{MODO}}";
  let modoAtivo = true;

  function checkModo() {
    if (MODO === "sempre") return true;
    if (MODO === "final") {
      const video = document.querySelector('video') || document.querySelector('video[src]');
      if (!video) return true;
      const current = video.currentTime || 0;
      const duration = video.duration || 1;
      return (current / duration) >= 0.8;
    }
    if (MODO === "narracao") {
      return modoAtivo;
    }
    if (MODO === "intervalos") {
      const video = document.querySelector('video') || document.querySelector('video[src]');
      if (!video) return true;
      const current = video.currentTime || 0;
      const cycle = Math.floor(current / 120);
      const posInCycle = current - cycle * 120;
      return posInCycle < 15;
    }
    return true;
  }

  const overlay = document.getElementById('qr-overlay');
  if (!overlay) return;

  const MODO = "{{MODO}}";
  let modoAtivo = true;

  // --- SMART AUTO-POSITIONING ---
  function computeBestCorner() {
    const W = window.innerWidth || 1920;
    const H = window.innerHeight || 1080;
    const frame = overlay.querySelector('.qr-frame');
    if (!frame) return 'br';
    const fw = frame.offsetWidth || {{SIZE_PX}};
    const fh = frame.offsetHeight || {{SIZE_PX}} + 60;

    // Areas to AVOID (with margins)
    const avoid = [];

    // 1. YouTube safe area (bottom 100px for controls, sides 5%)
    avoid.push({x1:0, y1:H-100, x2:W, y2:H});
    avoid.push({x1:0, y1:0, x2:W*0.05, y2:H});
    avoid.push({x1:W*0.95, y1:0, x2:W, y2:H});

    // 2. Captions
    const captions = document.querySelector('.cap') || document.querySelector('[class*="caption"]') || document.querySelector('.legenda');
    if (captions) {
      const r = captions.getBoundingClientRect();
      avoid.push({x1:r.left-40, y1:r.top-20, x2:r.right+40, y2:r.bottom+20});
    }

    // 3. FONTE line
    const fonte = document.querySelector('[style*="fonte"]') || document.querySelector('.fonte-rodape');
    if (fonte) {
      const r = fonte.getBoundingClientRect();
      avoid.push({x1:r.left-30, y1:r.top-15, x2:r.right+30, y2:r.bottom+15});
    }

    // 4. Credit/channel badge
    const credit = document.querySelector('.credit') || document.querySelector('[class*="credit"]');
    if (credit) {
      const r = credit.getBoundingClientRect();
      avoid.push({x1:r.left-30, y1:r.top-15, x2:r.right+30, y2:r.bottom+15});
    }

    // 5. Any fixed UI elements
    document.querySelectorAll('[style*="position:fixed"],[style*="position:absolute"]').forEach(el => {
      const r = el.getBoundingClientRect();
      if (r.width > 50 && r.height > 20 && (r.top < 120 || r.bottom > H-120 || r.left < 120 || r.right > W-120)) {
        avoid.push({x1:r.left-20, y1:r.top-20, x2:r.right+20, y2:r.bottom+20});
      }
    });

    // Score each corner (lower = better)
    const margin = 48;
    const corners = {
      tl: {x:margin, y:margin},
      tr: {x:W-fw-margin, y:margin},
      bl: {x:margin, y:H-fh-margin},
      br: {x:W-fw-margin, y:H-fh-margin}
    };

    let best = 'br', bestScore = Infinity;
    for (const [k,pos] of Object.entries(corners)) {
      let score = 0;
      for (const a of avoid) {
        const overlapX = Math.max(0, Math.min(pos.x+fw, a.x2) - Math.max(pos.x, a.x1));
        const overlapY = Math.max(0, Math.min(pos.y+fh, a.y2) - Math.max(pos.y, a.y1));
        if (overlapX > 0 && overlapY > 0) {
          score += overlapX * overlapY * 10;
        }
        const cx = pos.x + fw/2, cy = pos.y + fh/2;
        const ax = (a.x1 + a.x2)/2, ay = (a.y1 + a.y2)/2;
        const dist = Math.hypot(cx-ax, cy-ay);
        score += Math.max(0, 300-dist) * 0.5;
      }
      if (k.startsWith('b')) score *= 0.85;
      if (score < bestScore) { bestScore = score; best = k; }
    }
    return best;
  }

  function applyPosition(corner) {
    overlay.classList.remove('qr-pos-tl','qr-pos-tr','qr-pos-bl','qr-pos-br');
    overlay.classList.add('qr-pos-' + corner);
  }

  // Initial positioning
  requestAnimationFrame(function() {
    const best = computeBestCorner();
    applyPosition(best);
    overlay.style.opacity = '1';
  });

  // Recompute on resize/orientation
  let resizeTO;
  window.addEventListener('resize', function() {
    clearTimeout(resizeTO);
    resizeTO = setTimeout(function() {
      const best = computeBestCorner();
      applyPosition(best);
    }, 150);
  });

  // --- HIGHLIGHT ON "SUBSCRIBE" MENTION ---
  let highlightTO;
  function checkNarration() {
    const txt = document.body.innerText.toLowerCase();
    const hit = SUB_WORDS.some(function(w) { return txt.includes(w); });
    if (hit) {
      modoAtivo = true;
      if (CTA_AGRESSIVA_ATIVA && !ctaAgressivaAtiva) {
        ativarCtaAgressiva();
      } else {
        overlay.style.transform = 'scale(1.12)';
        overlay.style.boxShadow = '0 12px 48px rgba(0,0,0,.55),0 0 0 4px rgba(255,215,0,.4)';
        clearTimeout(highlightTO);
        highlightTO = setTimeout(function() {
          overlay.style.transform = 'scale(1)';
          overlay.style.boxShadow = '';
        }, 2500);
      }
    }
  }

  const obs = new MutationObserver(function() { checkNarration(); });
  obs.observe(document.body, {childList:true, subtree:true, characterData:true});
  setInterval(checkNarration, 800);

  // --- MODALIDADE DE EXIBIÇÃO ---
  function checkModoVisibility() {
    if (!checkModo()) {
      overlay.style.opacity = '0';
      overlay.style.pointerEvents = 'none';
    } else {
      overlay.style.opacity = '1';
      overlay.style.pointerEvents = 'none';
    }
  }
  setInterval(checkModoVisibility, 500);

})();
"""

    # Replace placeholders in JS
    js_code = js_code.replace("{{SIZE_PX}}", str(size_px))
    js_code = js_code.replace("{{SIZE_PX_60}}", str(size_px + 60))
    js_code = js_code.replace("{{MODO}}", modo)
    js_code = js_code.replace("{{CTA_AGRESSIVA}}", qr.get("cta_agressiva", "false"))
    js_code = js_code.replace("{{CTA_DESTAQUE}}", qr.get("cta_destaque", "false"))

    # Build overlay HTML with glassmorphism frame
    return f"""
<div id='qr-overlay' class='qr-auto-pos' style='position:fixed;z-index:9999;pointer-events:none;font-family:Inter,sans-serif;transition:transform .4s cubic-bezier(.2,.8,.2,1),opacity .4s,box-shadow .4s;opacity:0'>
  <div class='qr-frame' style='
    display:flex;flex-direction:column;align-items:center;gap:10px;
    padding:16px 18px 14px;
    background:linear-gradient(135deg,rgba(255,255,255,.18),rgba(255,255,255,.06));
    backdrop-filter:blur(18px) saturate(150%);
    -webkit-backdrop-filter:blur(18px) saturate(150%);
    border:1px solid rgba(255,255,255,.25);
    border-radius:22px;
    box-shadow:
      0 8px 32px rgba(0,0,0,.45),
      0 2px 8px rgba(0,0,0,.3),
      inset 0 1px 0 rgba(255,255,255,.3),
      inset 0 -1px 0 rgba(0,0,0,.15);
    /* No min-width - let content dictate size, cap at reasonable max */
    max-width:90vw;
  '>
    <!-- QR Code container - prevents clipping -->
    <div style='
      display:flex;align-items:center;justify-content:center;
      width:{qr_display}px;height:{qr_display}px;
      background:#fff;border-radius:14px;
      box-shadow:
        inset 0 0 0 1px rgba(0,0,0,.06),
        0 4px 16px rgba(0,0,0,.25),
        0 0 0 2px rgba(255,255,255,.15);
      flex-shrink:0; /* QR never shrinks */
    '>
      <img src='{qr_data_uri}' width='{qr_display-8}' height='{qr_display-8}' style='display:block'
           alt='QR Code para inscrição'>
    </div>
    <!-- Subscribe text - larger, prominent -->
    <div style='
      color:#fff;font-size:clamp(15px,3.2vw,20px);font-weight:700;letter-spacing:.02em;
      text-shadow:0 2px 10px rgba(0,0,0,.9),0 0 2px rgba(0,0,0,.8);
      line-height:1.2;text-align:center;
      max-width:100%;word-break:keep-all;overflow-wrap:anywhere;
    '>{texto}</div>
    <!-- Subtle pulse ring (CSS animation) -->
    <div class='qr-pulse' style='
      position:absolute;inset:-8px;border-radius:26px;
      border:2px solid rgba(255,255,255,.35);
      opacity:0;animation:qrPulse 3s ease-out infinite;
      pointer-events:none;
    '></div>
  </div>
</div>
<style>
@keyframes qrPulse {{
  0% {{transform:scale(1);opacity:.4}}
  70% {{transform:scale(1.08);opacity:0}}
  100% {{transform:scale(1.08);opacity:0}}
}}
.qr-auto-pos {{
  /* Default: bottom-right (will be overridden by JS) */
  bottom:72px;right:72px;
}}
/* Smart positioning classes applied by JS */
.qr-pos-bl {{bottom:72px;left:72px;right:auto;top:auto}}
.qr-pos-br {{bottom:72px;right:72px;left:auto;top:auto}}
.qr-pos-tl {{top:72px;left:72px;right:auto;bottom:auto}}
.qr-pos-tr {{top:72px;right:72px;left:auto;bottom:auto}}
/* Reduced motion */
@media (prefers-reduced-motion:reduce) {{
  .qr-pulse {{animation:none}}
  .qr-auto-pos {{transition:none}}
}}
/* High contrast mode */
@media (prefers-contrast:more) {{
  .qr-frame {{border-width:2px;border-color:rgba(255,255,255,.5)}}
  .qr-frame img {{box-shadow:inset 0 0 0 2px #000}}
}}
/* Ensure frame contains everything properly */
.qr-frame{{position:relative;overflow:visible}}
</style>
<script>
{js_code}
</script>
"""


def page(body, exit=True):
    body = _enquadra(body)
    run = ""
    if MODE["anim"]:
        run = (f"<script>window.PLAN={json.dumps(MODE['plan'], ensure_ascii=False)}</script>" if MODE["plan"] else "") + RUNTIME
    run = f"<script>window.LOC='{LOC}'</script>" + run
    ex = " data-exit='blur'" if exit else ""
    qr_overlay = _qr_code_overlay()
    return (f"<html><head><meta charset='utf-8'><style>{css()}</style></head><body{ex}><div class='bgp'></div>"
            f"<div id='cam' style='position:absolute;inset:0'>{body}</div>{qr_overlay}{film()}{run}</body></html>")


PIECES = {}


def piece(code, title):
    def deco(fn):
        PIECES[code] = (title, fn)
        return fn
    return deco


def html(code, content=None, anim=False, plan=None):
    MODE["anim"], MODE["plan"] = anim, plan
    return PIECES[code][1](content)


CLIPBG = {"v": None}       # (frames dir, count): the engine sets it so a piece plays real footage where its photo would be
VHS = {"layer": ""}        # the engine's VHS line layer, laid over footage only (photos and graphics stay clean)


def photo_full(name, grade=None, dark=.45, z=1.08, px=-24, py=-8, blur=0, t0=.02):
    grade, dark = grade or (NEW if THEME["photo"] == "new" else OLD), dark * THEME["dark"]      # colour by day, B&W by night
    f = f"filter:{grade}{f' blur({blur}px)' if blur else ''};"
    src = f"class='kb' src='{pic(name)}'"
    layer = ""
    if CLIPBG["v"]:
        d, n = CLIPBG["v"]
        src = f"class='kb vid' data-dir='{d.as_uri()}/' data-n='{n}' src='{(d / '0001.jpg').as_uri()}'"
        if VHS["layer"]:                                  # taped footage: its colour is the tape's, and the lines go over it
            f, layer = (f"filter:blur({blur}px);" if blur else ""), VHS["layer"]
    return (f"<div class='full' {A('focus', t0, 1.0)}><img data-z='{z}' data-px='{px}' data-py='{py}' {src} style='{f}'></div>"
            f"{layer}<div style='position:absolute;inset:0;background:rgba(10,12,15,{dark})'></div>")


def print_photo(name, x, y, w, h, t0=.1, grade=None, rot=0, border=10, kind="pop2", say=None, z=1.06):
    """A photo printed with a white border (the archival print)."""
    grade = grade or (NEW if THEME["photo"] == "new" else OLD)
    return (f"<div {A(kind, t0, .55, say=say, bt=f'rotate({rot}deg)')} style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;"
            f"background:#F4F1EA;padding:{border}px;box-shadow:0 40px 80px -24px rgba(0,0,0,.95)'>"
            f"<div style='position:relative;width:100%;height:100%;overflow:hidden'><img class='kb' data-z='{z}' src='{pic(name)}' "
            f"style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{grade}'></div></div>")


def words(parts, x, y, size, max_w, t0=.3, step=.28, align="left", color=IVORY):
    """A statement word group by word group; parts = [(text, highlighted?)]. Highlights: amber box, Caveat."""
    out, k = "", 0
    for text, hl in parts:
        if hl:
            out += (f"<span class='hl hand' {A('pop2', round(t0 + k * step, 2), .45, say=text)} style='font-size:{size * 1.12:.0f}px;"
                    f"line-height:1.15'>{text}</span> ")
        else:
            out += (f"<span {A('rise', round(t0 + k * step, 2), .5, say=text)} style='display:inline-block;margin:0 .08em'>{text}</span> ")
        k += 1
    return (f"<div class='sans' style='left:{x}px;top:{y}px;width:{max_w}px;font-size:{size}px;text-align:{align};color:{color};"
            f"line-height:1.42'>{out}</div>")


# ── A · statements ───────────────────────────────────────────────────────────────────────────────────
@piece("K1", "Frase com destaque")
def k1(c):
    c = cfg(c, img="doc_moai", parts=[("The", False), ("official story", True), ("leaves out", False), ("the hard part.", True)],
            size=96, grid=True)
    body = photo_full(c["img"], dark=.5) + ("<div class='grid'></div>" if c["grid"] else "")
    body += words(c["parts"], 130, 330, c["size"], 1500)
    return page(body)


@piece("K2", "Pergunta em caixa")
def k2(c):
    c = cfg(c, kicker="THE REAL QUESTION", q="So how did they<br>move them?", img="doc_moai")
    body = (photo_full(c["img"], dark=.72, blur=8) if c["img"] else "") + "<div class='grid'></div>"
    lines = c["q"].split("<br>")
    s = min(fit(l, 1500, 104) for l in lines)
    body += (f"<div class='cond' {A('rise', .15)} style='left:0;width:{W}px;top:{540 - len(lines) * s * .72 - 70:.0f}px;text-align:center;font-size:30px;"
             f"color:{AMBAR};letter-spacing:.2em'>{c['kicker']}</div>")
    for k, l in enumerate(lines):
        body += (f"<div style='position:absolute;left:0;width:{W}px;top:{540 - len(lines) * s * .72 + k * s * 1.3:.0f}px;text-align:center'>"
                 f"<span class='sans' {A('pop2', round(.4 + k * .25, 2), .5, say=l)} style='position:relative;display:inline-block;background:{AMBAR};"
                 f"color:{INK};font-size:{s}px;padding:6px 30px 12px;border-radius:12px'>{l}</span></div>")
    return page(body)


@piece("K3", "Título de seção")
def k3(c):
    c = cfg(c, n="PART II", title="The walking statues", img="doc_moai")
    body = photo_full(c["img"], dark=.78, blur=6) + "<div class='grid'></div>"
    s = fit(c["title"].upper(), 1500, 130)
    body += (f"<div class='cond' {A('rise', .2)} style='left:0;width:{W}px;top:{430 - s * .5:.0f}px;text-align:center;font-size:34px;color:{AMBAR};"
             f"letter-spacing:.3em'>{c['n']}</div>"
             f"<div class='sans' {A('rise', .45, .8, say=c['title'])} style='left:0;width:{W}px;top:{480 - s * .5:.0f}px;text-align:center;font-size:{s}px;"
             f"letter-spacing:.02em'>{c['title'].upper()}</div>"
             f"<div {A('wipe', .9, .7)} style='position:absolute;left:{W // 2 - 70}px;top:{510 + s * .62:.0f}px;width:140px;height:5px;background:{PETRO}'></div>")
    return page(body)


@piece("K4", "Lista com marcadores")
def k4(c):
    c = cfg(c, title="WHAT WE KNOW ABOUT THE MOAI", img="doc_moai",
            items=["Nearly 900 were carved", "Most came from one quarry: Rano Raraku", "The tallest ever erected: ~10 m",
                   "Many may have been “walked” upright"])
    body = photo_full(c["img"], dark=.72, blur=10)
    body += (f"<div class='cond' {A('rise', .15)} style='left:170px;top:250px;font-size:34px;color:{AMBAR};letter-spacing:.18em'>{c['title']}</div>"
             f"<div {A('wipe', .3, .6)} style='position:absolute;left:172px;top:300px;width:110px;height:4px;background:{AMBAR}'></div>")
    for k, it in enumerate(c["items"][:6]):
        y = 350 + k * 104
        t0 = round(.6 + k * .45, 2)
        body += (f"<div {A('move', t0, .6, dx=-60, say=it)} style='position:absolute;left:170px;top:{y}px;display:flex;align-items:center;gap:26px'>"
                 f"<span style='width:18px;height:18px;background:{PETRO};transform:rotate(45deg);box-shadow:0 0 16px {rgba(PETRO, .6)}'></span>"
                 f"<span class='sans' style='position:static;font-size:{fit(it, 1400, 56)}px'>{it}</span></div>")
    return page(body)


# ── B · who, when ────────────────────────────────────────────────────────────────────────────────────
@piece("K5", "Nome e função")
def k5(c):
    c = cfg(c, img="doc_gobekli", name="Klaus Schmidt", role="Led the Göbekli Tepe excavations", years="1995 – 2014", grade=NEW)
    body = photo_full(c["img"], grade=c["grade"], dark=.2)
    body += ("<div style='position:absolute;left:0;right:0;bottom:0;height:420px;background:linear-gradient(180deg,rgba(8,9,11,0),rgba(8,9,11,.82))'></div>"
             f"<div {A('wipeup', .3, .5)} style='position:absolute;left:120px;top:760px;width:9px;height:150px;background:{CORAL}'></div>"
             f"<div class='sans' {A('move', .45, .6, dx=-50, say=c['name'])} style='left:156px;top:752px;font-size:{fit(c['name'], 1300, 76)}px'>{c['name']}</div>"
             f"<div class='cond' {A('move', .7, .6, dx=-50)} style='left:158px;top:848px;font-size:36px;color:{IVORY}'>{c['role']}"
             f"<span style='color:{DIM}'>&nbsp;&nbsp;·&nbsp;&nbsp;{c['years']}</span></div>")
    return page(body)


@piece("K6", "Data e evento")
def k6(c):
    c = cfg(c, img="doc_machu", date="JULY 24, 1911", event="Hiram Bingham reaches Machu Picchu", grade=NEW)
    body = photo_full(c["img"], grade=c["grade"], dark=.35)
    body += ("<div style='position:absolute;left:0;right:0;bottom:0;height:420px;background:linear-gradient(180deg,rgba(8,9,11,0),rgba(8,9,11,.8))'></div>"
             f"<div {A('wipe', .3, .6)} style='position:absolute;left:122px;top:770px;width:120px;height:4px;background:{PETRO}'></div>"
             f"<div class='mono' {A('type', .6, .8, say=c['date'])} style='left:120px;top:790px;font-size:62px;letter-spacing:.04em'>{c['date']}</div>"
             f"<div class='sans' {A('rise', 1.3)} style='left:122px;top:878px;font-size:{fit(c['event'], 1500, 42)}px;color:{DIM}'>{c['event']}</div>")
    return page(body)


# ── C · photos and footage ───────────────────────────────────────────────────────────────────────────
@piece("K7", "Foto emoldurada + legenda")
def k7(c):
    c = cfg(c, img="doc_chichen", label="EL CASTILLO", sub="Chichén Itzá, Mexico", grade=NEW)
    body = "<div class='grid' style='opacity:.6'></div>" + print_photo(c["img"], 330, 90, 1260, 720, .1, c["grade"])
    body += (f"<div style='position:absolute;left:0;width:{W}px;top:866px;text-align:center'>"
             f"<span class='cond' {A('rise', .6, say=c['label'])} style='position:relative;display:inline-block;font-size:64px;color:{IVORY};letter-spacing:.06em'>"
             f"<span style='display:inline-block;width:16px;height:16px;border-radius:50%;background:{PETRO};margin:0 18px 10px 0;"
             f"box-shadow:0 0 14px {PETRO}'></span>{c['label']}</span></div>"
             f"<div class='mono' {A('fade', 1.0)} style='left:0;width:{W}px;top:950px;text-align:center;font-size:26px;color:{DIM}'>{c['sub']}</div>")
    return page(body)


@piece("K8", "Fotos empilhadas")
def k8(c):
    c = cfg(c, imgs=[("doc_giza", "GIZA"), ("doc_chichen", "CHICHÉN ITZÁ"), ("doc_machu", "MACHU PICCHU")], grade=NEW)
    body = photo_full(c["imgs"][0][0], dark=.8, blur=14) + "<div class='grid' style='opacity:.5'></div>"
    spots = [(170, 190, -4), (690, 150, 2), (1210, 210, -2)]
    for k, ((img, lab), (x, y, r)) in enumerate(zip(c["imgs"][:3], spots)):
        t0 = round(.2 + k * .45, 2)
        body += (print_photo(img, x, y, 560, 420, t0, c["grade"], r, 12, "cardup") +
                 f"<div class='cond' {A('rise', round(t0 + .4, 2), say=lab)} style='left:{x}px;width:560px;top:{y + 450}px;text-align:center;font-size:48px;"
                 f"color:{IVORY}'>{lab}</div>")
    return page(body)


@piece("K9", "Tela dividida")
def k9(c):
    c = cfg(c, left=("doc_ruins_top", "FROM ABOVE", NEW), right=("doc_dig", "UP CLOSE", NEW))
    body = ""
    for k, ((img, lab, grade), x) in enumerate(((c["left"], 0), (c["right"], 963))):
        t0 = round(.1 + k * .35, 2)
        body += (f"<div class='card' {A('move', t0, .7, dx=(-120 if k == 0 else 120))} style='left:{x}px;top:0;width:957px;height:1080px'>"
                 f"<img class='kb' data-z='1.07' src='{pic(img)}' style='filter:{grade}'>"
                 "<div style='position:absolute;left:0;right:0;top:0;height:260px;background:linear-gradient(180deg,rgba(8,9,11,.75),rgba(8,9,11,0))'></div></div>"
                 f"<div {A('rise', round(t0 + .4, 2), say=lab)} style='position:absolute;left:{x + 60}px;top:60px;display:flex;align-items:center;gap:16px'>"
                 f"<span style='width:6px;height:44px;background:{AMBAR if k else PETRO}'></span>"
                 f"<span class='cond' style='position:static;font-size:48px;color:{IVORY}'>{lab}</span></div>")
    body += f"<div {A('wipeup', .5, .6)} style='position:absolute;left:957px;top:0;width:6px;height:1080px;background:{BG}'></div>"
    return page(body)


@piece("K10", "Rótulos com linhas (objeto recortado)")
def k10(c):
    c = cfg(c, img="doc_giza", glow=PETRO, grade=NEW,
            labels=[("~146 M TALL, ORIGINALLY", (0.465, 0.2), (1180, 110)), ("~2.3 MILLION BLOCKS", (0.36, 0.5), (140, 250)),
                    ("BUILT c. 2560 BC", (0.6, 0.64), (1260, 880))])
    body = (f"<div style='position:absolute;inset:0;background:radial-gradient(ellipse at 50% 55%,{rgba(c['glow'], .22)} 0%,rgba(10,20,20,.2) 40%,{BG} 75%)'></div>"
            f"<div class='full' style='background:transparent;opacity:.16;filter:blur(18px)'><img src='{pic(c['img'])}' style='filter:{c['grade']};transform:scale(1.25)'></div>"
            f"<div {A('focus', .05, .9)} style='position:absolute;inset:0'><img class='kb' data-z='1.04' src='{cut(c['img'])}' "
            f"style='position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:{c['grade']} drop-shadow(0 30px 40px rgba(0,0,0,.8))'></div>")
    svg = ""
    for k, (text, (nx, ny), (lx, ly)) in enumerate(c["labels"]):
        dx, dy = nx * W, ny * H
        t0 = round(.9 + k * .8, 2)
        s = 48
        bw = tw(text, s, "Cond") * 1.08 + 40
        ex = lx if lx > dx else lx + bw            # the line reaches the label's near edge
        ey = ly + 26
        svg += (f"<path id='ln{k}' {A('draw', None, .6)} data-follow='dt{k}' data-gap='.25' d='M{dx:.0f} {dy:.0f} L{dx:.0f} {ey:.0f} L{ex:.0f} {ey:.0f}' "
                f"fill='none' stroke='{c['glow']}' stroke-width='2.5' style='filter:drop-shadow(0 0 6px {c['glow']})'/>")
        body += (f"<div id='dt{k}' {A('pop2', t0, .4, say=text)} style='position:absolute;left:{dx - 9:.0f}px;top:{dy - 9:.0f}px;width:18px;height:18px;"
                 f"border-radius:50%;background:{c['glow']};box-shadow:0 0 0 6px {rgba(c['glow'], .25)},0 0 22px {c['glow']};z-index:6'></div>"
                 f"<div class='tag' {A('pop2', None, .45)} data-follow='dt{k}' data-gap='.75' style='left:{lx}px;top:{ly}px;font-size:{s}px;z-index:7'>{text}</div>")
    body += f"<svg width='1920' height='1080' style='position:absolute;left:0;top:0;z-index:5'>{svg}</svg>"
    return page(body)


# ── D · numbers ──────────────────────────────────────────────────────────────────────────────────────
@piece("K11", "Número em caixa")
def k11(c):
    c = cfg(c, img="doc_giza", to=2.3, dec=None, suf=" MILLION", sub="blocks in the Great Pyramid, by one estimate", grade=NEW)
    if c["dec"] is None:                          # decimals only when the number has them: 2.3 -> 1, 10,889 -> 0
        c["dec"] = 0 if float(c["to"]).is_integer() else min(2, len(str(c["to"]).split(".")[1]))
    body = photo_full(c["img"], grade=c["grade"], dark=.5) + "<div class='grid' style='opacity:.6'></div>"
    txt = f"{num(c['to'], c.get('dec') or 0)}{c['suf']}"
    s = fit(txt, 1300, 150)
    body += (f"<div style='position:absolute;left:0;width:{W}px;top:{470 - s * .6:.0f}px;text-align:center'>"
             f"<span {A('pop2', .3, .5)} style='display:inline-block;background:{AMBAR};border-radius:14px;padding:8px 40px 18px;"
             f"box-shadow:0 30px 60px -20px rgba(0,0,0,.8)'><span class='sans' {A('count', .4, 1.4, to=c['to'], suf=c['suf'], dec=c.get('dec'))} "
             f"style='position:relative;color:{INK};font-size:{s}px'>{txt}</span></span></div>"
             f"<div class='sans' {A('rise', 1.2)} style='left:0;width:{W}px;top:{520 + s * .75:.0f}px;text-align:center;font-size:46px'>{c['sub']}</div>")
    return page(body)


@piece("K12", "Contador com anel")
def k12(c):
    c = cfg(c, to=887, pre="", suf="", label="MOAI DOCUMENTED ON RAPA NUI", img="doc_moai")
    body = photo_full(c["img"], dark=.82, blur=12) + "<div class='grid' style='opacity:.5'></div>"
    r = 250
    txt = f"{c['pre']}{num(c['to'])}{c['suf']}"
    fs = fit(txt, 2 * r * .78, 150)
    body += (f"<svg width='1920' height='1080' style='position:absolute;left:0;top:0'>"
             f"<circle cx='960' cy='470' r='{r}' fill='none' stroke='rgba(239,233,221,.12)' stroke-width='10'/>"
             f"<path {A('draw', .2, 1.6)} d='M960 {470 - r} A{r} {r} 0 1 1 {959.9} {470 - r}' fill='none' stroke='{PETRO}' stroke-width='10' "
             f"stroke-linecap='round' style='filter:drop-shadow(0 0 10px {PETRO})'/></svg>"
             f"<div class='sans' {A('count', .3, 1.6, to=c['to'], pre=c['pre'], suf=c['suf'])} style='left:0;width:{W}px;top:{470 - fs * .56:.0f}px;"
             f"text-align:center;font-size:{fs}px'>{txt}</div>"
             f"<div class='cond' {A('rise', 1.5)} style='left:0;width:{W}px;top:790px;text-align:center;font-size:44px;color:{IVORY};letter-spacing:.14em'>"
             f"{c['label']}</div>")
    return page(body)


@piece("K13", "Gráfico de linha em grade")
def k13(c):
    c = cfg(c, title="Brazil's population", sub="census, millions", pts=[(1950, 51.9), (1970, 93.1), (1991, 146.8), (2010, 190.8), (2022, 203.1)], hot=-1)
    pts = c["pts"]
    gx0, gx1, gy0, gy1 = 260, 1660, 860, 300
    xs = [p[0] for p in pts]
    top = max(p[1] for p in pts) * 1.12
    fx = lambda v: gx0 + (v - xs[0]) / max(1, xs[-1] - xs[0]) * (gx1 - gx0)
    fy = lambda v: gy0 - v / top * (gy0 - gy1)
    XY = [(fx(x), fy(y)) for x, y in pts]
    d = "M" + " L".join(f"{x:.0f} {y:.0f}" for x, y in XY)
    D = 2.0
    pp = THEME["paper"]
    fg, dim, ln = (PAPER_INK, "rgba(27,26,23,.6)", "#E0930F") if pp else (IVORY, DIM, AMBAR)
    body = ((paper_bg() if pp else "<div class='grid'></div>") +
            f"<div class='sans' {A('rise', .1)} style='left:{gx0}px;top:130px;font-size:64px;color:{fg}'>{c['title']}</div>"
            f"<div class='cond' {A('rise', .3)} style='left:{gx0 + 4}px;top:212px;font-size:30px;color:{dim}'>{c['sub']}</div>"
            f"<div style='position:absolute;left:{gx0}px;top:{gy0}px;width:{gx1 - gx0}px;height:2px;background:{dim}'></div>"
            f"<svg width='1920' height='1080' style='position:absolute;left:0;top:0'><path id='ln' {A('draw', .6, D)} d='{d}' fill='none' stroke='{ln}' "
            f"stroke-width='7' stroke-linejoin='round' stroke-linecap='round' style='filter:drop-shadow(0 0 6px {rgba(AMBAR, .45)})'/></svg>")
    hot = c["hot"] % len(pts)
    for k, ((xv, yv), (x, y)) in enumerate(zip(pts, XY)):
        g = round(D * (x - gx0) / (gx1 - gx0) + .05, 2)
        col = ln if k == hot else fg
        body += (f"<div {A('pop2', None, .4)} data-follow='ln' data-gap='{g}' style='position:absolute;left:{x - 12:.0f}px;top:{y - 12:.0f}px;width:24px;height:24px;"
                 f"border-radius:50%;background:{PAPER if pp else BG};border:5px solid {col}'></div>"
                 f"<div class='sans' {A('rise', None)} data-follow='ln' data-gap='{g + .12:.2f}' style='left:{x - 120:.0f}px;width:240px;top:{y - 76:.0f}px;"
                 f"text-align:center;font-size:42px;color:{col}'>{num(yv, 1)}</div>"
                 f"<div class='mono' {A('fade', .4)} style='left:{x - 80:.0f}px;width:160px;top:{gy0 + 18}px;text-align:center;font-size:26px;color:{dim}'>{xv}</div>")
    return page(body)


# ── E · time ─────────────────────────────────────────────────────────────────────────────────────────
@piece("K14", "Linha do tempo sobre a imagem")
def k14(c):
    c = cfg(c, img="doc_machu", grade=NEW, hot=2,
            pts=[("c. 1450", "Built for an Inca emperor"), ("c. 1572", "Abandoned"), ("1911", "Bingham arrives")])
    body = photo_full(c["img"], grade=c["grade"], dark=.55)
    y = 780
    x0, x1 = 240, 1680
    body += f"<div id='tl' {A('wipe', .2, 1.0)} style='position:absolute;left:{x0}px;top:{y}px;width:{x1 - x0}px;height:3px;background:{IVORY}'></div>"
    n = len(c["pts"])
    for k, (yr, lab) in enumerate(c["pts"]):
        x = x0 + (k + .5) * (x1 - x0) / n
        hot = k == c["hot"]
        t0 = round(.8 + k * .6, 2)
        body += (f"<div {A('pop2', t0, .4)} style='position:absolute;left:{x - 13:.0f}px;top:{y - 12}px;width:26px;height:26px;border-radius:50%;"
                 f"background:{AMBAR if hot else IVORY};box-shadow:0 0 0 7px {rgba(AMBAR if hot else IVORY, .22)}'></div>"
                 + (f"<div style='position:absolute;left:{x - 150:.0f}px;width:300px;top:{y - 118}px;text-align:center'><span class='sans' "
                    f"{A('pop2', round(t0 + .1, 2), .45, say=yr)} style='position:relative;display:inline-block;background:{AMBAR};color:{INK};"
                    f"font-size:64px;padding:2px 22px 8px;border-radius:10px'>{yr}</span></div>" if hot else
                    f"<div class='sans' {A('rise', round(t0 + .1, 2), say=yr)} style='left:{x - 150:.0f}px;width:300px;top:{y - 104}px;text-align:center;"
                    f"font-size:64px'>{yr}</div>") +
                 f"<div class='cond' {A('rise', round(t0 + .25, 2))} style='left:{x - 220:.0f}px;width:440px;top:{y + 40}px;text-align:center;font-size:34px;"
                 f"color:{IVORY}'>{lab}</div>")
    return page(body)


@piece("K15", "Linha do tempo em grade 3D")
def k15(c):
    c = cfg(c, a="9600 BC", mid="11,600 YEARS", b="TODAY", sub_a="Göbekli Tepe", sub_b="")
    floor = (f"<div style='position:absolute;left:-600px;top:420px;width:3120px;height:1400px;transform-origin:50% 0;"
             f"transform:perspective(900px) rotateX(64deg);background-image:linear-gradient({rgba(PETRO, .55)} 2px,transparent 2px),"
             f"linear-gradient(90deg,{rgba(PETRO, .55)} 2px,transparent 2px);background-size:120px 120px;"
             f"-webkit-mask-image:linear-gradient(180deg,rgba(0,0,0,0),#000 18%,#000 60%,rgba(0,0,0,0))'></div>"
             f"<div style='position:absolute;left:0;right:0;top:400px;height:40px;background:radial-gradient(ellipse at 50% 50%,{rgba(PETRO, .5)},rgba(0,0,0,0) 70%)'></div>")
    body = (f"<div {A('fade', .05, .8)} style='position:absolute;inset:0'>{floor}</div>"
            f"<div class='sans' {A('pop2', .5, .5, say=c['a'])} style='left:240px;width:520px;top:{250 + (150 - fit(c['a'], 500, 150)) * .5:.0f}px;"
            f"text-align:center;font-size:{fit(c['a'], 500, 150)}px;white-space:nowrap'>{c['a']}</div>"
            f"<div class='cond' {A('rise', .8)} style='left:240px;width:520px;top:420px;text-align:center;font-size:38px;color:{IVORY}'>{c['sub_a']}</div>"
            f"<div {A('wipe', 1.2, .9)} style='position:absolute;left:760px;top:352px;width:400px;height:4px;background:{AMBAR};"
            f"box-shadow:0 0 14px {AMBAR}'></div>"
            f"<div class='cond' {A('rise', 1.6, say=c['mid'])} style='left:760px;width:400px;top:290px;text-align:center;font-size:44px;color:{AMBAR}'>{c['mid']}</div>"
            f"<div class='sans' {A('pop2', 2.2, .5, say=c['b'])} style='left:1160px;width:520px;top:{250 + (150 - fit(c['b'], 500, 150)) * .5:.0f}px;"
            f"text-align:center;font-size:{fit(c['b'], 500, 150)}px;white-space:nowrap'>{c['b']}</div>"
            f"<div class='cond' {A('rise', 2.5)} style='left:1160px;width:520px;top:420px;text-align:center;font-size:38px;color:{IVORY}'>{c['sub_b']}</div>")
    return page(body)


# ── F · evidence ─────────────────────────────────────────────────────────────────────────────────────
@piece("K16", "Documento com grifos")
def k16(c):
    c = cfg(c, title="ANTIQUITIES ACT", date="June 8, 1906",
            lines=["That any person who shall appropriate,", "excavate, injure, or destroy any historic", "or prehistoric ruin or monument, or any",
                   "object of antiquity, situated on lands", "owned or controlled by the Government", "of the United States, without the",
                   "permission of the Secretary..."],
            hot=[(1, 21, 41), (2, 0, 31)], note="excerpt, Section 1")
    x, y, w, h = 470, 110, 980, 820
    body = "<div class='grid' style='opacity:.5'></div>"
    body += (f"<div {A('cardup', .05, .9, bt='rotate(-1.2deg)')} style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;background:#ECE6D8;"
             f"box-shadow:0 50px 90px -30px rgba(0,0,0,.95)'>"
             f"<div class='ser' style='left:80px;top:70px;font-size:54px;color:{INK};letter-spacing:.04em'>{c['title']}</div>"
             f"<div class='mono' style='left:82px;top:142px;font-size:26px;color:rgba(21,19,15,.6)'>{c['date']}</div>"
             f"<div style='position:absolute;left:80px;right:80px;top:196px;border-top:2px solid rgba(21,19,15,.25)'></div>")
    ch = 30 * .6
    for k, ln in enumerate(c["lines"]):
        yy = 240 + k * 64
        for j, (li, a, b) in enumerate(c["hot"]):
            if li == k:
                body += (f"<div {A('marker', round(1.0 + j * .7, 2), .5)} style='position:absolute;left:{76 + a * ch:.0f}px;top:{yy + 4}px;width:{(b - a) * ch + 8:.0f}px;"
                         f"height:40px;background:{rgba(AMBAR, .75)};mix-blend-mode:multiply'></div>")
        body += f"<div class='doc' style='left:80px;top:{yy}px;font-size:30px'>{ln}</div>"
    body += (f"<div class='mono' style='left:80px;top:{h - 70}px;font-size:22px;color:rgba(21,19,15,.5)'>{c['note']}</div></div>")
    return page(body)


@piece("K17", "Comparação de teorias")
def k17(c):
    c = cfg(c, a=("THEORY A", "Rolled on logs,<br>lying down"), b=("THEORY B", "“Walked” upright<br>with ropes"), img="doc_moai")
    body = photo_full(c["img"], dark=.78, blur=10) + "<div class='grid' style='opacity:.5'></div>"
    for k, ((kick, txt), x) in enumerate(((c["a"], 190), (c["b"], 1090))):
        t0 = round(.2 + k * .6, 2)
        col = PETRO if k == 0 else AMBAR
        body += (f"<div {A('move', t0, .7, dx=(-140 if k == 0 else 140))} style='position:absolute;left:{x}px;top:330px;width:640px;height:380px;"
                 f"background:rgba(9,11,13,.88);border:2px solid rgba(239,233,221,.85);border-radius:16px'>"
                 f"<div class='cond' style='left:48px;top:44px;font-size:34px;color:{col};letter-spacing:.16em'>{kick}</div>"
                 f"<div class='sans' style='left:48px;top:108px;width:560px;font-size:{min(fit(l, 544, 56) for l in txt.split('<br>'))}px;line-height:1.18'>{txt}</div></div>")
    body += (f"<svg width='1920' height='1080' style='position:absolute;left:0;top:0'><path {A('draw', 1.4, .6)} d='M830 520 L1090 520' stroke='{IVORY}' "
             f"stroke-width='3' stroke-dasharray='14 12' fill='none'/></svg>"
             f"<div {A('pop2', 1.8, .4)} style='position:absolute;left:926px;top:486px;width:68px;height:68px;border-radius:50%;background:{BG};"
             f"border:2px solid {IVORY};display:flex;align-items:center;justify-content:center'><span class='cond' style='position:static;font-size:30px;"
             f"color:{IVORY};letter-spacing:.04em'>VS</span></div>")
    return page(body)


GROUPS = {"K1": "afirmações", "K5": "quem e quando", "K7": "fotos e vídeos", "K11": "números", "K14": "tempo", "K16": "evidências"}

import doc_pecas2  # noqa: E402,F401  — round 2 (registers K18–K30)
import doc_pecas3  # noqa: E402,F401  — round 3 kept: charts over the subject's picture (K31, K33, K34, K35, K36)
import doc_pecas5  # noqa: E402,F401
import doc_pecas6  # noqa: E402,F401
import doc_cena3d  # noqa: E402,F401
import doc_pecas9  # noqa: E402,F401  — round 9 (Mac, 14/dez): the 'Caso Real' look (K78–K89)
import doc_pecas10  # noqa: E402,F401  — round 10 (Mac, 24/dez): the 'Arquivo Antigo' look (K91–K94)
import doc_pecas7  # noqa: E402,F401  — round 7 (Mac, 14/nov): the investigative pack (K70–K77)  — the 3D scene engine (three.js), K60  — round 6 (Mac, 14/nov): animated 3D scenes - route, counter, timeline (K50, K51, K53)  — round 5 (Mac, 14/nov): 3D - globe, bars, photo in depth (K47–K49)
import doc_pecas4  # noqa: E402,F401  — round 4 (Mac, 13/nov): data on screen, graphite + one accent (K40–K45)

import doc_pecas8  # noqa: E402,F401  — Mac (14/nov): K90, the video's own motion design (the art director's kit)
