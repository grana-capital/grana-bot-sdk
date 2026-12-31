"""__NOME__: the bot's tools and what the page calls."""
import time

import grana_kit

app = grana_kit.app(__file__)
ITEMS = grana_kit.Store(app.data / "items.json")      # small private file, on the person's machine


@app.tool("__FERRAMENTA___status", "Itens do __NOME__ e as regras do app. Chame primeiro e siga as regras.", rules=True)
def status():
    return summary()


@app.tool("__FERRAMENTA___add", "Guardar um item. Só quando a pessoa pedir.", name="nome do item")
def add(name):
    name = " ".join(str(name).split())[:60]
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


register = app.register
