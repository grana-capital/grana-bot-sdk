# Formato de um app do Grana Bot

Um app é um plugin do Hermes em repositório próprio (`grana-capital/grana-bot-app-<id>`). A máquina da pessoa clona o
repositório em `plugins/<name>/`, no commit aprovado. A pasta `grana_app/` é opcional: sem ela, o app é um plugin comum, e o
catálogo mostra `name`, `version` e `description` do `plugin.yaml`.

Estrutura, campos e código em inglês. O que a pessoa lê e as skills, em português.

```
plugin.yaml        name, version, description, provides_tools, config_schema
__init__.py        plugin = Plugin(), do hermes_sdk: ferramentas, skills e o que a página e o sistema chamam
skills/<nome>/SKILL.md
grana_app/app.json, icon.svg, pages/*.html
tests/
```

## grana_app/app.json (tudo opcional, menos o que o item usado pede)
- `id`, `name`, `category`, `about` (texto longo da tela do app), `limits` (o que não faz), `changes`.
  A frase curta é a `description` do `plugin.yaml`; sem `about`, ela vale também na tela do app.
- `access`: lista de frases, o que o app acessa, como a pessoa vai ler.
- `pages`: `[{file, title, name, summary, menu, header}]` (`header: false`: a página desenha o próprio cabeçalho no celular), de `grana_app/pages/`. Endereço: `/apps/<id>` para a primeira e
  `/apps/<id>/<file sem .html>` para as outras.
  - `menu`: `true` ou `{group, icon}` pede lugar no menu principal. `group` (até 20 letras) junta páginas num botão só na barra do
    celular; `icon` é o nome de um arquivo em `grana_app/icons/<icon>.svg` (sem ele, vale o do app). O app só sugere: a página entra
    no fim, e a pessoa escolhe a ordem, a tela inicial (a primeira) e as 4 posições da barra em Configurações > Menu.
- `prepare`: script que prepara os dados da página. Roda ao instalar, ao mudar respostas e a cada sincronização com o servidor: precisa
  poder repetir sem efeito colateral. `routines`: `[{key, name, text, schedule, script, notify: true | false}]`. Com `notify: true`, o que o
  script escreve vira aviso (nada escrito = sem aviso). O canal quem escolhe é a pessoa, em Configurações > Canais.
- `services`: o que o app pode ler. Nome simples é serviço do próprio plugin: `GB.servico(nome, params)`. `grana.<nome>` é leitura da
  conta do Grana Smart: `GB.dados('grana.transacoes', params)` (a lista está em `GRANA_LER`, no `formato.py`). O servidor recusa o que não foi declarado.
- `actions`: `[nome | {name, changes: false}]`, o que a página pode pedir com `GB.acao(nome, params)`. `grana.<nome>` age na conta do
  Grana Smart (a lista está em `GRANA_FAZER`, no `formato.py`); sem o prefixo, é um serviço do próprio plugin. `changes: false` marca a que não muda
  dado: as outras páginas não precisam reler depois dela. O servidor recusa o que não foi declarado. A página pede confirmação antes do que é difícil de desfazer.
- `links`: `{nome: "https://…"}`, até 10 sites de fora. A página é isolada e não abre link sozinha: `GB.abrir('nome')`, direto no toque da pessoa, abre em outra aba.
  O endereço é fixo e fica no manifesto, para a página não poder mandar dado da pessoa nele.
- Salvar arquivo no aparelho: `GB.baixar('operacoes.csv', texto)` ou `GB.baixar('comprovante.pdf', base64, true)`, no toque da pessoa. Só pdf, csv, txt, zip e dbk,
  até 16 milhões de letras. Por enquanto só na web: os apps Android e iPhone ainda não tratam.
- `start`: `{label, prompt}`. `account`: `{title, button}`.

## Perguntas à pessoa: `config_schema`, no `plugin.yaml`
É o formato do Hermes: `chave: {type, label, description, default, required, choices}`. A tela do app desenha o formulário ao instalar e depois.
- `type`: `str`, `int`, `bool`, `list` ou `secret`. `str` com `choices` é escolha única; `list` com `choices`, várias; `list` sem, texto separado por vírgula.
- Só nossos, e o Hermes ignora: `labels` (`{valor: texto}` das `choices`), `example`, `min`, `max` e `formerly` (a chave antiga, para a resposta não se perder).
- Sem `required`, a pessoa pode deixar em branco, e a chave não vem. Resposta que deixa de valer numa versão nova volta ao padrão.
- Leitura: `APP.config()` em qualquer lugar, ou `ctx.get_config(chave)` no plugin. `secret` fica no cofre e no `.env` da máquina, nunca na tela nem nas
  respostas: `APP.secret(chave)`. O nome da variável é do sistema; `env` é recusado.

### Ir de uma página para outra
`GB.ir('detalhe', {mes: '2026-12'})` abre outra página do mesmo app, pelo nome do arquivo. `GB.ir('/apps/<id>[/<página>]')` abre a de
outro app, e `GB.ir('#openfinance')`, uma tela do sistema. Os parâmetros vão no endereço, com valor e tipo preservados (até 1.500 letras no total), e quem abre os lê em `GB.params`.
`GB.ir('', params, {trocar: true})` só atualiza os parâmetros no endereço da página atual. A tela do sistema recebe os parâmetros como texto.
Voltar mostra a anterior como estava, se ela usa `GB.aoMostrar`.

### O que a página diz e pede à área logada
- `GB.contexto({...})`: o que ela mostra agora, para o bot responder sobre "esta tela". Chame a cada desenho (até 9.000 letras). Sem isso,
  o bot sabe só qual é a página, os parâmetros e o que ela leu por último.
- `GB.valoresOcultos()`, `GB.esconderValores(true | false)` e `GB.aoEsconderValores(f)`: a pessoa esconde os valores na área logada
  inteira. `GB.reais(v)` e os gráficos já escondem; texto que vem pronto com valor passa por `GB.valor(texto)`. Redesenhe em
  `aoEsconderValores`.
- `GB.esconderBarra(true | false)`: a página pôs a própria barra no pé. `GB.abrirMenu()`: abre o menu do celular.
- Janela com `aria-modal="true"` já tira a barra do celular da frente; não precisa avisar.
- `GB.guardar(k, v)` e `GB.guardado(k)`: um guardado só para o app inteiro, que todas as páginas dele e o código (`APP.saved()`) leem. Manda só
  o que mudou, então dois aparelhos não apagam o que o outro guardou.
- `GB.pedir(texto)`: abre a conversa com o pedido escrito. Quem envia é a pessoa.

### Página que continua carregada
Ao sair, a página é escondida; ao voltar, aparece como estava e relê por trás. Só vale para a página que chama
`GB.aoMostrar(async()=>{const d=await GB.dados(...); return ()=>desenhar(d)})` (nada = não mudou). Sem isso ela carrega
do zero a cada abertura. Leitura repetida (`setTimeout`) confere `GB.visivel()` antes, para não acordar a máquina à toa.

## A página pronta: `GB.pagina` e `GB.ui`
A primeira linha é `<!-- gb:pagina -->`; `pecas=Select,Chip` acrescenta peças do design system. A página é um pedaço de HTML, sem `<html>` nem `<body>`.

`GB.pagina({titulo, fonte, desenhar, ...})`:
- `fonte`: nome do serviço ou função que devolve os dados; `params`, os parâmetros dele.
- `desenhar(d)`: devolve HTML feito com `GB.ui` ou `GB.html`. Texto solto sai escapado, então dado de fora não vira código.
- `acoes`: `{nome: (botao, k) => ...}`, o toque em `GB.ui.botao('Texto', 'nome', {k})`.
- `reler`: segundos, ou função dos dados; só relê com a página na tela. `velho: false` apaga o que estava se a leitura falhar.
- `depois(d, raiz)`: roda depois de cada desenho, para gráfico ou segunda leitura. `contexto(d)`: o que o bot sabe da tela; sem ele, os dados.
- `antes(d)`: HTML que toma o lugar da página, ou `''`. Sem ele vale `GB.ui.parada(d)`: conta não conectada, `stop` e erro do app.
- `texto`: frase embaixo do título. `largo: true`: até 1200 px, para tabela e gráfico.
- Devolve `reler()`, `reler(true)` (redesenha mesmo sem mudança), `redesenhar()`, `mostrar(dados)` e `dados`.

O serviço pode mandar o que dizer, sem código na página: `stop` (não há o que mostrar) e `notice` (faixa no topo, com `GB.ui.aviso(d.notice)`).
Os dois são `{title, text, button, go, icon, tone}`; `go` é o destino do `GB.ir`, e sem ele o botão relê.

`GB.fazer(botao, nome, params, {indo})`: pede uma ação, trava o botão e escreve a recusa ao lado dele. Devolve `null` se não aconteceu. Depois de
uma ação que muda dado, a página relê sozinha; com janela aberta, quando ela fecha. `GB.buscar(botao, nome, params)`: igual, para ler um serviço.

`GB.ui`:
- **Blocos:** `cartao`, `lista` (a linha pode abrir, com `dentro`), `fatos`, `grade`, `mais`, `vazio`, `faixa`, `aviso`, `nota`, `selo`, `dinheiro`, `icone`, `carregando`.
- **Toque:** `botao`, `acoes`, `chip`, `fita` (linha de filtros), `segmentos`.
- **Formulário:** `campo` (texto ou `opcoes`), `busca`, `escolhas` e `escolhido(nome)`, `codigo` (para copiar, com QR), `explicar(botao, texto)`.
- **Janela:** `folha({titulo, texto, corpo, botoes, reler})` e `fecharFolha()`.
- Toques prontos: `gb-fechar`, `gb-reler`, `gb-copiar` e `gb-ir` (com `k` = destino).

## O que o plugin registra
As ferramentas usam `@plugin.tool`, do `hermes_sdk`, como no README. `grana_kit.app(__file__, plugin)` publica as skills da pasta, e
`@app.service` registra com `plugin.rpc`. A forma antiga (`@app.tool` com `register = app.register`, ou `register(ctx)`) ainda carrega; não a use em app novo. `app.follow(arquivo, passo)` cria um `Follow` que se retoma
sozinho, `app.on_start(f)` roda só no processo que fica de pé e `app.log(...)` escreve no log.

A função de `@app.service` recebe os parâmetros pelo nome e devolve um dict. O nome é livre, e a página só chama os
que estão em `services` ou `actions`. Os que começam com `grana.` são ganchos do sistema: quem chama é a área logada, nunca a página.
- `grana.card`: recebe `{id, action}` do toque da pessoa e devolve `{card}`. Com `@app.confirm`, o kit já o registra e cuida de prazo, toque
  duplo e resultado incerto: prefira ele. Não registre os dois.
- `grana.account`: `{connected, text, opening, session_id}`. `grana.account_connect`: `{session_id}` ou `{error}`. `grana.account_disconnect`.
  - Entrada sem navegador: `grana.account` devolve também `fields` (`[{key, label, type: text | email | tel | code | password, example, max}]`),
    `button` e, se houver passo anterior, `back` (texto do botão de voltar). A tela desenha o formulário e chama `grana.account_connect`
    com `{fields: {key: valor}}` ou `{back: true}`; ele devolve `{ok: true}` ou `{error, field?}` (`field` marca o campo errado), e a tela lê `grana.account` de novo para o próximo passo.
    Os valores vão direto ao plugin, sem log, conversa nem banco. O app não os devolve nem os registra.
  - Sessão: em `app-data/<id>/account/`. Essa pasta sai sempre que o app é removido, mesmo se a pessoa mantém os outros dados.
  - A credencial fica no servidor, pelo vault: veja a seção seguinte. Com `oauth`, o app não registra `grana.account*`.
- `grana.leave_warning` (com `"leave_warning": true` no `app.json`; não precisa ter conta): `{text}`, o que a pessoa perde se sair agora, ou
  `{}`. A tela lê na hora e mostra antes de remover e de desconectar. Deve sair do disco, sem depender do serviço de fora.
- Cartão: `{id, title, highlight, rows: [[rótulo, valor]], note, notice, buttons: [{action, label, primary}], expires,
  state: ok | error, result}`.

## Conta em outro serviço: `grana_app/vault.json`
O servidor do Grana Bot guarda a credencial e faz as chamadas. O app entra, usa e apaga; não há como ler a credencial, nem ele nem o bot.
O arquivo é uma lista, uma entrada por login:
```json
[{
 "key": "loja", "name": "Loja", "icon": "loja",
 "hosts": ["https://api.loja.com"],
 "headers": {"User-Agent": "loja/1"},
 "send": {"header": "Authorization", "value": "Bearer {token}"},
 "login": {"method": "POST", "path": "/login", "token": "data.token", "claims": ["sub", "exp"], "returns": ["name"]},
 "ended": [401],
 "read": ["/balance"], "free": [["POST", "/search"]], "confirm": []
}]
```
- `name` e `icon` (`grana_app/icons/<icon>.svg`) são o que a pessoa vê em Conexões. Sem eles, valem os do app.
- `hosts`: os endereços deste login. Rota que começa com `/` é do primeiro; a de outro traz o endereço inteiro.
- `login`: a rota que dá o token e onde ele vem na resposta. `claims`: campos do token (JWT) que o app recebe. `returns`: campos da resposta que
  o app recebe. O token nunca vem.
- `send`: como o token vai em cada chamada. Sem ele, `Authorization: Bearer {token}`.
- `ended`: respostas que dizem que o acesso acabou, `401` ou `"403 empty"` (403 sem texto). Sem ele, `[401]`.
- `oauth` no lugar de `login`: `{authorize, token, revoke, scope}`, para serviço com tela "Autorizar". A credencial é da Grana: fale com ela antes.
- `read`, `free` e `confirm`: o que o app pode pedir, como na seção seguinte.

```python
SHOP = app.vault("loja")                 # com uma entrada só, app.vault()
r = SHOP.login({"user": u, "pass": p})   # r.ok, r.claims, r.data; na recusa, r.status e r.data com a resposta do serviço
SHOP.get("/balance")                     # o JSON, ou AppError: not_connected, not_allowed, needs_confirmation, refused, unreachable
SHOP.call("POST", "/search", {...})      # (status, JSON), sem levantar pela resposta do serviço
SHOP.status()                            # {connected, ended}
SHOP.forget()                            # apaga a credencial
```
Nos testes, `grana_test.load(__file__, vault={"loja": endereço do serviço falso})`; em `tests/demo.py`, `VAULT = {"loja": endereço}`.

## Conta por OAuth, forma antiga: `grana_app/oauth.json`
A credencial e os endereços são da Grana e ficam no servidor: fale com ela antes de começar. O app diz o que pode pedir, e o que a pessoa confirma:
```json
{
 "read": ["/bills", "/bills/[0-9]{1,12}"],
 "free": [["POST", "/search"]],
 "confirm": [{
  "method": "POST", "path": "/pay", "when": {"how": "pix"},
  "title": "Gerar o Pix?", "text": "O dinheiro só sai quando você pagar.", "button": "Gerar Pix",
  "lines": [["Mês", "month", "month"], ["Forma", "how", {"pix": "Pix"}]],
  "reads": [{"path": "/bills", "lines": [["Valor", "months.{month}.total", "money"]]}]
 }]
}
```
- As rotas são expressões regulares da rota inteira, sem `.*` nem `.+`. O que não está no arquivo não sai.
- `read`: só GET que não muda nada. `free`: `[método, rota]` que sai sem toque; use só para leitura feita por POST e mudança sem consequência.
- `confirm`: o que cobra, apaga ou muda a conta, mesmo sendo GET. O pedido fica no servidor até a pessoa tocar, e é enviado uma vez.
- `lines`: `[rótulo, campo, tipo, texto se faltar?]`. `campo` é o caminho no corpo (`items.0.price`) ou `path.<grupo>`, de `(?P<grupo>...)` na rota.
  Tipos: `month`, `year`, `date`, `money`, `money0` (aceita zero), `cpf`, `text`, `number` ou `{valor: texto}`. Campo que nenhuma linha mostra recusa o pedido.
- `reads`: o que o servidor lê no serviço para mostrar, como o valor de uma cobrança. Ele lê de novo no toque; se mudou, nada é enviado.
  `{campo}` usa um valor do pedido, e `[id={campo}]` escolhe o item de uma lista.
- `list`: `{field, name, value, type, date?, hidden?}`, uma linha por item do corpo. `hidden`: ids internos que a pessoa não vê.
- `when`: escolhe a confirmação pelo pedido; `null` é o campo ausente. `returns`: ids da resposta que a página recebe.
- No plugin: `grana_kit.post("apps_oauth", {app, metodo, rota, corpo?})` devolve `(status, {http, dados})` ou `(status, {code})`, com `not_connected`,
  `not_allowed`, `needs_confirmation` ou `unreachable`.

Vale o arquivo da versão que a Grana aprovou. Mudar a cópia na máquina não libera rota nem tira confirmação.

## O que o Grana Bot oferece ao código do app: `import grana_kit`
Já está na máquina: não copie para o repositório do app. Vale no plugin, em `prepare` e em `routines`.
- `APP = grana_kit.app(__file__)`: o app em que o arquivo está, sem repetir o id no código. `APP.data` (pasta privada), `APP.shared` (o que a página
  lê), `APP.config()` (as respostas da pessoa), `APP.saved()` (o que as páginas guardaram) e `APP.say(...)`, que assina o aviso e o cartão.
- O que o app diz fora de um turno e o botão tocado no cartão chegam ao bot sozinhos, junto da próxima mensagem da pessoa.
- `say(text, card=None, cid="", notify=False)`: mensagem na conversa, com cartão opcional. Devolve `{id}` da conversa;
  mande esse `cid` depois para trocar o mesmo cartão no lugar. Com `notify=True`, alcança a pessoa fora da conversa, no
  canal que ela escolheu, e devolve também `notified`: `sent`, `held` (recebeu um botão que abre a mensagem), `failed` ou `chat` (só no app). Levanta `RuntimeError` se a conversa não aceitou.
- `account(nome, params)`: a conta do Grana Smart, com os mesmos nomes e formato de `GB.dados('grana.<nome>')`.
- `Follow(path, step, say=APP.say)`: acompanha algo até o fim (corrida, entrega). Com `awake=segundos`, a máquina só fica ligada por esse tempo; depois ele olha quando ela estiver acordada, até `limit`. `step(job, say)` olha uma vez e devolve os segundos até a próxima, ou
  `None` no fim. Sobrevive a reinício, não duplica aviso, tenta de novo o que não saiu e segura a máquina ligada. `start(chave, **job)`,
  `stop(chave)`, `update(chave, ...)` e `jobs()`. No `register()`: `if grana_kit.in_gateway(): FOLLOW.resume()`.
- `keep_awake()`: segura a máquina ligada por 1 min; repita a cada ~20 s enquanto o trabalho durar.
- `login_browser()`: navegador nosso, só para a pessoa entrar num site, sem gravar a tela. `.create(user)` e `.close(user, id)` devolvem `(status, dict)`.
- `person_browser()`: o Chrome da própria pessoa, conectado pela extensão. `.run(*comandos)` devolve `(deu_certo, texto)`, e `.js(função)`, o texto que ela
  devolve na aba. Levanta `BrowserError`.
- `post(route, body)`: pedido ao roteador como esta máquina. `post("gstoken", {})` devolve `{base, token}` do Grana Smart.
- `Store(path)` e `write_private(path, bytes)`: arquivos pequenos e privados em `app-data/<id>/`, com trava entre processos.

## Dados
Dado da pessoa não fica na pasta do plugin. Interno: `app-data/<id>/`, com as respostas em
`config.json`. O que a página lê: `exportar/apps/<id>/`.

## Limites de hoje
- Só repositório `grana-capital/grana-bot-app-*`, revisado e em commit fixo: o plugin roda com os mesmos acessos do bot.
- Pacote até 3 MB; nome `grana-*` é reservado.

## Bibliotecas Python
Declare em `pyproject.toml` ou `python_dependencies`, como em qualquer plugin. Quem instala é o Hermes, na máquina: ele monta
um ambiente Python completo em `installs/` (~700 MB, de 2 a 10 min nas medições). O disco da pessoa cresce sozinho: a Fly soma 1 GB ao chegar em 70% de uso, até 10 GB. O app
só liga no fim; se falhar, o bot segue como estava. Imagem nova do Hermes descarta esse ambiente e instala de novo.
