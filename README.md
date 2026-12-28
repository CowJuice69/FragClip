# FragClip — highlights de CS2 a partir de demos (web app local)

FragClip pega suas partidas de matchmaking da Valve, baixa a demo, detecta os melhores
momentos (multi-kills, clutches, AWP, wallbang…) e renderiza clipes em POV com o HUD real
do jogo — tudo por uma interface web rodando em `http://127.0.0.1:8765`.

O render acontece no seu PC: o CS2 é aberto via **HLAE** (com `-insecure` e perfil isolado)
para gravar o demo, e o FFmpeg compõe título, fades e efeitos. O CS2 roda em um
**desktop separado do Windows** (modo headless), então a janela do jogo não aparece na
sua área de trabalho.

> Estado: MVP local (`v0.1.0`), distribuído como **app portátil** (zip da release do GitHub
> com `FragClip.exe`) que roda em `http://127.0.0.1:8765`. **Não precisa de login nem de
> credenciais Steam** para usar.

## Baixar e usar (portátil — recomendado)

1. Baixe `FragClip-0.1.0-win64.zip` na página de **Releases** do repositório e confira o
   `SHA256SUMS.txt`.
2. Extraia em qualquer pasta (ex.: `Documentos\FragClip`) e execute **`FragClip.exe`** — o
   navegador abre em `http://127.0.0.1:8765` (se a porta 8765 estiver ocupada, usa a próxima
   livre). Os dados (demos, clipes, banco) ficam em `data\` ao lado do exe; em pastas sem
   permissão de escrita o app usa `%LOCALAPPDATA%\FragClip`.
3. Na primeira vez, abra **Ajustes → Ferramentas** e clique em **Instalar ferramentas**
   (HLAE, FFmpeg e plugin CS2 — baixados dos fontes oficiais para `data\tools`).
4. Em **Partidas**, escolha um dos caminhos (nenhum pede login):
   - **Importar do CS2** — importa as demos que o próprio CS2 baixou (Watch → Your Matches →
     Download, pasta `game\csgo\replays`);
   - **Enviar demo** ou **arraste e solte** um `.dem`/`.dem.gz`/`.dem.bz2`/`.dem.zst` na tela;
   - **Colar share code** — adiciona a partida pelo `CSGO-…` e, na tela da partida,
     **Baixar demo** com a Steam aberta e o CS2 fechado (o FragClip resolve o link pelo Game
     Coordinator usando a sessão local da Steam).
5. Confira os momentos detectados e clique em **Gerar N highlights**.

O executável é gerado por PyInstaller (`python scripts/build_release.py`). O workflow
`.github/workflows/release.yml` builda, roda um smoke test e anexa o zip + `SHA256SUMS.txt`
ao GitHub Release quando uma tag `v*` é enviada.

## Requisitos

- Windows 10/11 x64, GPU dedicada (testado em AMD RX 7600), CS2 instalado pela Steam
- Steam instalada e logada (aberta) para: iniciar o CS2 via HLAE no render e resolver a demo
  pelo share code. Não é preciso informar senha, API key ou Auth Code ao FragClip.
- Mapas (miniaturas/ícones) já vêm no pacote; HLAE/FFmpeg/plugin são baixados pelo app.

## Rodar do código (desenvolvimento)

Requer Python 3.12+ (testado com 3.14) e Node.js 20+.

```powershell
cd C:\Users\User\Documents\Opencode\FragClip
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# frontend (uma vez; gera web/dist)
cd web
npm install
npm run build
cd ..

# subir o app (servidor local + abre o navegador)
.\.venv\Scripts\python.exe -m fragclip.launcher
# ou: .\.venv\Scripts\python.exe -m fragclip   (sem abrir o navegador automaticamente)
```

`python -m fragclip.launcher --help` aceita `--port`, `--host` e `--no-browser`.

Para desenvolver o frontend com hot reload: `cd web && npm run dev`
(Vite em `http://localhost:5173`, proxy para a API na 8765).

Para gerar o portátil localmente: `.\.venv\Scripts\python.exe -m pip install pyinstaller` e
`.\.venv\Scripts\python.exe scripts\build_release.py` → `dist\FragClip\FragClip.exe`,
`dist\FragClip-0.1.0-win64.zip` e `dist\SHA256SUMS.txt`.

## Privacidade e rede

O FragClip roda inteiro na sua máquina e **não envia dados para nenhum servidor nosso** (não
há telemetria). As únicas conexões de rede são:

| Quando | Destino |
|---|---|
| Sincronizar partidas (opcional) | `api.steampowered.com` (share codes) e `steamcommunity.com` (perfil) |
| Resolver demo por share code | Steam Game Coordinator via `boiler-writter` (sessão local) + `replay*.valve.net` |
| Instalar ferramentas | GitHub (`advancedfx/advancedfx`, `akiver/boiler-writter`), `gyan.dev`/GitHub (FFmpeg), `raw.githubusercontent.com` (plugin CSDM) |

Credenciais opcionais (API key, Auth Code) ficam apenas em `config/credentials.local.json`
(ou `credentials.local.json` na pasta de dados do portátil) e nunca são devolvidas pela API.

## Configuração

### 1. Sincronização automática com a Steam (opcional)

Sem isso você usa **Importar do CS2**, **Enviar demo** (arrastar/soltar) ou **Colar share
code**. A sincronização automática serve para o FragClip buscar sozinho as partidas novas da
Valve Matchmaking.

Em **Ajustes → Sincronização automática (Steam)** (ou editando `config/credentials.local.json`, que não vai para o git):

| Campo | Onde obter |
|---|---|
| `api_key` | https://steamcommunity.com/dev/apikey |
| `steamid` | seu SteamID64 (17 dígitos) |
| `auth_code` | Steam Help → "Access to Your Match History" → Authentication Code (`AAAA-AAAAA-AAAA`) |
| `known_share_code` | um share code recente seu (`CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`), da mesma página ou de Watch → Your Matches no CS2 |

Como funciona: a Steam Web API não tem "listar partidas" para CS2. O único endpoint é
`ICSGOPlayers_730/GetNextMatchSharingCode`, que devolve **o próximo share code** a partir
de um share code conhecido (`knowncode`) usando o `auth_code`. O FragClip caminha essa
corrente para frente, guarda o cursor e adiciona as partidas novas.

### 2. Ferramentas (HLAE, FFmpeg, plugin CS2)

Em **Ajustes → Ferramentas** clique em **Instalar ferramentas** (ou
`POST /api/tools/install`). Vão para `data/tools/`:

- `hlae/` — HLAE (release oficial `advancedfx/advancedfx`)
- `ffmpeg/` — FFmpeg (gyan.dev essentials; fallback BtbN)
- `cs2-plugin/server.dll` — plugin de servidor do CS Demo Manager (MIT) que executa
  comandos de console em ticks exatos do demo

O `boiler-writter` (helper do GC, akiver, GPL-3.0-or-later) é baixado sob demanda quando
você manda baixar uma demo pelo share code.

## Usando

1. Consiga uma demo (nenhuma opção exige credenciais):
   - baixe pelo CS2 em **Watch → Your Matches → Download** e clique em **Importar do CS2**; ou
   - arraste/solte o arquivo `.dem` (`.gz/.bz2/.zst/.zip` também) na tela / **Enviar demo**; ou
   - **Colar share code**: adiciona a partida pelo código `CSGO-…` (vira uma partida com
     status "Baixar demo").
2. Para uma partida adicionada por share code, clique em **Baixar demo** com a Steam aberta e
   o CS2 fechado.
   - O FragClip resolve o link pelo Game Coordinator (via `boiler-writter`, usando a sessão
     da Steam aberta — nenhuma senha é pedida ao app).
   - Se não der para resolver automaticamente, o app pede uma URL direta do `.dem` ou o
     upload do arquivo. Links de demo da Valve expiram em ~1 mês.
   - Ao terminar o download, a análise roda automaticamente.
3. Na aba **Highlights** você vê os momentos detectados (score, título, tags, round,
   duração) e a timeline da partida. Escolha os momentos (ou deixe o "Automático (top N)").
4. **Gerar N highlights** enfileira um render por momento. A fila aparece no card acima
   da barra de ações e na página **Fila de render**.
5. Os clipes finais ficam em **Biblioteca** (player integrado, download, exclusão) e em
   `data/clips/`.

Presets de efeitos:

| Preset | O que faz |
|---|---|
| `clean` | clipe POV com fade e título discreto (rodapé) |
| `flash` | clean + flash branco rápido em cada kill |
| `hype` | flash mais forte + vinheta + título em destaque |

O EDL (Edit Decision List) de cada seleção pode ser exportado em JSON
(`GET /api/matches/{id}/edl`) e documenta exatamente os ticks, eventos e efeitos usados.

## Como funciona (pipeline)

```
share codes (Steam Web API) ──► matches (SQLite)
                                     │ baixar / enviar .dem
                                     ▼
             data/demos/<id>.dem ◄── demo baixada e descomprimida (.bz2/.gz/.zst/.zip)
                                     │ demoparser2
                                     ▼
   rounds, kills, bomb, dano, rosters, clutches ──► scoring ──► momentos (data/moments)
                                     │ EDL (ticks + eventos + preset)
                                     ▼
   CS2 + HLAE (desktop oculto, -insecure, USRLOCALCSGO isolado)
     plugin CSDM executa comandos por tick; mirv_streams → FFmpeg grava video.mp4 + áudio
                                     │
                                     ▼
   FFmpeg + Pillow: título PNG, fades, flash por kill, vinheta → data/clips/<id>.mp4
                                     │
                                     ▼
                         Biblioteca (player web)
```

Estrutura do repositório:

```
fragclip/                 backend Python (FastAPI + worker de jobs)
  main.py                 rotas /api e serving do frontend
  launcher.py             launcher do app (porta livre, abre o navegador) — entry do FragClip.exe
  config.py, db.py        caminhos (portátil/dev), settings, credenciais locais, SQLite
  sharecode.py            encode/decode de share codes (base57)
  services/
    steam.py              walk de share codes (GetNextMatchSharingCode)
    valve_gc.py           boiler-writter + parse do protobuf do GC (URL da demo)
    demo_io.py            download, detecção de compressão e extração
    ingest.py             importar demos (upload / pasta replays do CS2), dedupe por hash
    analysis.py           demoparser2 → rounds, stats, momentos
    scoring.py            pesos, tags e títulos (lógica pura)
    edl.py                presets de efeitos + EDL
    render.py             plugin CSDM, actions file, launch HLAE, watchdog
    win_desktop.py        launcher em desktop separado (headless)
    compose.py            composição FFmpeg/Pillow do clipe final
    jobs.py               fila em processo + handlers (download/analyze/render/tools)
    tools.py              localizar/instalar CS2, HLAE, FFmpeg, plugin, boiler
  data/maps.json          catálogo de mapas (nomes + assets)
web/                      frontend React + TypeScript + Vite
  public/maps/            miniaturas e ícones dos mapas (WebP)
docs/API.md               contrato da API v1
scripts/
  build_release.py        build portátil (PyInstaller → zip + SHA256SUMS)
  pyinstaller_entry.py    entry do FragClip.exe
  fetch_map_assets.py     baixa/converte miniaturas dos mapas
FragClip.spec             spec do PyInstaller (onedir)
.github/workflows/        ci.yml (testes + build) e release.yml (tag v* → GitHub Release)
tests/                    pytest (share code, scoring, EDL, actions, GC, API, launcher…)
data/                     runtime, ignorado no git (demos, clips, tools, app.db, logs)
config/                   credentials.local.json e settings.local.json (ignorados no git)
```

## Estado de validação (v0.1.0)

| Parte | Estado |
|---|---|
| Análise da demo (`demoparser2`) | ✅ validada em demos reais (73 e 26 rounds, 6 s para 644 MB) |
| API + frontend (Partidas, momentos, timeline, EDL, Ajustes, Fila, Biblioteca) | ✅ testada em headless browser contra o backend real |
| Fluxo sem credenciais (Colar share code, Importar do CS2, arrastar/soltar `.dem`) | ✅ API testada (pytest) e UI verificada em headless browser; importação de replays coberta por teste com pasta simulada |
| Instalação de HLAE/FFmpeg/plugin | ✅ via `POST /api/tools/install` (HLAE v2.194.0, FFmpeg 9.1, plugin CSDM) |
| Resolução de demo via GC (`boiler-writter`) | ✅ executou e falou com o GC; a conta testada não tinha partidas recentes no GC |
| Launcher em desktop separado (headless) | ✅ CS2 inicia e renderiza fora da área de trabalho (testado com comando simples e com CS2+HLAE) |
| Build portátil (`FragClip.exe`, PyInstaller onedir) | ✅ construído e testado localmente: sobe em ~3 s, cria `data/` e `config/` ao lado do exe, serve UI/API/mapas (200 MB descompactado; ~150 MB em zip) |
| Workflow de release (`.github/workflows/release.yml`) | ✅ preparado (build + smoke test + zip + SHA256 + GitHub Release em tag `v*`); ainda não publicado |
| **Gravação do clipe via CS2 + HLAE** | ⚠️ **ainda não confirmada de ponta a ponta**: as demos públicas usadas para testar foram gravadas em builds antigas do CS2 (13984 e 14137) e o cliente atual (1.42.0.2, 16/12/2026) não inicia o playback delas (`playdemo` fica no menu). Para validar, use uma demo gravada na build atual (partida sua recente) — o pipeline está implementado e coberto por testes unitários (actions file, comando do HLAE, composição FFmpeg) |

Para validar o render: suba o app com uma demo da build atual (**Enviar demo** na tela
Partidas), abra a partida, clique em **Gerar 1 highlight** e acompanhe a Fila. Se falhar,
o erro do job aparece na Fila e o log do job fica em `data/logs/jobs.log`.

## Segurança e avisos

- O CS2 é **sempre** iniciado com `-insecure` (exigido pelo plugin) e com
  `USRLOCALCSGO` apontando para `data/cs2-cfg` (perfil isolado; sua config real não é
  tocada). Nunca use o app enquanto estiver conectado a servidores com VAC.
- O plugin CS2 fica instalado só durante a gravação e o `gameinfo.gi` é restaurado no
  final (inclusive em erro/timeout).
- O render roda em um desktop separado do Windows; ainda assim, **não mexa no CS2 durante
  a gravação** e não use o PC para jogar ao mesmo tempo.
- Renderizar é pesado: cada clipe leva dezenas de segundos a alguns minutos (boot do CS2
  + seek + gravação ~tempo real). A fila processa um job por vez.
- Atualizações do CS2 podem quebrar o HLAE e também impedem o playback de demos gravadas
  em builds anteriores (o CS2 recusa demos de versões antigas do jogo). Use uma demo
  gravada na build atual; se a gravação falhar logo após um patch, reinstale o HLAE em
  **Ajustes → Ferramentas**.
- O modo headless usa um desktop separado do Windows para o CS2/HLAE. Feche o CS2 e não
  jogue enquanto um render estiver em andamento.
- Sua conta Steam precisa ter CS2 para o Game Coordinator responder; sem Steam aberta,
  use upload de `.dem` ou URL direta.

## Limitações conhecidas (MVP)

- Só matchmaking da Valve (Premier/Competitivo/Wingman via share code). FACEIT/ESEA podem
  ser usados enviando o `.dem`/`.gz` manualmente.
- Momentos: 2+ kills do jogador em foco na mesma rodada (agrupadas com até 15 s entre
  elas) ou qualquer clutch 1vN vencido. O jogador em foco é o SteamID configurado (se
  houver credenciais) ou o maior matador da partida.
- O executável portátil não é assinado digitalmente: o Windows SmartScreen pode pedir
  confirmação ("Mais informações → Executar assim mesmo") na primeira execução.
- O render grava só o POV do jogador em foco (sem troca de câmera, sem slow-motion, sem
  vertical 9:16, sem música). O EDL já prevê esses campos para evoluir.
- A "data da partida" só aparece quando o Game Coordinator retorna `matchtime` ou quando
  a demo é analisada por upload (nesse caso usa-se a data de adição).
- Se o clipe bruto sair sem áudio (raro), o clipe final é gerado sem áudio.
- O primeiro render em um perfil novo do CS2 pode ser mais demorado (compilação de
  shaders/configuração inicial no perfil isolado).

## Desenvolvimento

```powershell
.\.venv\Scripts\python.exe -m pytest          # testes unitários/API (sem GPU)
.\.venv\Scripts\python.exe -m fragclip       # servidor em http://127.0.0.1:8765
.\.venv\Scripts\python.exe -m fragclip.launcher  # launcher (porta livre + navegador)
.\.venv\Scripts\python.exe scripts\build_release.py  # exe portátil + zip + SHA256SUMS
.\.venv\Scripts\python.exe scripts\fetch_map_assets.py   # rebaixa miniaturas dos mapas
```

Variáveis de ambiente: `FRAGCLIP_DATA` (padrão `data/`; no exe portátil, `data/` ao lado do
`FragClip.exe` ou `%LOCALAPPDATA%\FragClip\data`), `FRAGCLIP_CONFIG` (idem), `FRAGCLIP_PORT`
(padrão 8765), `FRAGCLIP_HOST` (padrão 127.0.0.1).
O contrato completo da API está em [`docs/API.md`](docs/API.md).

### Publicando uma release

```powershell
git tag v0.1.0
git push origin v0.1.0
```

O workflow `release.yml` roda no GitHub Actions (Windows), roda os testes, builda
`FragClip.exe`, executa um smoke test do executável, gera `FragClip-0.1.0-win64.zip` +
`SHA256SUMS.txt` e publica tudo no GitHub Release da tag.

## Créditos e licenças

- Miniaturas/ícones dos mapas: [MurkyYT/cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons)
  (extraídos do jogo; assets da Valve Corporation) — convertidos para WebP por
  `scripts/fetch_map_assets.py`.
- Plugin CS2 (`server.dll`): [akiver/cs-demo-manager](https://github.com/akiver/cs-demo-manager) (MIT).
- [HLAE](https://github.com/advancedfx/advancedfx) e [FFmpeg](https://ffmpeg.org/) são
  baixados dos releases oficiais e seguem suas próprias licenças.
- `boiler-writter`: [akiver/boiler-writter](https://github.com/akiver/boiler-writter) (GPL-3.0-or-later), baixado sob demanda.
- [demoparser2](https://github.com/LaihoE/demoparser) (MIT) para leitura das demos.
- A mecânica de gravação (actions file + plugin + HLAE + `mirv_streams`) foi inspirada no
  fluxo do CS Demo Manager (MIT).
