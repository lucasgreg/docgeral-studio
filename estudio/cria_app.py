"""Cria o aplicativo "Doc Geral Studio" (Mac) em ~/Applications: liga o estudio sem janela do Terminal.
Rode de novo se mover a pasta:  .venv/bin/python estudio/cria_app.py"""
import plistlib, shlex, shutil, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
APP = Path.home() / "Applications" / "Doc Geral Studio.app"

LANCA = """#!/bin/zsh
# liga o estudio em segundo plano e sai; se ja estiver ligado, o studio.py so abre a tela (codigo 3)
RAIZ=__RAIZ__
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export LANG=pt_BR.UTF-8 PYTHONUTF8=1
avisa() { /usr/bin/osascript -e "display alert \\"Doc Geral Studio\\" message \\"$1\\"" >/dev/null }
cd "$RAIZ" 2>/dev/null || { avisa "Não achei a pasta do estúdio. Ela foi movida ou o acesso não foi permitido."; exit 1 }
[ -x .venv/bin/python ] || { avisa "Falta o ambiente do estúdio (pasta .venv). Peça ao Claude Code para instalar."; exit 1 }
LOG="$RAIZ/dados/estudio_app.log"
# Mac com chip Apple: sem "arch -arm64" o app abre em modo Intel e as bibliotecas do video quebram (numpy)
ARQ=(); [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] && ARQ=(/usr/bin/arch -arm64)
nohup $ARQ "$RAIZ/.venv/bin/python" estudio/studio.py >"$LOG" 2>&1 </dev/null &
P=$!
sleep 6
if ! kill -0 $P 2>/dev/null; then
  wait $P; C=$?
  [ $C -ne 0 ] && [ $C -ne 3 ] && avisa "O estúdio não abriu. Peça ao Claude Code para olhar o arquivo dados/estudio_app.log."
fi
exit 0
"""


def icone(destino):
    n = 1024
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((100, 100, 924, 924), 185, fill="#C6613F")
    d.rounded_rectangle((222, 300, 802, 724), 60, fill="#FAF6EE")          # tela
    d.polygon([(450, 410), (450, 614), (630, 512)], fill="#C6613F")        # play
    with tempfile.TemporaryDirectory() as t:
        pasta = Path(t) / "i.iconset"
        pasta.mkdir()
        for tam in (16, 32, 128, 256, 512):
            for x in (1, 2):
                im.resize((tam * x, tam * x), Image.LANCZOS).save(pasta / f"icon_{tam}x{tam}{'@2x' if x == 2 else ''}.png")
        subprocess.run(["iconutil", "-c", "icns", str(pasta), "-o", str(destino)], check=True)


if __name__ == "__main__":
    shutil.rmtree(APP, ignore_errors=True)
    (APP / "Contents/MacOS").mkdir(parents=True)
    (APP / "Contents/Resources").mkdir()
    exe = APP / "Contents/MacOS/DocGeralStudio"
    exe.write_text(LANCA.replace("__RAIZ__", shlex.quote(str(RAIZ))), encoding="utf-8")
    exe.chmod(0o755)
    icone(APP / "Contents/Resources/icone.icns")
    with open(APP / "Contents/Info.plist", "wb") as f:
        plistlib.dump({"CFBundleName": "Doc Geral Studio", "CFBundleIdentifier": "local.docgeral.studio",
                       "CFBundleExecutable": "DocGeralStudio", "CFBundleIconFile": "icone", "CFBundlePackageType": "APPL",
                       "CFBundleShortVersionString": "1.0", "LSUIElement": True, "LSArchitecturePriority": ["arm64", "x86_64"]}, f)
    subprocess.run(["codesign", "--force", "-s", "-", str(APP)], check=True)
    print(APP)
