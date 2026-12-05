#!/bin/zsh
# Doc Geral Studio no Mac: dois cliques neste arquivo. Deixe a janela aberta enquanto usa o estudio.
cd "$(dirname "$0")" || exit 1
# o Finder abre este arquivo sem o PATH do terminal: sem isto o estudio nao acha o ffmpeg nem o claude
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
if [ ! -x .venv/bin/python ]; then
  echo "Nao achei o ambiente do estudio (pasta .venv). Peca ao Claude Code para instalar de novo."
  read -k 1 "?Aperte uma tecla para fechar."
  exit 1
fi
echo
echo " Doc Geral Studio abrindo no navegador..."
echo " Deixe esta janela aberta enquanto usa o estudio. Para fechar o estudio, feche esta janela."
echo
.venv/bin/python estudio/studio.py
# 3 = o estudio ja estava aberto: a tela dele foi aberta, nada para ler aqui
if [ $? -ne 3 ]; then
  read -k 1 "?Aperte uma tecla para fechar."
fi
