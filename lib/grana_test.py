"""Test an app without a machine, a network or an account. Run with `app testar`.

    import grana_test
    app = grana_test.load(__file__)
    app.tool("bus_lines", text="583")      what the bot gets, already parsed
    app.service("summary")                 what the page gets
    app.tap("yes")                         the person taps the last card; answers the new card
    app.said                               messages the app sent: [{"text", "card", "cid", "notify"}]
    app.ok("name of the check", condition, extra)
    app.end()                              prints the total; exits with 1 if anything failed
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="app-test-")      # never the data of a real machine
import grana_kit  # noqa: E402


class Loaded:
    def __init__(self, root: Path):
        self.root, self.tools, self.schemas, self.services, self.skills = root, {}, {}, {}, []
        self.said, self.passed, self.failed = [], 0, []
        grana_kit.say = self._say
        grana_kit.keep_awake = lambda: None
        name = "app_" + re.sub(r"\W", "_", json.loads((root / "grana_app" / "app.json").read_text("utf-8"))["id"]
                               if (root / "grana_app" / "app.json").is_file() else root.name)
        spec = importlib.util.spec_from_file_location(name, root / "__init__.py", submodule_search_locations=[str(root)])
        self.plugin = sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.plugin)
        self.plugin.register(self)

    # -- what the engine offers to register() -------------------------------------------------------------
    def register_tool(self, name, toolset="", schema=None, handler=None, **k):
        self.tools[name], self.schemas[name] = handler, schema or {}

    def register_rpc(self, name, handler):
        self.services[name] = handler

    def register_skill(self, name, path, description=""):
        self.skills.append(name)

    def get_config(self, key, default=None):
        return default

    # -- what a test uses ---------------------------------------------------------------------------------
    def _say(self, text, *, card=None, cid="", notify=False, app=""):
        self.said.append({"text": text, "card": card, "cid": cid, "notify": notify})
        return {"id": cid or "chat", **({"notified": "sent"} if notify else {})}

    def tool(self, name, /, **inputs):
        r = self.tools[name](inputs, task_id="test")
        if not isinstance(r, str):
            raise TypeError(f"{name}: a tool answers text (json.dumps); with @app.tool this is automatic")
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


def load(file) -> Loaded:
    """The app of the repository `file` is in."""
    here = Path(file).resolve()
    return Loaded(next(p for p in (here, *here.parents) if (p / "plugin.yaml").is_file()))
