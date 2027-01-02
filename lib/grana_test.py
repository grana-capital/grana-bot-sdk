"""Test an app without a machine, a network or an account. Run with `app testar`.

    import grana_test
    app = grana_test.load(__file__)
    app.tool("bus_lines", text="583")      what the bot gets, already parsed
    app.service("summary")                 what the page gets
    app.tap("yes")                         the person taps the last card; answers the new card
    app.said                               messages the app sent: [{"text", "card", "cid", "notify"}]
    app.ok("name of the check", condition, extra)
    app = grana_test.load(__file__, vault={"jae": fake.api})   the vault, with the real rules, calling a fake service
    app.vault["jae"]                       what it keeps: {"token", ...}; empty when disconnected
    app.end()                              prints the total; exits with 1 if anything failed
"""
import base64
import http.client
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="app-test-")      # never the data of a real machine
import grana_kit  # noqa: E402


class FakeVault(dict):
    """The server's side of app.vault(): {entry: what is kept}. Same file, same routes, another address."""

    def __init__(self, root: Path, where: dict):
        sys.path.append(str(Path(__file__).resolve().parents[1]))
        import formato
        self.where = where
        self.entries = {e["chave"]: e for e in formato.ler_vault(str(root.parent), root.name)}
        self.down = False
        super().__init__({k: {} for k in self.entries})

    def _send(self, e, method, path, body, token=""):
        h = {"Accept": "application/json", **e["cabecalhos"]}
        if token:
            h[e["envio"][0]] = e["envio"][1].replace("{token}", token)
        if body is not None:
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.where[e["chave"]] + path, method=method, headers=h, data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as x:
            return x.code, x.read()
        except (OSError, http.client.HTTPException):
            return 0, b""

    def post(self, b):
        e = self.entries[b["key"]]
        kept = self[b["key"]]
        on = bool(kept.get("token")) and kept.get("exp", 9e9) > time.time()
        if self.down:
            return 502, {"code": "unreachable"}
        if b.get("status"):
            return 200, {"connected": on, "ended": bool(kept) and not on}
        if b.get("forget"):
            self[b["key"]] = {}
            return 200, {"ok": True}
        if "login" in b:
            g = e["login"]
            st, raw = self._send(e, g["metodo"], g["rota"], b["login"])
            j = json.loads(raw) if raw.strip() else None
            if not st or st >= 500:
                return 502, {"code": "unreachable"}
            if st >= 300:
                return 200, {"ok": False, "http": st, "data": j}
            tok = j
            for p in g["token"].split("."):
                tok = tok[p]
            claims = {}
            if g["dados"]:
                p = tok.split(".")[1]
                claims = {k: v for k, v in json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).items() if k in g["dados"]}
            self[b["key"]] = {"token": tok, **({"exp": claims["exp"]} if "exp" in claims else {})}
            return 200, {"ok": True, "http": st, "claims": claims, "data": {k: j[k] for k in g["devolve"] if k in j}}
        if not any(b["method"] == m and re.fullmatch(r, b["path"]) for m, r in e["rotas"]):
            return 403, {"code": "not_allowed"}
        if any(b["method"] == t["metodo"] and re.fullmatch(t["rota"], b["path"]) for t in e["toque"]):
            return 202, {"code": "needs_confirmation"}
        if not on:
            return 409, {"code": "not_connected", "ended": bool(kept)}
        st, raw = self._send(e, b["method"], b["path"], b.get("body"), kept["token"])
        if not st:
            return 502, {"code": "unreachable"}
        if any(st == n and (not empty or not raw.strip()) for n, empty in e["fim"]):
            self[b["key"]] = {"ended": True}
            return 409, {"code": "not_connected", "ended": True}
        return 200, {"http": st, "data": json.loads(raw) if raw.strip() else None}


class Loaded:
    def __init__(self, root: Path, vault: dict | None = None):
        self.root = root
        self.vault = FakeVault(root, vault or {})
        post = grana_kit.post
        grana_kit.post = lambda route, body, timeout=60: self.vault.post(json.loads(json.dumps(body))) if route == "vault" else post(route, body, timeout)
        self.said, self.passed, self.failed = [], 0, []
        grana_kit.say = self._say
        grana_kit.keep_awake = lambda: None
        name = "app_" + re.sub(r"\W", "_", json.loads((root / "grana_app" / "app.json").read_text("utf-8"))["id"]
                               if (root / "grana_app" / "app.json").is_file() else root.name)
        spec = importlib.util.spec_from_file_location(name, root / "__init__.py", submodule_search_locations=[str(root)])
        self.plugin = sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.plugin)
        have = grana_kit.offline(self.plugin)
        self.tools, self.schemas, self.services, self.skills = have.tools, have.schemas, have.services, have.skills

    # -- what a test uses ---------------------------------------------------------------------------------
    def _say(self, text, *, card=None, cid="", notify=False, app=""):
        self.said.append({"text": text, "card": card, "cid": cid, "notify": notify})
        return {"id": cid or "chat", **({"notified": "sent"} if notify else {})}

    def tool(self, name, /, **inputs):
        r = self.tools[name](inputs, task_id="test")
        if not isinstance(r, str):
            raise TypeError(f"{name}: a tool answers text (json.dumps); with @plugin.tool this is automatic")
        return json.loads(r)

    def service(self, name, /, **params):
        return json.loads(json.dumps(self.services[name](params, session_id=None)))

    def tap(self, action="yes", id=""):
        id = id or next(m["card"]["id"] for m in reversed(self.said) if m["card"])
        return self.service("grana.card", id=id, action=action)["card"]

    def ok(self, name, condition, extra=""):
        self.passed += bool(condition)
        if not condition:
            self.failed.append(name)
        print(("ok     " if condition else "FALHOU ") + name + (f"   {str(extra)[:600]}" if extra != "" and not condition else ""))

    def end(self):
        print(f"{self.passed} ok, {len(self.failed)} falhas", flush=True)
        os._exit(1 if self.failed or not self.passed else 0)      # threads of the app do not hold the test


def load(file, vault: dict | None = None) -> Loaded:
    """The app of the repository `file` is in. vault: {entry of vault.json: address of the fake service}."""
    here = Path(file).resolve()
    return Loaded(next(p for p in (here, *here.parents) if (p / "plugin.yaml").is_file()), vault)
