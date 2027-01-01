#!/usr/bin/env python3
"""Apps do Grana Bot, do primeiro arquivo à publicação.

    app novo <id> "<Nome>"     cria a pasta grana-bot-app-<id>, com página, ferramenta, teste e CI funcionando
    app conferir [pasta]       formato, código, página e testes: tudo o que barraria a publicação
    app testar [pasta]         só os testes
    app abrir [pasta] [porta]  mostra o app no navegador, com os dados de tests/demo.py (precisa de GRANA_BOT)
    app publicar [pasta]       confere, manda para o GitHub e, com GRANA_BOT, põe o commit no catálogo de lá

GRANA_BOT = pasta do código do Grana Bot. Sem pasta, vale a atual.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SDK = Path(__file__).resolve().parent
sys.path[:0] = [str(SDK), str(SDK / "lib")]
BOT = os.environ.get("GRANA_BOT", "")
DONO = "grana-capital"
# o repositório do app é público
INTERNO = [("endereço interno", r"[a-z0-9-]+\.run\.app|\b10\.\d+\.\d+\.\d+\b"), ("link do Slack", r"[a-z0-9-]+\.slack\.com"), ("ID do Slack", r"\bU0[0-9A-Z]{8,}\b"),
           ("caminho de servidor", r"/mnt/[a-z]|(?<![\w/])/home/[a-z]"), ("chave", r"-----BEGIN [A-Z ]*PRIVATE KEY|\bgh[pousr]_[A-Za-z0-9]{30,}|\bsk-[A-Za-z0-9_-]{24,}|\bAIza[0-9A-Za-z_-]{30,}")]


def sai(msg: str):
    sys.exit("✗ " + msg)


def git(pasta, *a, ok=True) -> str:
    r = subprocess.run(["git", "-C", str(pasta), *a], capture_output=True, text=True)
    if ok and r.returncode:
        sai(f"git {a[0]}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout.strip() if r.returncode == 0 else ""


def raiz(a: list) -> Path:
    p = Path(a[0] if a else ".").resolve()
    if not (p / "plugin.yaml").is_file():
        sai(f"{p} não é um app: falta plugin.yaml")
    return p


def id_de(pasta: Path) -> str:
    try:
        j = json.loads((pasta / "grana_app" / "app.json").read_text("utf-8"))
    except FileNotFoundError:
        return re.sub(r"^grana-bot-app-", "", pasta.name)
    except ValueError as e:
        sai(f"grana_app/app.json não é JSON válido: {e}")
    return str(j.get("id") or "")


def arquivos_do_app(pasta: Path) -> list:
    """O que iria para o GitHub: versionado, mais o que é novo e não está ignorado."""
    if (pasta / ".git").exists():
        L = git(pasta, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        return [pasta / x for x in L if x and (pasta / x).is_file()]
    return [p for p in pasta.rglob("*") if p.is_file() and not any(x.startswith(".") or x == "__pycache__" for x in p.relative_to(pasta).parts)]


def ambiente() -> dict:
    import motor
    return {**os.environ, "PYTHONPATH": os.pathsep.join((str(SDK / "lib"), motor.folder())), "PYTHONDONTWRITEBYTECODE": "1", "HERMES_HOME": tempfile.mkdtemp(prefix="app-")}


SONDA = """import json, sys, grana_test
a = grana_test.load(sys.argv[1])
print("\\n@@" + json.dumps({"tools": sorted(a.tools), "services": sorted(a.services)}), flush=True)
import os; os._exit(0)"""


def problemas(pasta: Path) -> list:
    import formato
    import yaml
    aid = id_de(pasta)
    try:
        app = formato.montar(aid, *formato._arquivos(str(pasta)))
    except ValueError as e:      # inclui JSON quebrado
        return [re.sub(rf"^{re.escape(aid)}: ", "", str(e))]
    P = []
    r = subprocess.run([sys.executable, "-c", SONDA, str(pasta / "plugin.yaml")], env=ambiente(), capture_output=True, text=True, timeout=120)
    m = re.search(r"(?m)^@@(.+)$", r.stdout)
    if not m:
        return [*P, "o plugin não carrega:\n    " + "\n    ".join((r.stderr or r.stdout).strip().splitlines()[-6:])]
    tem = json.loads(m[1])
    diz = sorted((yaml.safe_load((pasta / "plugin.yaml").read_text("utf-8")) or {}).get("provides_tools") or [])
    if diz != tem["tools"]:
        falta, sobra = sorted(set(tem["tools"]) - set(diz)), sorted(set(diz) - set(tem["tools"]))
        P.append("plugin.yaml: em `provides_tools` " + " e ".join(x for x in (f"falta {', '.join(falta)}" if falta else "", f"sobra {', '.join(sobra)}" if sobra else "") if x))
    for campo, nomes in (("services", app["servicos"]), ("actions", app["acoes"])):
        P += [f"app.json: `{campo}` tem {n}, e o código não o registra. Falta @app.service(\"{n}\")?" for n in nomes if not n.startswith("grana.") and n not in tem["services"]]
    paginas = {p["arquivo"][:-5] for p in app["paginas"]}
    for f, t in app["_paginas"].items():
        onde = f"grana_app/pages/{f}: "
        # só nome escrito direto; o que a página monta na hora fica para os testes
        P += [f"{onde}lê {n}, que não está em `services`" for n in sorted(set(re.findall(r"(?:GB\.servico\(|\bfonte:)\s*['\"]([\w.]+)['\"]", t))) if n not in app["servicos"]]
        P += [f"{onde}lê {n}, que não está em `services`" for n in sorted(set(re.findall(r"GB\.dados\(\s*['\"](grana\.\w+)['\"]", t))) if n not in app["servicos"]]
        P += [f"{onde}pede {n}, que não está em `actions`" for n in sorted(set(re.findall(r"GB\.acao\(\s*['\"]([\w.]+)['\"]\s*[,)]", t) + re.findall(r"GB\.fazer\(\s*\w+\s*,\s*['\"]([\w.]+)['\"]", t))) if n not in app["acoes"]]
        P += [f"{onde}abre {n}, que não está em `links`" for n in sorted(set(re.findall(r"GB\.abrir\(\s*['\"](\w+)['\"]\s*\)", t))) if n not in app["links"]]
        P += [f"{onde}vai para {n}, que não é página deste app" for n in sorted(set(re.findall(r"GB\.ir\(\s*['\"]([a-z0-9_-]+)['\"]", t))) if n not in paginas]
        if re.search(r"<(?:script|link|img)[^>]+(?:src|href)=['\"]https?:", t):
            P.append(onde + "a página não tem rede: traga o arquivo para dentro dela ou devolva o dado por um serviço")
    for p in arquivos_do_app(pasta):
        try:
            t = p.read_text("utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for nome, padrao in INTERNO:
            if x := re.search(padrao, t):
                P.append(f"{p.relative_to(pasta)}:{t.count(chr(10), 0, x.start()) + 1}: {nome}. O repositório é público")
    return P


def testar(pasta: Path) -> bool:
    bom, L = True, sorted((pasta / "tests").glob("test_*.py"))
    if not L:
        so_paginas = not re.search(r"\bdef (?!register\b)|@app\.|@plugin\.|register_(tool|rpc)", (pasta / "__init__.py").read_text("utf-8"))
        print("- sem testes: o app só tem páginas" if so_paginas else "✗ nenhum teste em tests/test_*.py")
        return so_paginas
    for f in L:
        if f.name == "test_routes.py" and not BOT:      # usa o roteador de verdade
            print(f"- {f.name}: pulado, precisa de GRANA_BOT")
            continue
        try:
            r = subprocess.run([sys.executable, str(f)], cwd=pasta, env=ambiente(), capture_output=True, text=True, timeout=300)
            rc, saida = r.returncode, r.stdout + r.stderr
        except subprocess.TimeoutExpired:
            rc, saida = 1, "passou de 5 minutos"
        print(("✓ " if rc == 0 else "✗ ") + f.name)
        if rc:
            bom = False
            ruins = [x for x in saida.splitlines() if re.match(r"\s*(FALH|FALHOU)", x)]
            print("    " + "\n    ".join(ruins[:12] or saida.strip().splitlines()[-12:]))
    return bom


def conferir(pasta: Path) -> bool:
    P = problemas(pasta)
    for x in P:
        print("✗ " + x)
    if not P:
        print("✓ formato, código e páginas")
    bom = testar(pasta) and not P
    print("Pronto para publicar." if bom else "Ainda não dá para publicar.")
    return bom


def novo(a: list):
    import formato
    if len(a) < 2:
        sai('use: app novo <id> "<Nome>"')
    aid, nome = a[0], " ".join(a[1:]).strip()
    if not formato.RE_ID.match(aid):
        sai("o id tem de 3 a 32 letras minúsculas, números ou -, e começa com letra")
    if not nome or re.search(r'["\\<>{}\n]', nome):
        sai("o nome não pode ter aspas, barra invertida, < > { }")
    d = Path(f"grana-bot-app-{aid}").resolve()
    if d.exists():
        sai(f"{d} já existe")
    troca = {"__ID__": aid, "__NOME__": nome, "__FERRAMENTA__": aid.replace("-", "_")}
    for f in sorted((SDK / "modelo").rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            rel, t = str(f.relative_to(SDK / "modelo")), f.read_text("utf-8")
            for k, v in troca.items():
                rel, t = rel.replace(k, v), t.replace(k, v)
            p = d / re.sub(r"(^|/)ponto-", r"\1.", rel)      # ponto-github -> .github
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, "utf-8")
    git(d, "init", "-q", "-b", "main")
    print(f"✓ {d}\n  Ferramenta e serviço: __init__.py. Página: grana_app/pages/{aid}.html.\n  Próximo: app conferir {d.name}")


def abrir(a: list):
    porta = a.pop() if a and a[-1].isdigit() else "8899"
    pasta, alvo = raiz(a), Path(BOT or "/nada") / "router" / "app_abrir.py"
    if not alvo.is_file():
        sai("defina GRANA_BOT=<pasta do Grana Bot> para abrir o app com a área logada de verdade")
    import motor
    caminho = os.pathsep.join(x for x in (os.environ.get("PYTHONPATH"), motor.folder()) if x)      # os apps importam o hermes_sdk
    os.execve(sys.executable, [sys.executable, str(alvo), str(pasta), porta], {**os.environ, "PYTHONPATH": caminho})


def publicar(pasta: Path):
    aid = id_de(pasta)
    repo = f"{DONO}/grana-bot-app-{aid}"
    if git(pasta, "branch", "--show-current") != "main":
        sai("publique a partir da main")
    if git(pasta, "status", "--porcelain"):
        sai("há mudança sem commit")
    if not conferir(pasta):
        sys.exit(1)
    versao = lambda y: (re.search(r"(?m)^version:\s*['\"]?([^\s'\"]+)", y) or ["", ""])[1]      # noqa: E731
    if not git(pasta, "remote"):
        if subprocess.run(["gh", "repo", "view", repo], capture_output=True).returncode == 0:
            sai(f"{repo} já existe no GitHub: clone de lá em vez de criar por cima")
        if subprocess.run(["gh", "repo", "create", repo, "--public", "--source", str(pasta), "--remote", "origin"]).returncode:
            sai("não consegui criar o repositório")
    git(pasta, "fetch", "-q", "origin")
    antes = git(pasta, "show", "origin/main:plugin.yaml", ok=False)
    mudou = not antes or git(pasta, "rev-parse", "HEAD") != git(pasta, "rev-parse", "origin/main")
    if antes and mudou and versao(antes) == versao((pasta / "plugin.yaml").read_text("utf-8")):
        sai(f"suba `version` no plugin.yaml: a {versao(antes)} já foi publicada")
    if mudou:
        git(pasta, "push", "-q", "-u", "origin", "main")
    commit = git(pasta, "rev-parse", "HEAD")
    print(f"✓ {repo} {commit}")
    lista = Path(BOT or "/nada") / "catalogo.json"
    if not lista.is_file():
        print("  No Grana Bot, ponha este commit no catalogo.json.")
        return
    t = lista.read_text("utf-8")
    x = next((x for x in json.loads(t)["apps"] if x["id"] == aid), None)
    if not x:
        print(f'  App novo: acrescente em {lista}\n  {json.dumps({"id": aid, "repo": repo, "commit": commit, "so_para": ["<conta de teste>"]}, ensure_ascii=False)}')
    elif x["commit"] != commit:
        if t.count(x["commit"]) != 1:
            sai("o commit antigo aparece mais de uma vez no catalogo.json: troque à mão")
        lista.write_text(t.replace(x["commit"], commit), "utf-8")
        print("✓ catalogo.json aponta para esta versão. Falta o commit e a prévia de lá.")


if __name__ == "__main__":
    cmd, a = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "novo":
        novo(a)
    elif cmd == "abrir":
        abrir(a)
    elif cmd in ("conferir", "testar"):
        sys.exit(0 if (conferir if cmd == "conferir" else testar)(raiz(a)) else 1)
    elif cmd == "publicar":
        publicar(raiz(a))
    else:
        sys.exit(__doc__)
