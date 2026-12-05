#!/bin/zsh
# Doc Geral Studio no Mac: instala só o que falta (dois cliques). Feche o estúdio antes.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
echo
echo " Doc Geral Studio · instalação no Mac (só o que falta)"
echo
if ! command -v brew >/dev/null 2>&1; then
  echo " Falta o Homebrew (o instalador de programas do Mac)."
  echo " Instale pelo site oficial https://brew.sh e rode este arquivo de novo."
  read -k 1 "?Aperte uma tecla para fechar."
  exit 1
fi
for p in ffmpeg yt-dlp node python@3.12; do
  nome=${p%@*}; [ "$nome" = "python" ] && nome=python3.12
  if command -v "$nome" >/dev/null 2>&1; then echo " ok   $p"; else echo " ...  instalando $p"; brew install "$p"; fi
done
if [ ! -x .venv/bin/python ]; then
  echo " ...  criando o ambiente do estúdio (.venv)"
  python3.12 -m venv .venv || python3 -m venv .venv
fi
echo " ...  bibliotecas do Python"
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt
echo " ...  navegador que desenha as cenas (Chromium do Playwright)"
.venv/bin/python -m playwright install chromium >/dev/null
echo
echo " Pronto. Conferência do Mac:"
.venv/bin/python estudio/checar.py
echo
read -k 1 "?Aperte uma tecla para fechar. Depois abra o ABRIR_ESTUDIO.command."
