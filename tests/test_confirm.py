"""app.confirm: what only the person's tap may do. No network. python3 tests/test_confirm.py"""
import json
import os
import sys
import tempfile
import threading
import time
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


ROOT = Path(HOME, "plugins", "app-teste")
ROOT.mkdir(parents=True)
(ROOT / "plugin.yaml").write_text("name: app-teste\n")
SAID, RAN, DO = [], [], {"fn": lambda: "Pedido feito."}
K.say = lambda text, **k: SAID.append({"text": text, **k}) or {"id": "chat-1"}


def load():
    app = K.app(ROOT / "__init__.py")

    @app.confirm("order", show=lambda what, cents: {"title": what, "highlight": f"R$ {cents / 100:.2f}", "rows": [["Item", what]], "note": "n"},
                 yes="Pedir", no="Não pedir", declined="Nada foi pedido.")
    def order(what, cents, cid=""):
        RAN.append((what, cents, cid))
        return DO["fn"]()
    return app, order


APP, ORDER = load()
tap = lambda pid, action="yes", app=None: (app or APP).run((app or APP).services["grana.card"], {"id": pid, "action": action})["card"]  # noqa: E731


def ask(cents=100):
    r = ORDER.ask("Confira.", what="Café", cents=cents)
    return r, SAID[-1]["card"]


r, c = ask()
ok("pedir só mostra o cartão", RAN == [] and c["title"] == "Café" and [b["label"] for b in c["buttons"]] == ["Pedir", "Não pedir"] and c["app"] == "teste")
ok("o bot não recebe o id do cartão", c["id"] not in json.dumps(r) and r["asked"] is True)
ok("ação desconhecida não confirma", tap(c["id"], "sim")["result"] == "" and RAN == [])
d = tap(c["id"])
ok("o toque faz, e a função sabe a conversa", RAN == [("Café", 100, "chat-1")] and (d["state"], d["result"]) == ("ok", "Pedido feito."))
ok("tocar de novo mostra o mesmo e não repete", tap(c["id"]) == d and tap(c["id"], "no") == d and len(RAN) == 1)
ok("outra cópia do plugin também não repete", tap(c["id"], app=load()[0]) == d and len(RAN) == 1)
_, c = ask()
ok("recusar não faz nada, nem depois", tap(c["id"], "no")["result"] == "Nada foi pedido." and tap(c["id"])["result"] == "Nada foi pedido." and len(RAN) == 1)

_, c = ask()
DO["fn"] = lambda: time.sleep(0.3) or "Pedido feito."
apps, out = [APP, load()[0], load()[0]], []
ts = [threading.Thread(target=lambda a=apps[i % 3]: out.append(tap(c["id"], app=a))) for i in range(9)]
[t.start() for t in ts], [t.join() for t in ts]
ok("nove toques juntos, em três cópias: uma vez", len(RAN) == 2 and [x["state"] for x in out].count("ok") == 1, out)
ok("quem chegou no meio lê que já foi enviado", all(x["result"] == K.Confirm.SENT for x in out if x["state"] != "ok") and tap(c["id"])["state"] == "ok")


def boom():
    raise OSError("timeout")


def refuse():
    raise K.AppError("closed", "A loja fechou.")


_, c = ask()
DO["fn"] = boom
ok("erro inesperado: não sei se deu certo, e não repete", tap(c["id"])["result"] == K.Confirm.UNSURE and tap(c["id"])["result"] == K.Confirm.UNSURE and len(RAN) == 3)
_, c = ask()
DO["fn"] = refuse
ok("recusa do app aparece no cartão", (tap(c["id"])["state"], tap(c["id"])["result"]) == ("error", "A loja fechou.") and len(RAN) == 4)


class Stop(BaseException):
    """The machine went down in the middle."""


def down():
    raise Stop


_, c = ask()
DO["fn"] = down
try:
    tap(c["id"])
except Stop:
    pass
ok("a máquina caiu no meio: diz para conferir e não repete", tap(c["id"], app=load()[0])["result"] == K.Confirm.SENT and len(RAN) == 5)


def rose():
    raise K.AskAgain("O preço subiu.", cents=150)


_, c = ask()
DO["fn"] = rose
new = tap(c["id"])
ok("valor mudou: cartão novo, com o valor novo", new["id"] != c["id"] and new["highlight"] == "R$ 1.50" and new["notice"] == "O preço subiu." and new["result"] == "")
DO["fn"] = lambda: "Pedido feito."
n = len(RAN)
ok("tocar no antigo não confirma o novo", tap(c["id"])["id"] == new["id"] and len(RAN) == n)
ok("tocar no novo faz com o valor novo", tap(new["id"])["state"] == "ok" and RAN[-1] == ("Café", 150, "chat-1"))
ok("e o antigo passa a mostrar o resultado", tap(c["id"])["result"] == "Pedido feito.")

_, c = ask()
_t, time.time = time.time, lambda: _t() + 601
ok("vencido não faz", "venceu" in tap(c["id"])["result"] and len(RAN) == n + 1)
time.time = _t
ok("cartão desconhecido não faz", tap("x" * 16)["title"] == "Cartão vencido" and len(RAN) == n + 1)
K.say = lambda *a, **k: boom()
n = len(APP.asked.read())
try:
    ask()
except OSError:
    pass
ok("cartão que não chegou à conversa não fica valendo", len(APP.asked.read()) == n)
ok("o guardado não mantém os dados depois de decidido", all("data" not in v for v in APP.asked.read().values() if "card" in v))
print(f"TUDO OK ({N})")
