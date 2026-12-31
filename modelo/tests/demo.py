"""Example data for `app abrir`. Each function without _ is a scenario: open /demo/<function> in the browser."""


def start(plugin):
    globals()["P"] = plugin
    for name in ("Café", "Pão integral", "Azeite"):
        plugin.add(name)


def empty():
    P.ITEMS.clear()  # noqa: F821
