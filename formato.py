"""O formato de um app do Grana Bot: lê o repositório e confere. O servidor e o comando `app conferir` usam este mesmo arquivo.
Defeito levanta ValueError dizendo onde está e o que fazer. Guia: docs/formato.md."""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re

import yaml

RE_ID = re.compile(r"^[a-z][a-z0-9-]{2,31}$")
RE_CHAVE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
RE_VERSAO = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,31}$")
RE_PLUGIN = re.compile(r"^(?!grana-)[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")   # grana-*: plugins da própria máquina
RE_CRON = re.compile(r"^[\d*/,-]+( [\d*/,-]+){4}$")
RE_ARQ = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@+-]*(/[A-Za-z0-9_][A-Za-z0-9_.@+-]*){0,7}$")
# config_schema do plugin.yaml, o formato do Hermes. Além dele: labels (texto de cada choice), example, min, max e formerly
TIPOS = {"str": "texto", "string": "texto", "int": "numero", "integer": "numero", "bool": "sim_nao", "boolean": "sim_nao",
         "list": "lista", "array": "lista", "secret": "segredo"}
PACOTE_MAX = 3 * 1024 * 1024
# serviços que só a moldura chama (toque no cartão, conta de terceiro): página não alcança
RE_ACAO = re.compile(r"^[a-z][a-z0-9_]{1,31}$")   # grana.<nome> age na conta do Grana Smart; sem prefixo, é serviço do plugin
RE_LINK = re.compile(r"^https://[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[A-Za-z0-9._~%/?&=+:,-]*)?\Z")
PAGINA_MAX = 600 * 1024
# o ícone entra direto no HTML da área logada: só desenho, sem script, link, estilo nem evento
_ATR = r'(?:\s+(?:viewBox|fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|aria-hidden|d|x|y|x1|y1|x2|y2|cx|cy|r|rx|ry|width|height|points)="[A-Za-z0-9 .,#-]*")*'
RE_ICONE = re.compile(rf"^<svg{_ATR}\s*>(?:<(?:path|rect|circle|ellipse|line|polyline|polygon){_ATR}\s*/>\s*)+</svg>$")
# o que a página pode ler e pedir na conta do Grana Smart
GRANA_LER = {
    "grana.resumo", "grana.transacoes", "grana.categorias", "grana.ritmo_de_gastos", "grana.extrato", "grana.bancos",
    "grana.sincronizacao",
}
GRANA_FAZER = {
    "grana.semelhantes", "grana.revisar", "grana.ocultar", "grana.comentar", "grana.etiquetar", "grana.excluir_manuais",
    "grana.trocar_conta_manual", "grana.categorizar_desde", "grana.progresso_da_categorizacao", "grana.criar_categoria",
    "grana.editar_categoria", "grana.excluir_categoria", "grana.mover_categoria", "grana.definir_orcamento",
    "grana.sugerir_icone", "grana.guardar_icone", "grana.tirar_do_ritmo", "grana.atualizar_bancos",
}


def _campo(y: str, c: str) -> str:
    """Campo do topo do plugin.yaml, como texto (o roteador não tem leitor de YAML)."""
    m = re.search(rf"(?m)^{c}:[ \t]*(.*(?:\n(?:[ \t]+|- ).*)*)$", y)
    v = re.sub(r"\s+", " ", re.sub(r"^[>|][+-]?[ \t]*\n", "", m[1] if m else "")).strip()
    return v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v


def _arquivos(base: str) -> tuple[dict, dict]:
    """(textos, binários em base64) do repositório, sem o que é oculto."""
    textos, binarios = {}, {}
    for raiz, pastas, nomes in os.walk(base):
        pastas[:] = [x for x in pastas if x != "__pycache__" and not x.startswith(".")]
        for n in nomes:
            if n.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(raiz, n), base).replace(os.sep, "/")
            if not RE_ARQ.match(rel):
                raise ValueError(f"arquivo {rel}")
            with open(os.path.join(raiz, n), "rb") as f:
                b = f.read()
            try:
                textos[rel] = b.decode("utf-8")
            except UnicodeDecodeError:
                binarios[rel] = base64.b64encode(b).decode()
    return textos, binarios


def _perguntas(y: str, exige) -> list:
    """config_schema -> as perguntas da tela, na ordem do arquivo."""
    try:
        esquema = (yaml.safe_load(y) or {}).get("config_schema") or {}
    except (yaml.YAMLError, AttributeError) as e:
        raise ValueError(f"plugin.yaml: {type(e).__name__}")
    exige(isinstance(esquema, dict), "config_schema")
    out = []
    for k, q in esquema.items():
        exige(isinstance(k, str) and RE_CHAVE.match(k) and isinstance(q, dict), f"config_schema: {k}")
        tipo, opcoes, nomes = TIPOS.get(str(q.get("type") or "str").lower()), q.get("choices"), q.get("labels") or {}
        exige(tipo and isinstance(q.get("label"), str) and q["label"], f"config_schema.{k}: type ou label")
        exige("env" not in q, f"config_schema.{k}: env é escolhido pelo sistema")   # senão um app trocaria a chave de outro
        exige(opcoes is None or tipo in ("texto", "lista") and isinstance(opcoes, list) and opcoes and isinstance(nomes, dict), f"config_schema.{k}: choices")
        p = {"chave": k, "tipo": "opcao" if opcoes and tipo == "texto" else tipo, "rotulo": q["label"], "opcional": not q.get("required")}
        p.update({pt: q[en] for pt, en in (("ajuda", "description"), ("exemplo", "example"), ("padrao", "default"), ("min", "min"),
                                           ("max", "max"), ("antes", "formerly")) if en in q})
        if opcoes:
            nomes = {str(a): str(b) for a, b in nomes.items()}
            p["opcoes"] = [{"valor": str(o), "rotulo": nomes.get(str(o), str(o))} for o in opcoes]   # a tela e a resposta comparam texto
        out.append(p)
    return out


ICONE = "desenho de até 4.096 letras, só com path, rect, circle, ellipse, line, polyline ou polygon, sem xmlns, estilo nem grupo"


def _parecido(nome: str, lista) -> str:
    """Dica para nome errado: o mais parecido da lista, ou todos."""
    if not nome.startswith("grana."):
        return ": use letras minúsculas, números e _"
    perto = difflib.get_close_matches(nome, lista, 1)
    return f". Seria {perto[0]}?" if perto else ". Os da conta são: " + ", ".join(sorted(lista))


# conta de fora (OAuth): o que o app pode pedir ao serviço e o que a pessoa confirma antes. Tipos das linhas da confirmação
LINHA_TIPOS = {"month": "mes", "year": "ano", "date": "data", "money": "reais", "money0": "reais0", "cpf": "cpf", "text": "texto", "number": "numero"}
METODOS = ("GET", "POST", "PUT", "PATCH", "DELETE")


def _oauth(j, exige) -> dict:
    """grana_app/oauth.json -> {rotas, toque}, como o servidor usa. Rota de `confirm` só sai com o toque; o que não está no arquivo não sai."""
    onde = "grana_app/oauth.json: "
    exige(isinstance(j, dict) and not set(j) - {"read", "free", "confirm"} and all(isinstance(v, list) for v in j.values()),
          onde + "só tem as listas `read`, `free` e `confirm`")

    def rota(r):
        exige(isinstance(r, str) and r.startswith("/") and not re.search(r"\.[*+]", r), f"{onde}rota {r!r}: começa com / e não usa .* nem .+")
        try:
            re.compile(r)
        except re.error as e:
            exige(False, f"{onde}rota {r!r}: {e}")
        return r

    def campo(c):   # path.<grupo> é o pedaço da rota
        exige(isinstance(c, str) and c, onde + "linha sem campo")
        return re.sub(r"(^|{)path\.", r"\1rota.", c)

    def linhas(L, nome, fixas=False):
        exige(isinstance(L, list), f"{onde}{nome}: `lines` é uma lista de [rótulo, campo, tipo]")
        out = []
        for x in L:
            exige(isinstance(x, list) and len(x) in ((3,) if fixas else (3, 4)) and isinstance(x[0], str) and x[0], f"{onde}{nome}: linha {x!r}")
            t = x[2]
            exige(t in LINHA_TIPOS if isinstance(t, str) else isinstance(t, dict) and t and all(isinstance(v, str) and v for v in t.values()),
                  f"{onde}{nome}: tipo {t!r}. Use {', '.join(LINHA_TIPOS)} ou {{valor: texto}}")
            out.append([x[0], campo(x[1]), LINHA_TIPOS[t] if isinstance(t, str) else t, *x[3:]])
        return out
    rotas, toque = [["GET", rota(r)] for r in j.get("read") or []], []
    for x in j.get("free") or []:
        exige(isinstance(x, list) and len(x) == 2 and x[0] in METODOS, f"{onde}`free`: {x!r} não é [método, rota]")
        rotas.append([x[0], rota(x[1])])
    for c in j.get("confirm") or []:
        exige(isinstance(c, dict) and c.get("method") in METODOS, onde + "`confirm`: falta `method`")
        nome = f"{c['method']} {c.get('path')}"
        sobra = set(c) - {"method", "path", "when", "title", "text", "button", "lines", "list", "reads", "hidden", "returns"}
        exige(not sobra, f"{onde}{nome}: não conheço {', '.join(sorted(sobra))}")
        exige(all(isinstance(c.get(k), str) and c[k] for k in ("title", "text", "button")), f"{onde}{nome}: precisa de `title`, `text` e `button`")
        exige(isinstance(c.get("when", {}), dict) and all(isinstance(c.get(k, []), list) for k in ("hidden", "returns", "reads")), f"{onde}{nome}: `when`, `hidden`, `returns` ou `reads`")
        t = {"metodo": c["method"], "rota": rota(c.get("path")), "titulo": c["title"], "texto": c["text"], "botao": c["button"], "linhas": linhas(c.get("lines") or [], nome)}
        for de, para in (("when", "quando"), ("returns", "devolve")):
            if de in c:
                t[para] = c[de]
        if "hidden" in c:
            t["oculto"] = [campo(x) for x in c["hidden"]]
        if "list" in c:
            li = c["list"]
            exige(isinstance(li, dict) and all(isinstance(li.get(k), str) for k in ("field", "name", "value")) and li.get("type") in ("money", "money0")
                  and isinstance(li.get("hidden", []), list), f"{onde}{nome}: `list` precisa de field, name, value e type (money ou money0)")
            t["lista"] = {"campo": li["field"], "nome": li["name"], "valor": li["value"], "tipo": LINHA_TIPOS[li["type"]],
                          **({"oculto": li["hidden"]} if "hidden" in li else {}), **({"data": li["date"]} if "date" in li else {})}
        if "reads" in c:
            t["consulta"] = []
            for q in c["reads"]:
                exige(isinstance(q, dict) and q.get("lines") and isinstance(q.get("path"), str), f"{onde}{nome}: `reads` precisa de path e lines")
                exige("{" in q["path"] or any(re.fullmatch(r, q["path"]) for r in j.get("read") or []), f"{onde}{nome}: {q['path']} não está em `read`")
                t["consulta"].append({"rota": campo(q["path"]), "linhas": linhas(q["lines"], nome, True)})
        rotas.append([t["metodo"], t["rota"]])
        toque.append(t)
    exige(rotas, onde + "nenhuma rota")
    return {"rotas": rotas, "toque": toque}


def ler_oauth(pasta: str, aid: str) -> dict:
    """Só o grana_app/oauth.json de um app. Sem o arquivo, nenhuma rota."""
    def exige(cond, msg):
        if not cond:
            raise ValueError(f"{aid}: {msg}")
    p = os.path.join(pasta, aid, "grana_app", "oauth.json")
    if not os.path.isfile(p):
        return {"rotas": [], "toque": []}
    with open(p, encoding="utf-8") as f:
        return _oauth(json.load(f), exige)


def carregar(pasta: str, aid: str) -> dict:
    """Lê e valida um app: plugin do Hermes na raiz e grana_app/ opcional. O contrato do app é em inglês; daqui para
    dentro valem os nomes do roteador. Defeito levanta ValueError (o download pega antes de publicar)."""
    return montar(aid, *_arquivos(os.path.join(pasta, aid)))


def montar(aid: str, arquivos: dict, binarios: dict) -> dict:
    def exige(cond, msg):
        if not cond:
            raise ValueError(f"{aid}: {msg}")
    y = arquivos.get("plugin.yaml", "")
    plugin, versao = _campo(y, "name"), _campo(y, "version")
    exige(RE_ID.match(aid) and "__init__.py" in arquivos and RE_PLUGIN.match(plugin), "falta plugin.yaml com `name` (não pode começar com grana-) ou falta __init__.py")
    exige(RE_VERSAO.match(versao), "plugin.yaml: falta `version`, por exemplo 0.1.0")
    exige(sum(map(len, (*arquivos.values(), *binarios.values()))) <= PACOTE_MAX, f"o repositório passa de {PACOTE_MAX // 1024 // 1024} MB")
    j = json.loads(arquivos["grana_app/app.json"]) if "grana_app/app.json" in arquivos else {}
    exige(isinstance(j, dict) and j.get("id", aid) == aid, f"app.json: `id` tem de ser {aid}")
    titulo = re.sub(r"^(app|hermes)-", "", plugin).replace("-", " ").replace("_", " ")
    m = {"id": aid, "plugin": plugin, "versao": versao, "nome": j.get("name") or titulo[:1].upper() + titulo[1:],
         "resumo": _campo(y, "description"), "categoria": j.get("category") or "Plugin",
         "nao_faz": j.get("limits") or "", "novidades": j.get("changes") or ""}
    m["descricao"] = j.get("about") or m["resumo"]
    exige(all(isinstance(m[c], str) for c in m) and m["resumo"], "plugin.yaml: falta `description`, a frase curta do catálogo; `name`, `about` e `limits` do app.json são textos")
    m["acessa"] = [{"texto": a.get("text") if isinstance(a, dict) else a} for a in j.get("access") or []]   # {type, text}: forma antiga
    exige(all(isinstance(a["texto"], str) and a["texto"] for a in m["acessa"]), "app.json: `access` é uma lista de frases")
    m["icone"] = arquivos.get("grana_app/icon.svg", "").strip()
    exige(not m["icone"] or len(m["icone"]) <= 4096 and RE_ICONE.match(m["icone"]), f"grana_app/icon.svg: {ICONE}")
    exige("questions" not in j, "questions saiu: use config_schema no plugin.yaml")
    m["perguntas"] = _perguntas(y, exige)
    m["paginas"], paginas = [], {}
    for p in j.get("pages") or []:
        f = p.get("file", "")
        exige(re.fullmatch(r"[a-z0-9_-]+\.html", f), f"app.json: página {f or 'sem `file`'}: use letras minúsculas, números, - ou _, e termine em .html")
        exige(p.get("title"), f"app.json: a página {f} precisa de `title`")
        exige(f"grana_app/pages/{f}" in arquivos, f"falta o arquivo grana_app/pages/{f}")
        exige(len(arquivos[f"grana_app/pages/{f}"].encode()) <= PAGINA_MAX, f"grana_app/pages/{f} passa de {PAGINA_MAX // 1024} KB")
        paginas[f] = arquivos[f"grana_app/pages/{f}"]
        m["paginas"].append({"arquivo": f, "titulo": p["title"], "nome": p.get("name", ""), "resumo": p.get("summary", ""),
                             "sem_alto": p.get("header") is False})   # a página desenha o próprio cabeçalho
        if p.get("menu"):   # pede lugar no menu principal: true ou {group, icon}
            q = p["menu"] if isinstance(p["menu"], dict) else {}
            ic = arquivos.get(f"grana_app/icons/{q['icon']}.svg", "").strip() if q.get("icon") else ""
            exige(p["menu"] is True or isinstance(p["menu"], dict), f"app.json: `menu` da página {f} é true ou {{group, icon}}")
            exige(isinstance(q.get("group", ""), str) and len(q.get("group", "")) <= 20, f"app.json: `group` da página {f} tem até 20 letras")
            exige(not q.get("icon") or len(ic) <= 4096 and RE_ICONE.match(ic), f"grana_app/icons/{q.get('icon')}.svg: {ICONE}")
            m["paginas"][-1]["menu"] = {"grupo": q.get("group", "").strip(), "icone": ic}
    m["rotinas"], nomes = [], set()
    for r in j.get("routines") or []:
        k = r.get("key", "")
        exige(RE_CHAVE.match(k) and k not in nomes, f"app.json: `key` da rotina {k!r}: minúsculas, números e _, sem repetir")
        nomes.add(k)
        exige(r.get("script") in arquivos and r["script"].endswith(".py"), f"app.json: a rotina {k} aponta para um `script` .py que não existe")
        exige(RE_CRON.match(r.get("schedule", "")) and r.get("name") and isinstance(r.get("notify", False), bool)
              and "deliver" not in r, f"app.json: a rotina {k} precisa de `name` e `schedule` (cinco campos, como 0 9 * * *); `notify` é true ou false, e quem escolhe o canal é a pessoa")   # o canal é escolha da pessoa, não do app
        m["rotinas"].append({"chave": k, "nome": r["name"], "texto": r.get("text", ""), "quando": r["schedule"],
                             "script": r["script"], "avisa": r.get("notify", False)})
    m["servicos"] = [str(s) for s in j.get("services") or []]   # os que a página pode ler
    for s in m["servicos"]:
        exige(s in GRANA_LER if s.startswith("grana.") else RE_CHAVE.match(s), f"app.json: `services` não aceita {s}" + _parecido(s, GRANA_LER))
    m["acoes"], m["acoes_le"] = [], []   # as que a página pode pedir; acoes_le: as que não mudam dado (changes: false)
    for s in j.get("actions") or []:
        s = s if isinstance(s, dict) else {"name": s}
        n = str(s.get("name") or "")
        exige(n in GRANA_FAZER if n.startswith("grana.") else RE_ACAO.match(n), f"app.json: `actions` não aceita {n}" + _parecido(n, GRANA_FAZER))
        m["acoes"].append(n)
        if s.get("changes") is False:
            m["acoes_le"].append(n)
    m["links"] = j.get("links") or {}   # sites de fora que a página pode abrir, pelo nome: endereço fixo, sem dado da pessoa
    exige(isinstance(m["links"], dict) and len(m["links"]) <= 10 and all(RE_CHAVE.match(k) and isinstance(u, str) and RE_LINK.match(u) for k, u in m["links"].items()), "app.json: `links` é {nome: \"https://…\"}, até 10, sem espaço no endereço")
    if j.get("start"):
        exige(j["start"].get("label") and j["start"].get("prompt"), "app.json: `start` precisa de `label` e `prompt`")
        m["comecar"] = {"rotulo": j["start"]["label"], "pedido": j["start"]["prompt"]}
    m["avisa_saida"] = j.get("leave_warning") is True   # o serviço leave_warning diz o que se perde ao remover ou desconectar agora
    if j.get("account"):
        exige(j["account"].get("title") and j["account"].get("button"), "app.json: `account` precisa de `title` e `button`")
        m["conta"] = {"titulo": j["account"]["title"], "botao": j["account"]["button"]}
    if "grana_app/oauth.json" in arquivos:
        m["oauth"] = _oauth(json.loads(arquivos["grana_app/oauth.json"]), exige)
    # bibliotecas Python: quem instala é o Hermes, na máquina; aqui só a assinatura do que foi declarado
    pede = [_campo(y, c) for c in ("python_dependencies", "pip_dependencies")] + [arquivos.get("pyproject.toml", "")]
    m["bibliotecas"] = hashlib.sha256("\n".join(pede).encode()).hexdigest()[:16] if any(x not in ("", "[]") for x in pede) else ""
    m["preparar"] = j.get("prepare") or ""
    exige(not m["preparar"] or m["preparar"] in arquivos, f"app.json: `prepare` aponta para {m['preparar']}, que não existe")
    return {**m, "_paginas": paginas, "_arquivos": arquivos, "_binarios": binarios}


def primeira_pagina(app: dict) -> str:
    return f"app.{app['id']}.{app['paginas'][0]['arquivo'][:-5]}" if app.get("paginas") else ""
