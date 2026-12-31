"""The plugin side of grana_kit, with no network. python3 tests/test_kit.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

HOME = os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="kit-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import grana_kit as K  # noqa: E402

N = 0


def ok(name, cond, extra=""):
    global N
    if not cond:
        sys.exit(f"FALHOU: {name} {extra}")
    N += 1
    print("ok", name)


def refused(fn, kind=TypeError):
    try:
        fn()
    except kind:
        return True
    return False


ROOT = Path(HOME, "plugins", "app-teste")
(ROOT / "skills" / "teste").mkdir(parents=True)
(ROOT / "plugin.yaml").write_text("name: app-teste\n")
(ROOT / "skills" / "teste" / "SKILL.md").write_text('---\nname: teste\ndescription: "Use quando: teste."\n---\n\nRegra um.\n')
app = K.app(ROOT / "__init__.py")


@app.tool("t_save", "Salva.", emoji="x", name="o nome", minutes="1 a 60", far="longe?", note="opcional")
def save(name, minutes: int, far: bool = False, note=""):
    if name == "ruim":
        raise K.AppError("bad_name", "Escolha outro nome.", names=["a"])
    if name == "bug":
        raise KeyError("x")
    return {"got": [name, minutes, far, note]}


@app.tool("t_status", "Situação.", rules=True)
def status():
    return {"on": True}


@app.service("summary")
def summary(month: "int" = 1):
    return {"month": month}


@app.service("grana.card")
def card(**p):
    return {"card": p}


STARTED = []
app.service("echo")(lambda text: {"text": text})


@app.service("offline")
def offline():
    raise K.AppError("not_connected", "Conecte a conta.")


app.on_start(lambda: STARTED.append(1))


class Ctx:
    def __init__(self):
        self.t, self.r, self.s = {}, {}, []

    def register_tool(self, name, toolset, schema, handler, emoji=""):
        self.t[name] = (toolset, schema, handler)

    def register_rpc(self, name, fn):
        self.r[name] = fn

    def register_skill(self, name, path, description=""):
        self.s.append((name, Path(path).is_file(), description))


c = Ctx()
app.register(c)
call = lambda n, a: json.loads(c.t[n][2](a, task_id="1"))  # noqa: E731
p = c.t["t_save"][1]["parameters"]
ok("esquema sai da função", p["required"] == ["name", "minutes"] and [p["properties"][k]["type"] for k in ("name", "minutes", "far")] == ["string", "integer", "boolean"], p)
ok("ferramenta no conjunto do app", c.t["t_save"][0] == "teste")
ok("texto vira o tipo pedido, e vazio vira o padrão", call("t_save", {"name": "casa", "minutes": " 10 ", "far": "true", "note": None}) == {"got": ["casa", 10, True, ""]})
ok("argumento a mais não quebra", call("t_save", {"name": "casa", "minutes": 5, "x": 1})["got"][1] == 5)
ok("falta e valor torto são explicados", [call("t_save", a)["error"]["code"] for a in ({"name": "casa"}, {"name": "", "minutes": 1}, {"name": "a", "minutes": "dez"}, {"name": "a", "minutes": True}, None)]
   == ["missing", "missing", "invalid", "invalid", "missing"])
ok("recusa do app: um formato só", call("t_save", {"name": "ruim", "minutes": 1}) == {"error": {"names": ["a"], "code": "bad_name", "message": "Escolha outro nome."}})
ok("defeito não vira recusa", refused(lambda: call("t_save", {"name": "bug", "minutes": 1}), KeyError))
ok("regras na primeira ferramenta", call("t_status", {}) == {"on": True, "rules": "Regra um."})
ok("skill com a descrição do arquivo", c.s == [("teste", True, "Use quando: teste.")], c.s)
ok("serviço com e sem parâmetro", c.r["summary"]({"month": 3}, session_id=None) == {"month": 3} and c.r["summary"]({}) == {"month": 1} and c.r["summary"](None) == {"month": 1})
ok("vazio da página chega vazio: quem decide é o app", c.r["echo"]({"text": ""}) == {"text": ""} and c.r["echo"]({"text": None})["error"]["code"] == "missing")
ok("conta não conectada: a página sabe sem ler o código", c.r["offline"]({}) == {"connected": False, "error": {"code": "not_connected", "message": "Conecte a conta."}})
ok("gancho recebe tudo", c.r["grana.card"]({"id": "a", "action": "yes"}) == {"card": {"id": "a", "action": "yes"}})
ok("argumento sem descrição é recusado ao carregar", refused(lambda: app.tool("t_x", "x")(lambda a: a)) and refused(lambda: app.tool("t_x", "x", b="b")(lambda: 1)))
ok("nome repetido é recusado", refused(lambda: app.tool("t_status", "x")(lambda: 1)) and refused(lambda: app.service("summary")(lambda: 1)))
ok("fora do processo que fica de pé, nada começa", STARTED == [])
sys.argv = ["hermes", "gateway"]
app.register(Ctx())
ok("no que fica, começa", STARTED == [1])
print(f"TUDO OK ({N})")
