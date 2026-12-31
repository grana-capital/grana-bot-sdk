"""O formato de grana_app/oauth.json: python tests/test_formato.py"""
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
print(f"TUDO OK ({N})")
