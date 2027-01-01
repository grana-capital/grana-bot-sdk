"""No network, no account. Run with: app testar"""
import grana_test

app = grana_test.load(__file__)
ok = app.ok

ok("começa vazio", app.service("summary") == {"items": []})
ok("guarda pela ferramenta", app.tool("__FERRAMENTA___add", name=" Café  forte ") == {"saved": "Café forte"})
ok("a página vê", app.service("summary") == {"items": ["Café forte"]})
ok("sem nome, explica", app.tool("__FERRAMENTA___add", name="")["error_type"] == "invalid_arguments")
ok("a primeira ferramenta traz as regras", "Não invente" in app.tool("__FERRAMENTA___status")["rules"])
ok("apaga uma vez", app.service("remove", name="Café forte") == {"ok": True} and app.service("remove", name="Café forte")["error"]["code"] == "not_found")
app.end()
