"""O formato de grana_app/oauth.json e vault.json: python tests/test_formato.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import formato as F  # noqa: E402

N = 0


def ok(nome, certo):
    global N
    N += 1
    print("ok   " if certo else "FALHA", nome)
    if not certo:
        sys.exit(1)


def exige(cond, msg):
    if not cond:
        raise ValueError(msg)


def erro(j):
    try:
        F._oauth(j, exige)
    except ValueError as e:
        return str(e)
    return ""


C = {"method": "POST", "path": "/pay/(?P<id>[0-9]+)", "title": "Pagar?", "text": "Sai agora.", "button": "Pagar",
     "lines": [["Número", "path.id", "number"], ["Forma", "how", {"pix": "Pix"}]],
     "reads": [{"path": "/bill", "lines": [["Valor", "bills.[id={path.id}].total", "money"]]}]}
r = F._oauth({"read": ["/bill"], "free": [["POST", "/search"]], "confirm": [C]}, exige)
ok("rotas das três listas", r["rotas"] == [["GET", "/bill"], ["POST", "/search"], ["POST", C["path"]]])
t = r["toque"][0]
ok("só a de confirm pede o toque", len(r["toque"]) == 1 and t["rota"] == C["path"])
ok("linhas e leitura traduzidas", t["linhas"] == [["Número", "rota.id", "numero"], ["Forma", "how", {"pix": "Pix"}]]
   and t["consulta"] == [{"rota": "/bill", "linhas": [["Valor", "bills.[id={rota.id}].total", "reais"]]}])
for nome, j, diz in (
    ("rota aberta demais", {"read": ["/.*"]}, "não usa"),
    ("rota sem barra", {"read": ["bill"]}, "começa com /"),
    ("expressão quebrada", {"read": ["/a("]}, "/a("),
    ("lista desconhecida", {"write": []}, "read"),
    ("arquivo vazio", {}, "nenhuma rota"),
    ("confirmação sem texto", {"confirm": [{**C, "text": ""}]}, "`text`"),
    ("chave com erro de digitação", {"confirm": [{**C, "titel": "x"}]}, "titel"),
    ("tipo desconhecido", {"confirm": [{**C, "lines": [["V", "v", "reais"]]}]}, "money"),
    ("leitura fora de read", {"read": ["/x"], "confirm": [C]}, "/bill"),
):
    ok(f"recusa e explica: {nome}", diz in erro(j))
# ── grana_app/vault.json ──
E = {"key": "loja", "name": "Loja", "icon": "loja", "hosts": ["https://api.loja.com", "https://m.loja.com"], "headers": {"User-Agent": "x/1"},
     "send": {"header": "Authorization", "value": "{token}"}, "login": {"method": "POST", "path": "/entrar", "token": "data.token", "claims": ["jti", "exp"]},
     "ended": [401, "403 empty"], "read": ["/saldo", "https://m.loja.com/perfil"], "free": [["POST", "/extrato"]]}
SVG = {"loja": '<svg viewBox="0 0 24 24"><path d="M1 1"/></svg>'}
v = F._vault([E, {"key": "ir", "hosts": ["https://a.com"], "read": ["/x"], "oauth": {"authorize": "https://a.com/a", "token": "https://a.com/t", "revoke": "https://a.com/r", "scope": "s"}}], exige, SVG)
ok("duas entradas, cada uma com as suas rotas", [x["chave"] for x in v] == ["loja", "ir"] and v[1]["rotas"] == [["GET", "/x"]] and v[1]["oauth"]["escopo"] == "s")
ok("rota de outro endereço só vale nele", v[0]["rotas"][1] == ["GET", "https://m\\.loja\\.com/perfil"])
ok("login, envio, fim e ícone traduzidos", v[0]["login"]["token"] == "data.token" and v[0]["envio"] == ["Authorization", "{token}"] and v[0]["fim"] == [[401, False], [403, True]] and v[0]["icone"] == SVG["loja"])


def erro_v(**k):
    try:
        F._vault([{**{a: b for a, b in E.items() if k.get(a, 1) is not None}, **{a: b for a, b in k.items() if b is not None}}], exige, SVG)
    except ValueError as e:
        return str(e)
    return ""


for nome, k, diz in (
    ("chave repetida ou torta", {"key": "A b"}, "key"), ("endereço sem https", {"hosts": ["http://a.com"]}, "hosts"), ("endereço com caminho", {"hosts": ["https://a.com/x"]}, "hosts"),
    ("endereço que é IP", {"hosts": ["https://10.0.0.1"]}, "hosts"), ("cabeçalho do servidor", {"headers": {"Authorization": "x"}}, "headers"),
    ("envio sem token", {"send": {"header": "A", "value": "nenhum aqui"}}, "send"), ("sem login nem oauth", {"login": None}, "oauth"),
    ("login devolvendo o token", {"login": {"path": "/e", "token": "t", "returns": ["t"]}}, "returns"), ("rota de login liberada", {"free": [["POST", "/entrar"]]}, "traz o token"),
    ("rota aberta demais", {"read": ["/.*"]}, "não usa"), ("rota de endereço não declarado", {"read": ["https://outro.com/x"]}, "começa com /"),
    ("ícone que não existe", {"icon": "banco"}, "icons/banco"), ("campo com erro de digitação", {"hostz": []}, "hostz"), ("fim que não é erro", {"ended": [200]}, "ended")):
    ok(f"vault recusa e explica: {nome}", diz in erro_v(**k))
print(f"TUDO OK ({N})")
