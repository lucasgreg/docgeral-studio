"""Codex "sem maleta" (10/dez).

Cada `codex exec` mandava ao modelo ~19 mil tokens ANTES do pedido: instrucoes de agente de programacao (~7 mil),
ferramentas de computador/navegador/imagem/multiagente, skills, plugins e conectores do aluno. Medido com
`codex debug prompt-input` (nao gasta cota). Com esta casa limpa a mesma chamada leva ~7,4 mil.

Uma pasta propria (dados/codex_leve) faz de CODEX_HOME: so o login do aluno (link para ~/.codex/auth.json, nunca
copiado), um config.toml com as ferramentas inuteis desligadas e instrucoes curtas. A busca na web (--search) e o
anexo de imagens (-i) continuam funcionando. Geracao de imagem NAO usa esta casa (precisa das ferramentas de imagem).
DG_CODEX_LEVE=0 volta ao Codex normal.
"""
import os

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASA = os.path.join(RAIZ, "dados", "codex_leve")
INSTR = os.path.join(CASA, "instrucoes.txt")

DESLIGA = ["plugins", "multi_agent", "multi_agent_v2", "apps", "skill_search", "skill_mcp_dependency_install", "goals",
           "hooks", "tool_suggest", "computer_use", "browser_use", "browser_use_external", "in_app_browser",
           "image_generation", "sleep_tool", "shell_tool", "unified_exec", "collaboration_modes"]

TEXTO = ("Voce e um assistente de pesquisa, analise e texto chamado por um programa. Faca SO o que o pedido diz, "
         "com o minimo de passos, e responda exatamente no formato pedido. Nao edite arquivos, nao rode comandos, "
         "nao crie agentes. Use a busca na web so quando o pedido pedir pesquisa.\n")


def ligado():
    return os.environ.get("DG_CODEX_LEVE", "1") != "0"


def casa():
    """Cria/atualiza a casa limpa e devolve o caminho (ou None se nao der: ai o Codex normal e usado)."""
    try:
        os.makedirs(CASA, exist_ok=True)
        auth_real = os.path.join(os.path.expanduser("~"), ".codex", "auth.json")
        auth = os.path.join(CASA, "auth.json")
        if not os.path.exists(auth_real):
            return None
        if not os.path.islink(auth) or os.readlink(auth) != auth_real:
            if os.path.lexists(auth):
                os.remove(auth)
            os.symlink(auth_real, auth)
        cfg = "[features]\n" + "".join(f"{f} = false\n" for f in DESLIGA) + "\n[skills.bundled]\nenabled = false\n"
        arq = os.path.join(CASA, "config.toml")
        if not os.path.exists(arq) or open(arq, encoding="utf-8").read() != cfg:
            open(arq, "w", encoding="utf-8").write(cfg)
        if not os.path.exists(INSTR) or open(INSTR, encoding="utf-8").read() != TEXTO:
            open(INSTR, "w", encoding="utf-8").write(TEXTO)
        return CASA
    except OSError:
        return None


def env(base=None):
    """Ambiente para o subprocesso do Codex (CODEX_HOME = casa limpa)."""
    e = dict(base if base is not None else os.environ)
    c = casa() if ligado() else None
    if c:
        e["CODEX_HOME"] = c
    return e


def args():
    """Argumentos extras do `codex` (instrucoes curtas no lugar das de agente de programacao)."""
    return ["-c", f"model_instructions_file={INSTR}", "-c", "mcp_servers={}"] if ligado() and casa() else []
