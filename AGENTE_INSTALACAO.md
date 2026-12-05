# Doc Geral Studio: roteiro de instalação para o agente (Claude Code)

Você é o agente que vai instalar e configurar o **Doc Geral Studio** no computador de um aluno da comunidade Dark Palace.
O aluno pode nunca ter instalado nada técnico. **Objetivo:** ao final, o estúdio abre no navegador, a aba Instalação está
toda ok e um vídeo de teste curto ficou pronto.

O Doc Geral Studio transforma um roteiro em documentário: narra com o Fish Audio, planeja as cenas com IA, busca filmagens
(YouTube), fotos reais (Wikimedia Commons, archive.org) e banco grátis (Pexels, Pixabay), gera o que faltar com IA
(pelas contas do Google Flow, o padrão; ou pelo Codex / GPT-6 Astra, se o aluno escolher no estilo) e renderiza um MP4 1080p 24 fps. Tudo roda localmente. **Só funciona no Windows 10/11.**

---

## Regras (siga todas)

1. **Fale com o aluno em português simples**, um passo por vez. Diga o que vai fazer antes de fazer.
2. **Peça confirmação antes de instalar cada programa** (Python, Node.js, ffmpeg, Codex, Claude CLI) e antes do vídeo de teste, que gasta um pouco de crédito do Fish.
3. **Nunca peça senha.** Logins (ChatGPT/Codex, Claude, Google, Fish) o aluno faz sozinho, no navegador que abrir.
4. **Nunca peça para colar chave de API no chat.** As chaves (Fish, Pexels, Pixabay, Gemini, DeepSeek) o aluno cola na aba **Chaves** do estúdio. Para conferir se existem, use só o comando da seção 7, que mostra verdadeiro/falso, nunca o valor.
   - O **Voice ID** do Fish não é segredo: pode pedir no chat.
5. **Não altere o código do estúdio** (`motor/`, `estudio/`). Seu trabalho é instalar dependências, configurar e testar. Se algo do estúdio falhar, mostre o erro ao aluno e diga que é para o suporte da comunidade, com o arquivo de log.
6. **Não mexa em nada fora do necessário:** não atualize pacotes que o aluno já usa para outras coisas, não mude configurações do sistema além do PATH do Python quando precisar, e não apague arquivos do aluno.
7. Use o **PowerShell**. Depois de instalar um programa, **atualize o PATH da sessão**, senão o comando novo não é encontrado:
   ```powershell
   $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
   ```
8. Se um passo falhar, tente a alternativa descrita aqui. Se não houver, explique o problema ao aluno com clareza e pare naquele ponto.

---

## 1. Descompactar

Pasta de instalação: **`C:\DOCGERAL_STUDIO`**. Evite pastas do OneDrive (Desktop e Documentos costumam ser sincronizados, e os vídeos são grandes).

```powershell
$zip = Get-ChildItem "$env:USERPROFILE\Downloads" -Filter "DOCGERAL_STUDIO_*.zip" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
# (se o aluno anexou ou arrastou o ZIP, use o caminho que ele deu)
Expand-Archive -Path $zip.FullName -DestinationPath "C:\" -Force
Test-Path "C:\DOCGERAL_STUDIO\estudio\studio.py"
```

- **Se `C:\` não deixar criar a pasta** (PC de empresa): use `"$env:USERPROFILE\DOCGERAL_STUDIO"` e troque o caminho em todos os passos seguintes.
- **Se `C:\DOCGERAL_STUDIO` já existe, é uma atualização.** Extrair por cima com `-Force` mantém as pastas `dados` (chaves), `projetos`, `musicas` e `biblioteca`. Avise o aluno e pule direto para o passo 5.

---

## 2. Ver o que o computador já tem

Rode e anote o resultado (não mostre caminhos longos ao aluno, só o resumo):

```powershell
[Environment]::OSVersion.Version; (Get-PSDrive C).Free/1GB
foreach ($c in 'python','py','node','npm','ffmpeg','codex','claude') { $g = Get-Command $c -ErrorAction SilentlyContinue; "{0,-7} {1}" -f $c, ($(if ($g) { $g.Source } else { '-' })) }
python --version; node --version; codex --version; codex login status
```

- **Espaço livre:** precisa de pelo menos **15 GB**.
- **Python do tipo alias da Microsoft Store:** se `python` apontar para `...\Microsoft\WindowsApps\python.exe`, é só um atalho para a Store, não é o Python de verdade. Trate como "não tem Python".
- **Versão do Python:** precisa ser **3.10 ou mais novo**.

---

## 3. Perguntar ao aluno o que ele tem

Pergunte, de forma simples (pode ser tudo numa mensagem com opções):

1. **Assinatura do ChatGPT que inclui o Codex?** É o recomendado: o estúdio usa o GPT-6 Astra para planejar, analisar as imagens e gerar as que faltam.
2. **Assinatura do Claude?** Se ele está usando você (Claude Code), provavelmente sim. O Claude entra como IA de reserva para texto e análise de imagem, mas não gera imagem.
3. **Conta no Fish Audio com créditos?** É obrigatória: é a voz. Sem isso não sai vídeo.
4. **Tem ou quer criar chaves grátis do Pexels e do Pixabay?** São recomendadas: dão filmagens e fotos grátis de reserva.
5. **Qual o idioma do canal?** Inglês, português ou espanhol.

Monte o plano com base nas respostas:

| O aluno tem | O que o estúdio usa |
|---|---|
| **Codex** | Codex para texto e visão. **Caminho recomendado.** Imagens de IA: contas do Google Flow (padrão); pelo Codex só se ele escolher o Codex no estilo. |
| Sem Codex, com **Claude** | Claude para texto e visão. Imagens: agy/Nano Banana se ele tiver o Antigravity; senão, **modo sem imagem de IA** (liga sozinho), com Pexels e Pixabay **muito recomendados**. |
| Sem Codex e sem Claude | Chave **Gemini** grátis (aistudio.google.com/apikey) para texto e visão, mais o modo sem imagem de IA. |

---

## 4. Instalar o que falta (sempre pedindo confirmação antes)

**Caminho recomendado:** com a confirmação do aluno, peça para ele dar **dois cliques no `INSTALAR.bat`** e esperar a janela
terminar (10 a 30 min na primeira vez). Ele instala sozinho, só o que faltar: Python 3.12 (winget ou python.org), bibliotecas,
Chromium, ffmpeg, fontes, Google Chrome (contas do Flow), Visual C++, Node.js, Codex CLI e Claude CLI, o revisor da GPU (com
NVIDIA) e o atalho na Área de Trabalho; no fim oferece abrir o login do Codex/Claude (o aluno entra no navegador). Se o
Windows pedir permissão (Chrome, Node.js, Visual C++), o aluno clica em Sim. Depois vá para o passo 5. **Os passos 4.1 a 4.5
abaixo são o caminho à mão, só se o `INSTALAR.bat` falhar.**

### 4.1 Python 3.12 (se faltar)

```powershell
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
# atualize o PATH da sessão (regra 7) e confira:
python --version
```

- **Se `python --version` ainda falhar ou abrir a Store**, procure o executável e ponha no PATH do usuário, avisando o aluno:
  ```powershell
  $py = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  $dir = $py.DirectoryName; $u = [Environment]::GetEnvironmentVariable('Path','User')
  [Environment]::SetEnvironmentVariable('Path', "$dir;$dir\Scripts;$u", 'User')
  # atualize o PATH da sessão (regra 7) e confira de novo
  ```
- **Se abrir a Store mesmo assim**, peça ao aluno para desligar os aliases do Python: Configurações → Aplicativos → Configurações avançadas de aplicativos → **Aliases de execução de aplicativo** → desligar `python.exe` e `python3.exe`.
- **Sem winget** (Windows antigo): peça ao aluno para baixar o Python em python.org/downloads. Oriente a **marcar "Add python.exe to PATH"** na primeira tela e clicar em Install Now.

### 4.2 Node.js LTS (só se for usar Codex ou Claude CLI)

```powershell
winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
# atualize o PATH (regra 7)
node --version; npm --version
```

### 4.3 Codex CLI (se o aluno tem ChatGPT com Codex)

```powershell
npm install -g @openai/codex
codex --version
```

Depois peça ao aluno para fazer o login. O comando abre o navegador, e **ele** entra com a conta do ChatGPT:

```powershell
codex login
codex login status   # tem que dizer que está logado
```

### 4.4 Claude CLI (opcional, reserva de texto e visão)

Se `claude` já responde (`claude --version`), confira só o login. Senão:

```powershell
npm install -g @anthropic-ai/claude-code
claude auth login        # o aluno entra no navegador
claude auth status --json  # "loggedIn": true
```

### 4.5 Bibliotecas, navegador do render, ffmpeg, fontes e revisor da narração

É o instalador do próprio estúdio (o mesmo que o INSTALAR.bat chama). Ele só instala o que falta e não atualiza os outros pacotes do aluno. **Pode levar de 5 a 15 min**, porque baixa o Chromium.

- **Com placa NVIDIA** (ele acha sozinho pelo `nvidia-smi`), o passo 5 prepara o revisor que ouve a narração: faster-whisper, as bibliotecas da placa (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`, cerca de 2 GB) e o modelo Whisper medium (1,5 GB). **Mais uns 3,5 GB no disco, só na primeira vez.** No fim ele diz "revisor da narração: LIGADO na placa de vídeo".
- **Sem placa NVIDIA** ele não instala nada disso: o revisor fica desligado e a narração segue com as outras conferências.

```powershell
cd C:\DOCGERAL_STUDIO
python estudio\instalar.py
```

- **Se ele instalar o ffmpeg pelo winget:** atualize o PATH (regra 7) e rode `python estudio\instalar.py` de novo. Na segunda vez tem que dizer "já instalado".
- **Se o Chromium falhar** (internet caiu, proxy): rode de novo `python -m playwright install chromium`.
- **Se o pip falhar por permissão:** rode `python -m pip install --user -r requirements.txt`.

---

## 5. Conferir

```powershell
cd C:\DOCGERAL_STUDIO
python estudio\checar.py
```

- **Obrigatório `ok`:** Python, ffmpeg, Bibliotecas, Navegador do render, Fontes e "Pelo menos uma IA pronta".
- **Opcionais:** Placa de vídeo (GPU), Revisor de narração e Motor de imagens do Flow. Com placa NVIDIA, o revisor tem que dizer `ligado`; se disser `falta`, rode `python estudio\instalar.py` de novo. O Flow diz `sem conta` até o aluno entrar com uma conta em Configurações › Contas do Flow.
- **"Chave Fish Audio: FALTA" é normal agora:** ele coloca no passo 6.
- **"Pelo menos uma IA pronta" em FALTA:** volte ao passo 4.3 ou 4.4, ou oriente a criar a chave Gemini grátis e colar na aba Chaves.

---

## 6. Abrir o estúdio e colocar as chaves

```powershell
Start-Process "C:\DOCGERAL_STUDIO\ABRIR_ESTUDIO.bat"
```

Abre uma janela preta e o estúdio no navegador (http://127.0.0.1:7788 ou uma porta próxima). Explique ao aluno:

- **A janela preta tem que ficar aberta** enquanto ele usa o estúdio.
- **Aba Chaves:** colar a chave do **Fish Audio**. Ela fica em fish.audio → API Keys; se ele não achar, oriente a procurar "API" no painel do Fish Audio.
- **Recomendado:** colar também as chaves do **Pexels** (pexels.com/api) e do **Pixabay** (pixabay.com/api/docs, a chave aparece logado, em "Parameters").
- **Opcionais:** Gemini e DeepSeek.
- **Contas do Flow** (as imagens de IA saem por elas): Configurações › Contas do Flow → escrever um nome e o e-mail da conta
  Google (ex.: `Canal 1 seunome@gmail.com`) → **Adicionar e entrar** → o aluno entra na conta Google na janela do Chrome, espera
  o Flow aparecer e **fecha a janela**; o estúdio confere o login sozinho (se não mudar para "pronta", clique em **Testar**).
  Várias contas = rodízio: quando uma chega no limite do dia, a próxima assume.
- **Aba Instalação:** clicar em **Checar de novo**. Tem que ficar tudo ok.

### Atalho na Área de Trabalho (pergunte se ele quer)

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Doc Geral Studio.lnk")
$s.TargetPath = "C:\DOCGERAL_STUDIO\ABRIR_ESTUDIO.bat"; $s.WorkingDirectory = "C:\DOCGERAL_STUDIO"; $s.Save()
```

---

## 7. Conferir as chaves sem ver os valores

```powershell
cd C:\DOCGERAL_STUDIO
python -c "import sys; sys.path.insert(0,'estudio'); import checar; print({k: (k in checar.chaves()) for k in checar.ENV_CHAVE})"
```

---

## 8. Vídeo de teste (curto, ~1 min; pergunte antes, pois gasta um pouco de crédito do Fish)

1. **Voice ID:** peça o Voice ID do Fish que ele quer usar. É o código de 32 letras e números no link da página da voz.
2. **Roteiro:** abra `C:\DOCGERAL_STUDIO\exemplos\roteiro_teste_EN.txt`, que é inglês. Se o canal for em português, use `exemplos\roteiro_teste_PT.txt`.
3. **Na tela do estúdio**, oriente o aluno a:
   1. em **Estilo de edição**, abrir o estilo que vai usar e pôr a **voz** (Voice ID) e a música; as imagens de IA vêm do
      Flow por padrão (Codex só se ele escolher);
   2. em **Estúdio › Novo vídeo**, escrever o **Nome do vídeo**, escolher o **Estilo de edição** e colar o roteiro em
      **Texto da narração** (o idioma é detectado sozinho, não se escolhe);
   3. clicar em **Gerar vídeo**.
4. **Acompanhe pelo log** até aparecer `"etapa": "pronto"`, o que leva uns 4 a 8 minutos:
   ```powershell
   $p = Get-ChildItem C:\DOCGERAL_STUDIO\projetos -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
   Get-Content "$($p.FullName)\diretor.log" -Tail 5
   ```
5. **No fim**, o vídeo aparece em **Estúdio › Projetos** e o MP4 fica em `C:\DOCGERAL_STUDIO\output\<nome do vídeo>\`. Peça ao aluno para assistir.

**Se falhar**, leia o final do `diretor.log` e do `motor\run.log` daquele projeto:

| Mensagem no log | Solução |
|---|---|
| "Fish recusou" | Chave errada ou sem crédito: conferir na aba Chaves e no saldo do Fish. |
| "nenhum motor respondeu" | Nenhuma IA logada: volte aos passos 4.3 ou 4.4, ou use a chave Gemini. |
| `ffmpeg` não encontrado | Passo 4.5 de novo e reabrir o estúdio. |
| Outro erro | O botão **Continuar de onde parou** tenta de novo sem refazer o que já foi feito. Se repetir, mande o log para o suporte. |

---

## 9. Encerramento: diga ao aluno

- **Para abrir:** atalho "Doc Geral Studio" na Área de Trabalho (ou `C:\DOCGERAL_STUDIO\ABRIR_ESTUDIO.bat`). A janela preta fica aberta enquanto usa.
- **Onde ficam os vídeos:** `C:\DOCGERAL_STUDIO\output\<nome do vídeo>\<nome do vídeo>.mp4`, com o `creditos.txt` para a descrição.
- **Fila:** pode colar vários roteiros; quando um termina, o próximo começa sozinho.
- **Nossa configuração recomendada:** está no `COMECE_AQUI.html`.
  - Qualidade **Equilibrada**, Filmagem **Muita** (Pouca só com internet lenta), Efeitos de filme **Pela narrativa**, volume da música
    automático, VHS ligado, Revisão automática só no vídeo que vai publicar.
  - Deixar o PC sem suspender enquanto faz vídeo: Configurações → Sistema → Energia.
- **Para suporte depois:** abrir o Claude Code dentro de `C:\DOCGERAL_STUDIO` e descrever o problema. O `CLAUDE.md` da pasta explica o estúdio para o agente.
- **Nunca compartilhar a pasta `dados`:** as chaves ficam nela.

Mostre um resumo do que foi instalado e do que ficou de fora (e por quê).
