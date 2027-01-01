"""An app on hermes_sdk: tools declared on Hermes' Plugin, the rest on grana_kit. python3 tests/test_plugin.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="kit-")
BASE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BASE / "lib"), str(BASE)]
import motor  # noqa: E402

sys.path.append(motor.folder())
import grana_test  # noqa: E402

ROOT = Path(HOME, "plugins", "minha-estante")
(ROOT / "skills" / "regras").mkdir(parents=True)
(ROOT / "plugin.yaml").write_text("name: minha-estante\nversion: 0.1.0\ndescription: x\nprovides_tools:\n  - mudar\n  - situacao\n")
(ROOT / "skills" / "regras" / "SKILL.md").write_text("---\nname: regras\ndescription: Regras\n---\nRegra um.\n")
SRC = '''from __future__ import annotations
from typing import Annotated
from hermes_sdk import Plugin
from pydantic import Field
import grana_kit

plugin = Plugin()
app = grana_kit.app(__file__, plugin)
STARTED = []
app.on_start(lambda: STARTED.append(1))


@plugin.tool(emoji="x")
@app.answers
def mudar(ids: Annotated[list[str], Field(description="ids")], filtro: dict[str, str] | None = None, n: Annotated[int, Field(ge=1, le=60)] = 5) -> dict:
    """Muda."""
    if ids == ["ruim"]:
        raise grana_kit.AppError("bad", "Escolha outro.", names=["a"], error="x")
    if ids == ["bug"]:
        raise KeyError("x")
    return {"got": [ids, filtro, n]}


@plugin.tool
@app.answers(rules=True)
def situacao() -> dict:
    """Situação."""
    return {"on": True}


@app.service("summary")
def summary(month: int = 1):
    return {"month": month}


@app.service("offline")
def offline():
    raise grana_kit.AppError("not_connected", "Conecte a conta.")


@app.confirm("order", show=lambda what: {"title": what, "rows": []}, yes="Pedir")
def order(what):
    return "Pedido."
'''
(ROOT / "__init__.py").write_text(SRC)
a = grana_test.load(ROOT / "__init__.py")
p = a.schemas["mudar"]["parameters"]
a.ok("lista e número saem dos tipos", p["properties"]["ids"]["type"] == "array" and p["properties"]["n"]["type"] == "integer" and p["required"] == ["ids"], p)
a.ok("a descrição é a docstring", a.schemas["mudar"]["description"] == "Muda.")
a.ok("lista e objeto chegam", a.tool("mudar", ids=["a"], filtro={"x": "1"}) == {"got": [["a"], {"x": "1"}, 5]})
a.ok("formato errado não roda a função", [a.tool("mudar", **x).get("error_type") for x in ({"ids": "a"}, {}, {"ids": ["a"], "n": 99}, {"ids": ["a"], "y": 1})] == ["invalid_arguments"] * 4)
a.ok("recusa do app no formato do Hermes", a.tool("mudar", ids=["ruim"]) == {"error": "Escolha outro.", "names": '["a"]', "code": "bad"}, a.tool("mudar", ids=["ruim"]))
try:
    a.tool("mudar", ids=["bug"])
    a.ok("defeito não vira recusa", False)
except KeyError:
    a.ok("defeito não vira recusa", True)
a.ok("regras na primeira ferramenta", a.tool("situacao") == {"on": True, "rules": "Regra um."})
a.ok("skill publicada", a.skills == ["regras"], a.skills)
a.ok("serviço com e sem parâmetro", a.service("summary", month=3) == {"month": 3} and a.service("summary") == {"month": 1})
a.ok("serviço recusa no formato das páginas", a.service("offline") == {"connected": False, "error": {"code": "not_connected", "message": "Conecte a conta."}})
a.plugin.order.ask("Posso?", what="Café")
a.ok("o toque chega à confirmação", a.tap("yes")["result"] == "Pedido.")
a.ok("fora do processo que fica de pé, nada começa", a.plugin.STARTED == [])


def check(src, *args):
    (ROOT / "__init__.py").write_text(src)
    r = subprocess.run([sys.executable, str(BASE / "lib" / "grana_kit.py"), str(ROOT), *args], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": motor.folder()})
    return r.returncode, r.stdout + r.stderr


rc, out = check(SRC, "mudar", json.dumps({"ids": ["a"]}), "situacao", "{}")
a.ok("conferir na máquina", rc == 0 and out.endswith("OK\n"), out)
rc, out = check(SRC.replace("def situacao", "def outra"))
a.ok("plugin.yaml diferente do código é acusado", rc == 1 and "provides_tools" in out, out)
from hermes_sdk.testing import FakeServices, TestHost  # noqa: E402

sys.argv = ["hermes", "gateway"]
with TestHost(a.plugin.plugin, services=FakeServices()) as h:
    h.call_tool("situacao", {})
a.ok("no que fica, começa uma vez", a.plugin.STARTED == [1], a.plugin.STARTED)
a.end()
