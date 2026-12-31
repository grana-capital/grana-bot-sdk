# SDK do Grana Bot

Tudo para criar um app do Grana Bot. Um app é um plugin do Hermes, em repositório próprio, com páginas opcionais.

## Primeiro app

Precisa de Python 3.12 e `pip install pyyaml`.

```
git clone https://github.com/grana-capital/grana-bot-sdk
python grana-bot-sdk/app novo minha-lista "Minha Lista"
python grana-bot-sdk/app conferir grana-bot-app-minha-lista
```

O app já nasce com uma ferramenta para o bot, uma página, um teste e o CI. Mude a partir daí:

- `__init__.py`: o que o bot e a página chamam;
- `grana_app/pages/<id>.html`: a página;
- `grana_app/app.json`: o que aparece no catálogo e o que a página pode usar;
- `skills/<id>/SKILL.md`: quando e como o bot usa o app;
- `tests/demo.py`: dados de exemplo para ver o app no navegador.

## Comandos

- `app novo <id> "<Nome>"`: cria a pasta.
- `app conferir [pasta]`: formato, código, página e testes. Diz o que corrigir.
- `app testar [pasta]`: só os testes.
- `app abrir [pasta] [porta]`: mostra o app na área logada de verdade, com dados falsos. Precisa do código do Grana Bot em `GRANA_BOT`.
- `app publicar [pasta]`: confere e manda para o GitHub. Para chegar às pessoas, a Grana ainda aprova o commit no catálogo.

## O plugin

```python
import grana_kit

app = grana_kit.app(__file__)


@app.tool("bus_lines", "Achar linhas de ônibus.", text="ex.: 583 ou Leblon")
def lines(text):
    if not text.strip():
        raise grana_kit.AppError("missing", "Diga a linha ou o terminal.")
    return {"lines": [...]}


@app.service("summary")
def summary():
    return {"saved": [...]}


register = app.register
```

- Argumento sem valor padrão é obrigatório. A anotação `int`, `float` ou `bool` vira o tipo; o resto é texto.
- `AppError(código, mensagem)` é a recusa que a pessoa lê. Chega ao bot e à página como `{"error": {"code", "message"}}`.
- `rules=True` manda as regras das skills junto da resposta. Use na ferramenta que o bot chama primeiro.

## O que só a pessoa confirma

Gastar, enviar ou cancelar passa por um cartão na conversa. A ferramenta mostra o cartão; só o toque da pessoa roda a função, e uma vez:

```python
@app.confirm("order", yes="Pedir", no="Não pedir",
             show=lambda item, cents: {"title": item, "highlight": f"R$ {cents / 100:.2f}"})
def order(item, cents):
    now = price(item)
    if now > cents:
        raise grana_kit.AskAgain("O preço subiu.", cents=now)      # cartão novo, com o valor novo
    buy(item)
    return "Pedido feito."


@app.tool("shop_order", "Preparar um pedido. A pessoa confirma no cartão.", item="o que pedir")
def prepare(item):
    return order.ask("Confira o pedido.", item=item, cents=price(item))
```

- O cartão vale 10 minutos (`ttl`). Tocar de novo mostra o mesmo resultado, sem repetir.
- `AppError`: nada foi feito, e a pessoa lê o motivo. Use só quando tiver certeza.
- Qualquer outro erro, como falta de resposta: o cartão diz que não sabe se deu certo, e nada se repete.
- No teste: `app.tap("yes")` toca no último cartão.

## A página

```html
<!-- gb:pagina -->
<script>
const {ui}=GB;
GB.pagina({titulo:'Ônibus', fonte:'summary',
  desenhar:d=>ui.lista({titulo:'Pontos', itens:d.saved.map(v=>({titulo:v.name, texto:v.stop}))})});
</script>
```

`GB.pagina` cuida de carregar, falhar, tentar de novo, conta não conectada, valores escondidos e celular. `GB.ui` tem as peças do
design system. Contrato completo: [docs/formato.md](docs/formato.md).
