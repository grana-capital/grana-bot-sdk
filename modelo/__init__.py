"""__NOME__: the bot's tools and what the page calls."""
import time
from typing import Annotated

import grana_kit
from hermes_sdk import Plugin
from pydantic import Field

plugin = Plugin()
app = grana_kit.app(__file__, plugin)
ITEMS = grana_kit.Store(app.data / "items.json")      # small private file, on the person's machine


@plugin.tool
@app.answers(rules=True)
def __FERRAMENTA___status() -> dict:
    """Itens do __NOME__ e as regras do app. Chame primeiro e siga as regras."""
    return summary()


@plugin.tool
@app.answers
def __FERRAMENTA___add(name: Annotated[str, Field(description="nome do item", min_length=1)]) -> dict:
    """Guardar um item. Só quando a pessoa pedir."""
    name = " ".join(name.split())[:60]
    if len(ITEMS.read()) >= 50:
        raise grana_kit.AppError("too_many", "Já há 50 itens. Apague um antes.")
    ITEMS.put(name.lower(), {"name": name, "at": time.time()})
    return {"saved": name}


@app.service("summary")
def summary():
    return {"items": [v["name"] for v in sorted(ITEMS.read().values(), key=lambda v: v["at"])]}


@app.service("remove")
def remove(name):
    if not ITEMS.pop(str(name).lower()):
        raise grana_kit.AppError("not_found", "Este item já não existe.")
    return {"ok": True}

