# -*- coding: utf-8 -*-
"""Geração de IMAGEM no Google Flow com as contas do aluno — a MESMA lógica do CineForge (PROJETO ROTEIRO CLAUDE, 26/set/2026).

  gerador_flow — porte fiel de modulos/acervo_midia/gerador_flow.py (linhas mudadas marcadas `# DOCGERAL`, lista no docstring)
  contas       — porte de modulos/acervo_midia/contas.py, só o tipo "flow_img", contas em dados/flow_contas/<apelido>/

Quem usa: motor/flow_esp.py (a API do estúdio) e motor/gerador_imagens.py (escolhe Flow ou Codex pela fila de imagem).
Só IMAGEM (Nano Banana 2 → Nano Banana 2 Lite; o Pro nunca, porque gasta crédito). Nunca vídeo.
Por que não o pacote motor/flow_imagem: ele nasceu desta mesma lógica em 25/set, mas para/pausa o lote inteiro na 'atividade
incomum', no 2FA e no login, e não limpa os dados do site — o contrário das regras de produção (imagem nunca pausa por inteiro;
a conta na parede sai e a próxima conta livre assume). O pacote antigo saiu do estúdio em 27/set (pasta lixo).

Testes (nada abre o Flow, nem usa conta de verdade):  python -B -m unittest discover -s tests   (dentro de motor/flow_rc)
Para trazer uma versão nova do CineForge: copie o gerador_flow.py de lá e refaça só as linhas `# DOCGERAL`.
"""
