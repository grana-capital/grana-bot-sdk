"""What Grana Bot offers to every app: `import grana_kit`. Contract in docs/apps-format.md.

post(route, body)   raw call to the router, as this machine
account(name, ...)  read the person's Grana Smart account
say(text, ...)      message in the chat, with an optional card; notify=True reaches the person
app(__file__, plugin)  this app: its id, folders, answers, what its pages saved, and say() already signed. Tools are Hermes' own,
                    @plugin.tool over @app.answers; @app.service, @app.confirm and app.follow are what Hermes does not have.
                    Without plugin it still works for @app.tool and `register = app.register`, the form before hermes_sdk
AppError            a refusal the person can read: raise it anywhere in a tool or service
app.confirm         what only the person's tap may do: the card, its deadline, one single run, and "I don't know if it worked"
app.vault(key)      a login in another service: Grana Bot keeps the credential and makes the calls; the app never reads it
keep_awake()        one heartbeat: the machine stays up for 1 min
login_browser()     a browser of ours where the person signs in to a site
person_browser()    the person's own Chrome, connected with the extension
Follow              something to watch until it ends (a ride, a delivery): survives restarts, never runs twice
in_gateway()        True in the process that stays up; other processes load plugins too, and exit soon
Store, write_private  small private JSON files in app-data/<id>/
"""
from __future__ import annotations

import base64
import contextlib
import fcntl
import functools
import hashlib
import hmac
import inspect
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = os.environ.get("HERMES_HOME", "/data/home")
ROUTER = os.environ.get("ROUTER_PUB", "https://in.bot.grana.capital").rstrip("/")
TOKEN_FILE = os.environ.get("GRANA_MAQUINA_TOKEN_FILE", "/grana/maquina_token")


def post(route: str, body: dict, timeout: int = 60) -> tuple[int, dict]:
    with open(TOKEN_FILE) as f:
        tok = f.read().strip()
    req = urllib.request.Request(f"{ROUTER}/m/{route}", method="POST", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def account(name: str, params: dict | None = None) -> dict:
    """Read the person's Grana Smart account: account("grana.transacoes", {...}). Same names and format as GB.dados on a page."""
    st, r = post("conta", {"nome": name, "params": params or {}})
    if st != 200:
        raise RuntimeError(r.get("erro") or f"conta {st}")
    return r["dados"]


def _turn() -> str:
    """Chat being answered right now by whoever called us; "" outside a turn of the app's chat (thread, routine, WhatsApp)."""
    try:
        from gateway.session_context import get_session_env
    except ImportError:
        return ""
    return get_session_env("HERMES_SESSION_CHAT_ID") if get_session_env("HERMES_SESSION_PLATFORM") == "grana_web" else ""


def say(text: str, *, card: dict | None = None, cid: str = "", notify: bool = False, app: str = "") -> dict:
    """Post a message to the chat, with an optional card. notify=True also reaches the person outside the
    chat, on the channel they chose; the app does not pick it. Returns {id} and, with notify=True, {notified}: "sent", "held" (they
    got a button that opens the message), "failed", or "chat" (they want it only in the app)."""
    body = {"texto": text, "cid": cid, "turno": _turn(), "notify": notify, **({"card": card} if card else {}), **({"app": app} if app else {})}
    for _ in range(4):
        st, r = post("conversa", body)
        if st == 200:
            return r
        if st != 409:            # 409: the chat is busy answering
            break
        time.sleep(5)
    raise RuntimeError(f"conversa {st}")


class AppError(Exception):
    """A refusal. code is for the log and the bot, message for the person, extra for the bot.
    From a tool or a service it leaves as {"error": {"code", "message", **extra}}, the only shape pages have to know.
    The code "not_connected" also adds connected: False, and GB.pagina offers to connect the account."""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra

    def view(self) -> dict:
        return {**self.extra, "code": self.code, "message": self.message}


class AskAgain(Exception):
    """Raised inside a confirmation when what the person read is no longer true, like a price that rose. Nothing was done: a new card
    asks again, with these fields changed and the notice on top."""

    def __init__(self, notice: str, **changed):
        super().__init__(notice)
        self.notice, self.changed = notice, changed


_JSON = {int: "integer", float: "number", bool: "boolean"}


def _inputs(fn) -> dict:
    return {k: p for k, p in inspect.signature(fn).parameters.items() if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}


def _kind(p):
    """int, float, bool or str. The annotation may be text, with `from __future__ import annotations`."""
    return {"int": int, "float": float, "bool": bool}.get(getattr(p.annotation, "__name__", p.annotation), str)


def _call(fn, given, blank=False) -> dict:
    """Calls fn with the inputs it declares, by name. null is "not given". blank=True: "" too, because models send it for what they do
    not know. A page sends "" when the person left the field empty, so there it stays "" and the app decides."""
    given, use = given if isinstance(given, dict) else {}, {}
    for k, p in _inputs(fn).items():
        v, kind = given.get(k), _kind(p)
        if v is None or (blank and v == ""):
            if p.default is p.empty:
                raise AppError("missing", f"Faltou informar: {k}.", field=k)
            continue
        if kind is bool and isinstance(v, str):
            v = {"true": True, "false": False}.get(v.strip().lower(), v)
        elif kind in (int, float) and isinstance(v, str):
            with contextlib.suppress(ValueError):
                v = kind(v.strip())
        elif kind is float and type(v) is int:
            v = float(v)
        if kind in _JSON and type(v) is not kind:
            raise AppError("invalid", f"Valor inválido em {k}.", field=k)
        use[k] = v
    if any(p.kind is p.VAR_KEYWORD for p in inspect.signature(fn).parameters.values()):
        use = {**given, **use}
    return fn(**use)


class Confirm:
    """Made by @app.confirm. ask() posts the card; the function runs only when the person taps, and once."""

    KEEP = 24 * 3600      # a decided card answers the same for a day
    SENT = "Este pedido já foi enviado, e ainda não sei o resultado. Confira antes de pedir de novo."
    UNSURE = "Não sei se deu certo. Confira antes de pedir de novo."

    def __init__(self, app, name, fn, show, yes, no, declined, ttl):
        self.app, self.name, self.fn, self.show, self.yes, self.no, self.declined, self.ttl = app, name, fn, show, yes, no, declined, ttl

    def ask(self, text: str, **data) -> dict:
        """Posts the card and returns what the tool may tell the bot. `data` (JSON) goes to show() and to the function, by name."""
        pid, card = self._new(data)
        try:
            cid = str(self.app.say(text, card=card).get("id") or "")
        except Exception:
            self.app.asked.pop(pid)
            raise
        self.app.asked.update(lambda d: d[pid].update(cid=cid) if pid in d else None)
        return {"asked": True, "expires_s": self.ttl, "notice": "Nada foi feito ainda. O cartão está na conversa: só o toque da pessoa confirma."}

    def _new(self, data: dict, cid: str = "", notice: str = "") -> tuple[str, dict]:
        pid, now = secrets.token_urlsafe(12), time.time()
        item = {"name": self.name, "data": data, "cid": cid, "notice": notice, "created": now}
        card = self._card(pid, item)          # before saving: a defect in show() leaves nothing behind

        def fn(d):
            for k in [k for k, v in d.items() if now - v["created"] > self.KEEP]:
                del d[k]
            d[pid] = item
        self.app.asked.update(fn)
        return pid, card

    @staticmethod
    def _with(fn, item: dict):
        have, args = {**item["data"], "cid": item["cid"]}, inspect.signature(fn).parameters
        return fn(**(have if any(p.kind is p.VAR_KEYWORD for p in args.values()) else {k: v for k, v in have.items() if k in args}))

    def _card(self, pid: str, item: dict, state: str = "", result: str = "") -> dict:
        c = self._with(self.show, item)
        return {**c, "id": pid, "notice": " ".join(x for x in (item["notice"], c.get("notice")) if x), "expires": int(item["created"]) + self.ttl,
                "buttons": [{"action": "yes", "label": self.yes, "primary": True}, {"action": "no", "label": self.no, "primary": False}],
                "state": state, "result": result}

    def _tap(self, pid: str, item: dict, action: str) -> dict:
        if time.time() - item["created"] > self.ttl:
            return self._card(pid, item, result="Este cartão venceu, e nada foi feito. Peça de novo.")
        if action not in ("yes", "no"):
            return self._card(pid, item)
        sent = self._card(pid, item, "error", self.SENT)

        def take(d):       # atomic, also between two copies of the plugin. If the machine stops now, the card already says "check first"
            if pid not in d or "card" in d[pid] or "next" in d[pid]:
                return False
            d[pid] = {"name": self.name, "created": item["created"], "card": sent if action == "yes" else self._card(pid, item, result=self.declined)}
            return True
        if not self.app.asked.update(take):
            return self.app._tapped(pid, action)
        if action == "no":
            return self.app.asked.read()[pid]["card"]
        try:
            state, text = "ok", str(self._with(self.fn, item) or "Feito.")
        except AskAgain as e:
            new, card = self._new({**item["data"], **e.changed}, item["cid"], e.notice)
            self.app.asked.update(lambda d: (d[pid].pop("card"), d[pid].update(next=new)))
            return card
        except AppError as e:
            state, text = "error", e.message
            self.app.log(event="app_confirm_refused", name=self.name, code=e.code)
        except Exception as e:     # it may have gone through: never say it failed, never run it again
            state, text = "error", self.UNSURE
            self.app.log(event="app_confirm_unsure", name=self.name, reason=type(e).__name__)
        card = self._card(pid, item, state, text)
        self.app.asked.update(lambda d: d[pid].update(card=card) if pid in d else None)
        return card


class App:
    """The app a file belongs to. Nothing in the app repeats its own id: copying an app and renaming it is enough."""

    def __init__(self, file, plugin=None):
        """plugin: the hermes_sdk.Plugin of __init__.py. The tools are declared on it, with @plugin.tool; here goes what is Grana Bot's."""
        here = Path(file).resolve()
        self.root = next((p for p in here.parents if (p / "plugin.yaml").is_file()), here.parent)
        self.id = self._id()
        self.data = Path(HOME) / "app-data" / self.id              # private files
        self.shared = Path(HOME) / "exportar" / "apps" / self.id   # what the page reads with GB.dados('arquivo', ...)
        self.tools, self.services, self._start = {}, {}, []
        self.confirms, self.asked = {}, Store(self.data / "confirm.json")
        self._logger = logging.getLogger(f"grana_app.{self.id}")
        self.plugin = plugin
        if plugin is not None:
            for x in self.skills():
                plugin.skill(x["name"], x["path"].relative_to(self.root), x["description"])
            plugin.setup(self._setup)

    # -- the plugin: what the bot and the pages can call. In __init__.py: `register = app.register` ----------
    def tool(self, name: str, description: str, /, *, emoji: str = "", rules: bool = False, **inputs):
        """A tool of the bot. inputs: {argument: what to put in it}. An argument without a default is required, and its annotation
        (int, float, bool) is its type; the rest is text. rules=True adds the text of the app's skills to the answer: use it in the
        tool the bot calls first, because the model may never open the skill."""
        def add(fn):
            args = _inputs(fn)
            if set(args) != set(inputs):
                raise TypeError(f"{name}: describe every argument, and only them: {sorted(set(args) ^ set(inputs))}")
            if bad := [k for k, d in inputs.items() if not isinstance(d, str)]:
                raise TypeError(f"{name}: the description of {', '.join(bad)} must be text. The type goes in the function: def f({bad[0]}: int)")
            if name in self.tools:
                raise TypeError(f"{name}: two tools with this name")
            need = [k for k, p in args.items() if p.default is p.empty]
            self.tools[name] = {"fn": fn, "emoji": emoji, "rules": rules, "schema": {"name": name, "description": description, "parameters": {
                "type": "object", "properties": {k: {"type": _JSON.get(_kind(args[k]), "string"), "description": d} for k, d in inputs.items()},
                **({"required": need} if need else {})}}}
            return fn
        return add

    def answers(self, fn=None, /, *, rules: bool = False):
        """Goes under @plugin.tool: an AppError becomes Hermes' ToolError, with its code. rules=True adds the text of the app's skills to
        the answer: use it in the tool the bot calls first, because the model may never open the skill."""
        def add(f):
            @functools.wraps(f)
            def call(*a, **k):
                from hermes_sdk import ToolError
                try:
                    r = f(*a, **k)
                except AppError as e:
                    self.log(event="app_refused", code=e.code)
                    plain = {x: v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False, default=str)
                             for x, v in e.extra.items() if x != "error"}
                    return ToolError(e.message, {**plain, **({"connected": False} if e.code == "not_connected" else {}), "code": e.code})
                if rules:
                    r = {**(r if isinstance(r, dict) else {"result": r}), "rules": "\n\n".join(x["text"] for x in self.skills())}
                return r
            call.__signature__ = inspect.signature(f, eval_str=True)      # Hermes would look the annotations up in this module
            return call
        return add(fn) if fn else add

    def _setup(self, ctx) -> None:
        if in_gateway():
            for fn in self._start:
                fn()

    def service(self, name: str, /):
        """What a page calls with GB.servico or GB.acao (declare it in app.json), or a hook of the system (grana.card, grana.account...)."""
        def add(fn):
            if name in self.services:
                raise TypeError(f"{name}: two services with this name")
            self.services[name] = fn
            if self.plugin is not None:
                self.plugin.rpc(name)(lambda ctx, params: self.run(fn, dict(params or {})))
            return fn
        return add

    def confirm(self, name: str, /, *, show, yes: str, no: str = "Agora não", declined: str = "Nada foi feito.", ttl: int = 600):
        """What spends, sends or cancels, and only the person's tap may do. show(...) returns the card: {title, highlight, rows, note}.
        Call .ask(text, **data) to post it. The function returns the sentence shown when it worked, and may raise: AppError, nothing
        was done and here is why; AskAgain, ask again with new values; any other error leaves "I don't know if it worked"."""
        def add(fn):
            if name in self.confirms:
                raise TypeError(f"{name}: two confirmations with this name")
            if not self.confirms:
                self.service("grana.card")(lambda id="", action="": {"card": self._tapped(id, action)})
            self.confirms[name] = Confirm(self, name, fn, show, yes, no, declined, ttl)
            return self.confirms[name]
        return add

    def _tapped(self, pid: str, action: str) -> dict:
        item = self.asked.read().get(pid)
        while item and "next" in item:      # it was replaced by a card with new values
            pid = item["next"]
            item, action = self.asked.read().get(pid), ""
        if item and "card" in item:
            return item["card"]
        if not item or item["name"] not in self.confirms:
            return {"id": pid, "title": "Cartão vencido", "rows": [], "buttons": [], "result": "Este cartão não vale mais. Confira antes de pedir de novo."}
        return self.confirms[item["name"]]._tap(pid, item, action)

    def follow(self, file: str, step, **options) -> "Follow":
        """A Follow kept in app-data, with notices signed by the app. It resumes by itself when the engine restarts."""
        f = Follow(self.data / file, step, **{"say": self.say, "log": self.log, **options})
        self.on_start(f.resume)
        return f

    def vault(self, key: str = "") -> "Vault":
        """An entry of grana_app/vault.json. Without key, the only one."""
        return Vault(self, key)

    def on_start(self, fn):
        """Runs once, only in the process that stays up. Other processes load plugins too, and exit soon."""
        self._start.append(fn)
        return fn

    def log(self, **what) -> None:
        self._logger.info("%s", json.dumps(what, ensure_ascii=False, default=str))

    def skills(self) -> list[dict]:
        """[{name, description, text, path}] of skills/*/SKILL.md."""
        out = []
        for p in sorted((self.root / "skills").glob("*/SKILL.md")):
            m = re.match(r"---\n(.*?)\n---\n?(.*)", p.read_text("utf-8"), re.S)
            d = re.search(r"(?m)^description:[ \t]*(.+)$", m[1]) if m else None
            if not d:
                raise ValueError(f"skills/{p.parent.name}/SKILL.md: description")
            out.append({"name": p.parent.name, "description": d[1].strip().strip("\"'"), "text": m[2].strip(), "path": p})
        return out

    def run(self, fn, given=None, blank=False):
        """fn with the given inputs; an AppError becomes the answer. Any other error goes up: it is a defect, not a refusal."""
        try:
            return _call(fn, given, blank)
        except AppError as e:
            self.log(event="app_refused", code=e.code)
            return {**({"connected": False} if e.code == "not_connected" else {}), "error": e.view()}

    def _answer(self, tool: dict, given) -> str:
        r = self.run(tool["fn"], given, blank=True)
        if tool["rules"]:
            r = {**(r if isinstance(r, dict) else {"result": r}), "rules": "\n\n".join(x["text"] for x in self.skills())}
        return json.dumps(r, ensure_ascii=False)      # the engine takes text only

    def register(self, ctx) -> None:
        for name, fn in self.services.items():
            ctx.register_rpc(name, lambda params, _fn=fn, **kw: self.run(_fn, params))
        for x in self.skills():
            ctx.register_skill(x["name"], x["path"], x["description"])
        for name, x in self.tools.items():
            ctx.register_tool(name=name, toolset=self.id, schema=x["schema"], emoji=x["emoji"],
                              handler=lambda given, _x=x, **kw: self._answer(_x, given))
        if in_gateway():
            for fn in self._start:
                fn()

    def _id(self) -> str:
        try:
            reg = json.loads(Path(HOME, ".apps.json").read_text("utf-8"))
            for aid, i in reg.items():
                if (i.get("plugin") or f"app-{aid}") == self.root.name:
                    return aid
        except (OSError, ValueError, AttributeError):
            pass
        try:   # outside a machine (tests)
            aid = json.loads((self.root / "grana_app" / "app.json").read_text("utf-8")).get("id")
        except (OSError, ValueError, AttributeError):
            aid = ""
        return aid or self.root.name.removeprefix("app-")

    def config(self) -> dict:
        """The answers the person gave in the app's settings, as they are now."""
        try:
            return json.loads((self.data / "config.json").read_text("utf-8"))
        except FileNotFoundError:
            return {}

    def secret(self, key: str) -> str:
        """An answer of type secret; "" if there is none. Read now: a changed key works without a restart."""
        name = re.sub(r"[^A-Z0-9]+", "_", f"{self.root.name}_{key}".upper()).strip("_")
        try:
            lines = Path(HOME, ".env").read_text("utf-8").splitlines()
        except FileNotFoundError:
            return ""
        v = next((ln.split("=", 1)[1] for ln in lines if ln.startswith(name + "=")), "")
        return re.sub(r"\\(.)", r"\1", v[1:-1]) if v[:1] == '"' else v

    def saved(self) -> dict:
        """What the app's pages saved with GB.guardar(key, value)."""
        st, r = post("apps", {"guardado": self.id})
        if st != 200:
            raise RuntimeError(f"saved {st}")
        out = {}
        for k, v in r["dados"].items():
            try:
                out[k] = json.loads(v)
            except ValueError:   # written with localStorage, plain text
                out[k] = v
        return out

    def say(self, text: str, *, card: dict | None = None, cid: str = "", notify: bool = False) -> dict:
        return say(text, card={**card, "app": self.id} if card else None, cid=cid, notify=notify, app=self.id)


class Login(dict):
    """What came out of Vault.login: ok, status, claims, and data: the refusal of the service, or the fields of `returns`. Never the token."""

    ok, status, claims, data = (property(lambda self, k=k: self[k]) for k in ("ok", "status", "claims", "data"))


class Vault:
    """A login in another service, declared in grana_app/vault.json. The credential stays in Grana Bot's server: there is no way to read it here.
    The approved version of the file decides the addresses, the routes, and which of them wait for the person's tap."""

    def __init__(self, app: App, key: str = ""):
        try:
            have = json.loads((app.root / "grana_app" / "vault.json").read_text("utf-8"))
        except FileNotFoundError:
            have = []
        mine = [e for e in have if not key or e["key"] == key]
        if len(mine) != 1:
            raise ValueError(f"vault: {'say which entry' if have and not key else f'no entry {key!r} in grana_app/vault.json'}")
        self.app, self.key = app, mine[0]["key"]
        try:
            title = json.loads((app.root / "grana_app" / "app.json").read_text("utf-8")).get("name") or app.id
        except FileNotFoundError:
            title = app.id
        self.title, self.name = title, mine[0].get("name") or title

    def _ask(self, **body) -> tuple[int, dict]:
        try:
            st, r = post("vault", {"app": self.app.id, "key": self.key, **body}, timeout=80)
        except (OSError, ValueError):
            raise self.unreachable() from None
        r = r if isinstance(r, dict) else {}
        if r.get("code") == "not_connected":
            raise AppError("not_connected", f"A conta {self.name} não está conectada{', porque o acesso venceu' if r.get('ended') else ''}. Abra Apps → {self.title} e conecte.",
                           ended=r.get("ended") is True)
        if r.get("code") == "not_allowed":
            raise AppError("not_allowed", f"Este app não faz isso na conta {self.name}.")
        if r.get("code") == "needs_confirmation":
            raise AppError("needs_confirmation", "Falta você confirmar na tela.")
        if st != 200:
            raise self.unreachable()
        return st, r

    def unreachable(self) -> AppError:
        """No usable answer: a write may or may not have taken effect."""
        return AppError("unreachable", f"Não consegui falar com a conta {self.name} agora. Tente de novo em instantes.")

    def status(self) -> dict:
        """{connected, ended}. ended: the service stopped accepting the access, or it expired."""
        return self._ask(status=True)[1]

    def login(self, body: dict) -> Login:
        """Signs in with the route of `login`. When it works, the token goes to the vault and does not come here."""
        r = self._ask(login=body)[1]
        return Login(ok=r.get("ok") is True, status=r.get("http"), claims=r.get("claims") or {}, data=r.get("data"))

    def call(self, method: str, path: str, body=None) -> tuple[int, object]:
        """(status, JSON) of an allowed route, whatever the service answered. Never repeats a write."""
        r = self._ask(method=method, path=path, **({} if body is None else {"body": body}))[1]
        if not isinstance(r.get("http"), int):
            raise self.unreachable()
        return r["http"], r.get("data")

    def _good(self, st: int, j):
        if st == 429 or st >= 500:
            raise self.unreachable()
        if st >= 300:
            raise AppError("refused", f"A conta {self.name} não aceitou esse pedido.", status=st)
        return j

    def get(self, path: str):
        """The JSON, or an AppError."""
        return self._good(*self.call("GET", path))

    def post(self, path: str, body=None):
        return self._good(*self.call("POST", path, body))

    def forget(self) -> None:
        """Deletes the credential, with its old versions."""
        self._ask(forget=True)


def app(file, plugin=None) -> App:
    return App(file, plugin)


def keep_awake() -> None:
    """One heartbeat: keeps the machine up for 1 min. Repeat it for longer."""
    with open(f"{HOME}/.keep-awake", "a"):
        pass
    os.utime(f"{HOME}/.keep-awake")


class BrowserError(RuntimeError):
    """The person's Chrome did not answer, or refused. The message can be shown to them."""


class LoginBrowser:
    """A browser of ours, opened only for the person to sign in to a site: not recorded, and the session is not kept there."""

    def create(self, user, mode="login"):
        return post("navegador", {"acao": "criar", "modo": mode}, 100)

    def close(self, user, sid):
        return post("navegador", {"acao": "soltar", "id": sid}, 30)


class PersonBrowser:
    """The person's own Chrome, connected with the extension. Raises BrowserError."""

    def __init__(self):
        self._sid, self._n = "", 0
        self._url = os.environ.get("GRANA_HUB_MCP") or ROUTER + "/browser/mcp"
        self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "grana_kit", "version": "1"}})
        self._rpc("notifications/initialized", None)

    @staticmethod
    def _key() -> str:
        """Derived from the machine token, because routines do not get the environment."""
        if k := os.environ.get("GRANA_BROWSER_KEY"):
            return k
        t = Path(TOKEN_FILE).read_text().strip()
        return f"gbb-{t[4:-49]}-" + hmac.new(t.encode(), b"browser-mcp", hashlib.sha256).hexdigest()[:48]

    def _rpc(self, method, params):
        self._n += 1
        body = {"jsonrpc": "2.0", "method": method, **({} if params is None else {"id": self._n, "params": params})}
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "Authorization": "Bearer " + self._key(), **({"Mcp-Session-Id": self._sid} if self._sid else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(self._url, json.dumps(body).encode(), h), timeout=90) as r:
                self._sid = r.headers.get("Mcp-Session-Id") or self._sid
                text = r.read().decode("utf-8", "replace")
        except OSError as e:
            raise BrowserError(f"navegador: {type(e).__name__}") from e
        for part in [ln[5:] for ln in text.splitlines() if ln.startswith("data:")] or [text]:
            try:
                d = json.loads(part)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("id") == self._n:
                if d.get("error"):
                    raise BrowserError("navegador recusou o pedido")
                return d.get("result") or {}
        return {}

    def run(self, *commands) -> tuple[bool, str]:
        """(worked, output). With no Chrome connected, the output says to use conectar_navegador."""
        r = self._rpc("tools/call", {"name": "browser", "arguments": {"commands": "\n".join(commands)}})
        t = "\n".join(c.get("text", "") for c in r.get("content") or [])
        return not r.get("isError") and "✗ step" not in t, t

    def js(self, code: str) -> str:
        """Runs a function in the tab and returns its whole text (base64, so the output format does not matter)."""
        f = "async () => { const v = await (" + " ".join(x.strip() for x in code.splitlines()) + ")(); "
        f += "const b = new TextEncoder().encode(String(v)); let s = ''; for (const x of b) s += String.fromCharCode(x); "
        f += "return 'GS[' + btoa(s) + ']GS'; }"
        ok, t = self.run('eval "' + f.replace('"', '\\"') + '" --max all')
        m = re.search(r"GS\[([A-Za-z0-9+/=]*)\]GS", t)
        if not ok or not m:
            raise BrowserError("a aba não respondeu")
        return base64.b64decode(m[1]).decode("utf-8", "replace")


def login_browser() -> LoginBrowser:
    return LoginBrowser()


def person_browser() -> PersonBrowser:
    return PersonBrowser()


def write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")   # two writers at once: each has its own
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


class Store:
    """A dict on disk. update() is atomic; a broken file raises instead of looking empty (it may hold the 24 h cap)."""

    def __init__(self, path: Path):
        self.path = Path(path)

    @contextlib.contextmanager
    def _lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.path.with_name(self.path.name + ".lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def read(self) -> dict:
        try:
            d = json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(d, dict):
            raise ValueError(self.path.name)
        return d

    def update(self, fn):
        """fn changes the dict in place; its return value is returned."""
        with self._lock():
            d = self.read()
            r = fn(d)
            write_private(self.path, json.dumps(d, ensure_ascii=False).encode())
            return r

    def pop(self, key):
        return self.update(lambda d: d.pop(key, None))

    def put(self, key, value) -> None:
        self.update(lambda d: d.__setitem__(key, value))

    def clear(self) -> None:
        with self._lock():
            self.path.unlink(missing_ok=True)


def in_gateway() -> bool:
    return "gateway" in " ".join(sys.argv[:2])


class Follow:
    """Watches things until they end. In register(): `if grana_kit.in_gateway(): FOLLOW.resume()`.

    step(job, say) looks once and returns the seconds until the next look, or None when it is over. `job` is a dict kept on disk:
    what step changes is saved. say(text) queues a notice, saved together with those changes and sent in order; what fails to send
    is tried again. An error in step is logged and step runs again. The machine stays up while there is a job or, with awake=seconds,
    only that long from the start: after it the machine may sleep, and the looks go on whenever it is up, until `limit`.
    One thread per job: a new copy of the plugin takes the jobs over, and the old one leaves without saving or sending."""

    RETRY, SEND_FOR, BEAT = 60, 600, 20

    def __init__(self, path: Path, step, *, limit: float = 6 * 3600, awake: float | None = None, log=None, say=None):
        self.store, self.step, self.limit, self.log = Store(path), step, limit, log or (lambda **k: None)
        self.awake = limit if awake is None else awake
        self.say = say or globals()["say"]     # APP.say signs the notices with the app
        self._changed = threading.Condition()

    def start(self, key: str, **job) -> bool:
        """False if this key is already being watched. The notices go to the chat being answered now, or to `cid`."""
        new = {"cid": _turn(), **job, "started": time.time(), "owner": secrets.token_hex(6), "notices": []}
        if not self.store.update(lambda d: d.setdefault(key, new) is new):
            return False
        self._run(key, new["owner"])
        return True

    def stop(self, key: str) -> bool:
        gone = self.store.pop(key) is not None
        self.wake()
        return gone

    def update(self, key: str, **fields) -> bool:
        ok = self.store.update(lambda d: key in d and (d[key].update(fields) or True))
        self.wake()
        return ok

    def wake(self) -> None:
        """Look again now, without waiting for the pause to end."""
        with self._changed:
            self._changed.notify_all()

    def jobs(self) -> dict:
        return {k: j for k, j in self.store.read().items() if not j.get("over")}

    def resume(self) -> int:
        def take(d):
            for j in d.values():
                j["owner"] = secrets.token_hex(6)
            return {k: j["owner"] for k, j in d.items()}
        mine = self.store.update(take) if self.store.path.exists() else {}
        for key, owner in mine.items():
            self._run(key, owner)
        return len(mine)

    def _run(self, key: str, owner: str) -> None:
        threading.Thread(target=self._loop, args=(key, owner), daemon=True, name=f"follow-{key}"[:40]).start()

    def _mine(self, key: str, owner: str) -> dict | None:
        j = self.store.read().get(key)
        return j if j and j.get("owner") == owner else None

    def _save(self, key: str, owner: str, fn) -> bool:
        return self.store.update(lambda d: d.get(key, {}).get("owner") == owner and (fn(d, d[key]) or True))

    def _loop(self, key: str, owner: str) -> None:
        end = threading.Event()
        since = (self._mine(key, owner) or {}).get("started", 0)

        def beat():
            while not end.is_set() and (self.awake >= self.limit or time.time() - since < self.awake):
                with contextlib.suppress(OSError):
                    keep_awake()
                end.wait(self.BEAT)
        threading.Thread(target=beat, daemon=True).start()
        try:
            while True:
                try:
                    pause = self._look(key, owner)
                except Exception as e:      # unreadable file, full disk: the job stays where it is
                    self.log(event="follow_error", key=key, reason=type(e).__name__)
                    pause = self.RETRY
                if pause is None:
                    return
                with self._changed:
                    self._changed.wait(max(0.0, pause))
        finally:
            end.set()

    def _look(self, key: str, owner: str) -> float | None:
        job = self._mine(key, owner)
        if job is None:
            return None
        pause = 0.0
        if not job.get("over"):
            before, said = json.loads(json.dumps(job)), []
            try:
                pause = self.step(job, said.append)
            except Exception as e:
                self.log(event="follow_step_error", key=key, reason=type(e).__name__)
                pause = self.RETRY
            if pause is not None and time.time() - job["started"] > self.limit:
                self.log(event="follow_limit", key=key)
                pause = None

            def fn(d, now):     # only what step changed: the app may have changed the job meanwhile
                kept = ("owner", "started", "notices", "over")
                now.update({k: v for k, v in job.items() if k not in kept and before.get(k) != v})
                for k in before.keys() - job.keys() - set(kept):
                    now.pop(k, None)
                now["notices"] = [*now["notices"], *said]
                if pause is None:
                    now["over"] = time.time()
            if not self._save(key, owner, fn):
                return None
        sent = self._send(key, owner)
        job = self._mine(key, owner)
        if job is None:
            return None
        if not job.get("over"):
            return pause if sent else min(pause, self.RETRY)
        if sent or time.time() - job["over"] > self.SEND_FOR:
            self.store.update(lambda d: d.get(key, {}).get("owner") == owner and d.pop(key))
            return None
        return self.RETRY

    def _send(self, key: str, owner: str) -> bool:
        while True:
            job = self._mine(key, owner)
            if job is None or not job["notices"]:
                return True
            try:
                self.say(job["notices"][0], cid=job.get("cid") or "", notify=True)
            except Exception as e:
                self.log(event="follow_notice_error", key=key, reason=type(e).__name__)
                return False
            self._save(key, owner, lambda d, now: now["notices"].pop(0) and None)


def offline(module):
    """What a loaded plugin declares, callable without the engine: .tools {name: fn(inputs) -> text}, .schemas, .services, .skills."""
    from types import SimpleNamespace
    out = SimpleNamespace(tools={}, schemas={}, services={}, skills=[])
    plugin = vars(module).get("plugin")
    if plugin is None or not hasattr(plugin, "extensions"):      # register(ctx), the old form
        class Ctx:
            def register_tool(self, name, toolset="", schema=None, handler=None, **k):
                out.tools[name], out.schemas[name] = handler, schema or {}

            def register_rpc(self, name, handler):
                out.services[name] = handler

            def register_skill(self, name, *a, **k):
                out.skills.append(name)

            def get_config(self, key, default=None):
                return default

            def __getattr__(self, name):
                return lambda *a, **k: None
        module.register(Ctx())
        return out
    from hermes_sdk import ToolError
    from hermes_sdk.commands import Rpc, RpcContext
    from hermes_sdk.testing import FakeServices, TestHost
    from hermes_sdk.tools import ArgumentError
    fake = FakeServices()
    host = TestHost(plugin, services=fake)

    def tool(name):
        def call(inputs, **_):
            try:
                r = host.call_tool(name, inputs)
            except ArgumentError as e:
                r = {"error": str(e), "error_type": "invalid_arguments"}
            if isinstance(r, ToolError):
                r = {"error": r.message, **r.details}
            return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False, allow_nan=False)
        return call
    for t in plugin.tools:
        out.tools[t.name], out.schemas[t.name] = tool(t.name), t.schema
    for x in plugin.extensions:
        if isinstance(x, Rpc):
            out.services[x.name] = lambda params=None, session_id=None, _x=x: _x.callback(RpcContext(session_id or "", fake.to_services()), params or {})
        elif type(x).__name__ == "Skill":
            out.skills.append(x.name)
    return out


def _check(args: list) -> int:
    """python grana_kit.py <plugin folder> [tool '{"json": 1}']...   loads the plugin and calls its tools in order, with empty data."""
    import importlib.util
    import tempfile
    import traceback
    os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="app-check-")      # never the person's data
    sys.pycache_prefix = os.environ["HERMES_HOME"]      # two edits in the same second and of the same size would run the old bytecode
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.argv = ["check"]
    import grana_kit as kit      # the copy the plugin imports; this file is running as __main__
    kit.say = lambda text, **k: print("say:", text) or {"id": "check"}
    sys.path += ["/data/hermes", "/opt/hermes"]      # where hermes_sdk is, on the machine
    root = Path(args[0]).expanduser().resolve()
    try:
        spec = importlib.util.spec_from_file_location("app_check", root / "__init__.py", submodule_search_locations=[str(root)])
        sys.modules["app_check"] = plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)
        tools = kit.offline(plugin).tools
        block = re.search(r"(?m)^provides_tools:[ \t]*\n((?:[ \t]*-.*\n?)*)", (root / "plugin.yaml").read_text("utf-8"))
        said = re.findall(r"-[ \t]*[\"']?([\w-]+)", block[1]) if block else []
        if sorted(said) != sorted(tools):
            print(f"FAILED: provides_tools in plugin.yaml has {sorted(said)}, the code has {sorted(tools)}")
            return 1
        print("loaded:", ", ".join(sorted(tools)))
        for name, given in zip(args[1::2], args[2::2]):
            print(f"{name}:", tools[name](json.loads(given)))
    except Exception:
        traceback.print_exc(file=sys.stdout)
        print("FAILED")
        return 1
    missing = sorted(set(tools) - set(args[1::2]))
    print("OK" + (f". Not called yet: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or len(sys.argv) % 2:
        sys.exit(_check.__doc__)
    _rc = _check(sys.argv[1:])
    sys.stdout.flush()
    os._exit(_rc)      # threads of the app do not hold the check
