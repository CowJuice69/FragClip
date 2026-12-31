<div align="center">

<h1><img src="web/public/favicon.svg" alt="" width="40"> FragClip</h1>

### Transforme suas demos de CS2 em clipes POV com o HUD real — grátis, no seu PC e sem login.

[![License: MIT](https://img.shields.io/badge/license-MIT-ff8a2a?style=for-the-badge)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.1.0-ff8a2a?style=for-the-badge)](#comecar)
[![CI](https://img.shields.io/github/actions/workflow/status/CowJuice69/FragClip/ci.yml?branch=master&style=for-the-badge&label=CI)](https://github.com/CowJuice69/FragClip/actions/workflows/ci.yml)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-2f81f7?style=for-the-badge&logo=windows11&logoColor=white)](#comecar)
[![No account · no cloud](https://img.shields.io/badge/no%20account%20%C2%B7%20no%20cloud-100%25%20local-2f81f7?style=for-the-badge)](#privacidade)
[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/cowjuice69)

<img src="docs/screenshots/partidas.png" alt="Tela de Partidas do FragClip: lista de partidas, momentos detectados, timeline de rounds e botão Gerar highlights" width="900">

*Escolha os momentos, ajuste o preset e clique em **Gerar highlights** — o resto acontece no seu PC.*
</div>

## ✨ O que é o FragClip?

O **FragClip** pega suas partidas de matchmaking da Valve, baixa a demo, encontra os melhores momentos — multi-kills, clutches, AWP, wallbangs… — e renderiza clipes em **POV com o HUD real do CS2**.

Tudo roda no seu computador, por uma interface web local em `http://127.0.0.1:8765`:

- 🎯 **Momentos no automático** — o FragClip analisa a demo e pontua cada jogada; você escolhe os melhores ou deixa o **Automático (top 5)**.
- 🎬 **Clipes POV com HUD real** — o CS2 é aberto via **HLAE** em um desktop separado e isolado, e o **FFmpeg** monta o vídeo final com título, fades e efeitos.
- 📥 **Demo sem complicação** — importe do CS2, arraste e solte um `.dem` ou cole um **share code**. Nenhuma opção pede login ou senha.
- 🎨 **Três estilos de clipe** — `Clean`, `Flash` e `Hype`, em 1080p60 ou 720p60.
- 🗂️ **Tudo organizado** — fila de render, biblioteca com player integrado, timeline de rounds, estatísticas dos times e exportação de EDL.
- 🔒 **100% local** — sem conta, sem assinatura e sem telemetria.

> **Estado (v0.1.0):** MVP em desenvolvimento. A análise das demos e a interface já funcionam; a gravação automática via CS2 + HLAE ainda está sendo validada com demos da build atual do CS2. Veja os detalhes em [Para programadores](#dev).

<a name="comecar"></a>
## 🚀 Começar em 4 passos

> **Requisitos:** Windows 10/11 x64 · GPU dedicada (testado em AMD RX 7600) · CS2 instalado pela Steam. A Steam precisa estar aberta para renderizar e para baixar demos por share code — o FragClip nunca pede sua senha, API key ou Auth Code.

1. **Abra o app a partir do código.** A versão portátil (`FragClip.exe`, sem instalar nada) **chega em breve**. Por enquanto, baixe este repositório e siga **Correr a partir do código** em [Para programadores](#dev) — são poucos comandos, com Python 3.12+ e Node.js 20+. O navegador abre em `http://127.0.0.1:8765` (se a porta estiver ocupada, o app usa a próxima livre; se o FragClip já estiver aberto, ele só reabre a página). Seus dados — demos, clipes e banco — ficam em `data\`, na pasta do projeto.
2. **Instale as ferramentas uma vez.** Em **Ajustes → Ferramentas**, clique em **Instalar ferramentas**. O FragClip baixa HLAE, FFmpeg e o plugin CS2 dos fontes oficiais para `data\tools\`.
3. **Traga uma demo.** Em **Partidas**, escolha uma das opções — todas funcionam sem credenciais:
    - **Importar do CS2** — baixe a demo no jogo em **Watch → Your Matches → Download** e clique em **Importar do CS2**.
    - **Enviar demo** — arraste e solte um `.dem` (ou `.dem.gz`, `.bz2`, `.zst`, `.zip`) na tela, ou clique em **Enviar demo**.
    - **Colar share code** — adicione a partida com o código `CSGO-…` e, na tela da partida, clique em **Baixar demo** com a Steam aberta e o CS2 fechado. O FragClip resolve o link pelo Game Coordinator usando a sessão local da Steam.
4. **Gere seus clipes.** Abra a partida, confira os momentos em **Highlights**, ajuste **Efeitos** e **Saída** e clique em **Gerar N highlights**. Acompanhe em **Fila de render**; os clipes prontos ficam em **Biblioteca** e em `data\clips\`.

> 💡 **Quer o `.exe` desde já?** Dá para gerar o portátil no seu PC — os comandos também estão em [Para programadores](#dev).

## 🎨 Por dentro do app

<p align="center">
  <img src="docs/screenshots/estatisticas.png" alt="Aba de Estatísticas do FragClip com os dois times, K/D/A, ADR e HS%" width="445">
  <img src="docs/screenshots/efeitos.png" alt="Página de Efeitos do FragClip com os presets Clean, Flash e Hype" width="445">
</p>

**Presets de efeitos**

| Preset | O que faz | Ideal para |
|---|---|---|
| `Clean` | Clipe POV com fade e título discreto no rodapé. | Compartilhar o momento sem distração. |
| `Flash` | Clean + flash branco rápido em cada kill. | Destacar cada abate. |
| `Hype` | Flash mais forte + vinheta + título em destaque. | Energia de montagem. |

A saída padrão é **1080p60** (também disponível em **720p60**). A aba **Estatísticas** mostra K/D/A, ADR e HS% dos dois times; a **Round timeline** deixa clicar em um round com momento para ir direto a ele. Cada seleção pode ser exportada como **EDL (JSON)** pelo botão **Exportar EDL**, com os ticks, eventos e efeitos usados.

<a name="privacidade"></a>
## 🔒 Privacidade e rede

O FragClip roda inteiro na sua máquina e **não envia dados para nenhum servidor nosso** (não há telemetria). As únicas conexões de rede são:

| Quando | Destino |
|---|---|
| Sincronizar partidas (opcional) | `api.steampowered.com` (share codes) e `steamcommunity.com` (perfil) |
| Resolver demo por share code | Steam Game Coordinator via `boiler-writter` (sessão local) + `replay*.valve.net` |
| Instalar ferramentas | GitHub (`advancedfx/advancedfx`, `akiver/boiler-writter`), `gyan.dev`/GitHub (FFmpeg) e `raw.githubusercontent.com` (plugin CS2) |

Credenciais opcionais (API key, Auth Code) ficam apenas em `config/credentials.local.json` (ou `credentials.local.json` na pasta de dados do portátil) e nunca são devolvidas pela API.

<details>
<summary><b>🔄 Quero sincronização automática com a Steam (opcional)</b></summary>

<br>

Sem configurar nada, você já pode usar **Importar do CS2**, **Enviar demo** ou **Colar share code**. A sincronização automática serve para o FragClip buscar sozinho as partidas novas da Valve Matchmaking.

Em **Ajustes → Sincronização automática (Steam)** (ou editando `config/credentials.local.json`, que não vai para o git):

| Campo | Onde obter |
|---|---|
| `api_key` | https://steamcommunity.com/dev/apikey |
| `steamid` | seu SteamID64 (17 dígitos) |
| `auth_code` | Steam Help → "Access to Your Match History" → Authentication Code (`AAAA-AAAAA-AAAA`) |
| `known_share_code` | um share code recente seu (`CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`), da mesma página ou de Watch → Your Matches no CS2 |

**Como funciona:** a Steam Web API não tem "listar partidas" para CS2. O único endpoint é `ICSGOPlayers_730/GetNextMatchSharingCode`, que devolve **o próximo share code** a partir de um share code conhecido (`knowncode`) usando o `auth_code`. O FragClip caminha essa corrente para frente, guarda o cursor e adiciona as partidas novas.

</details>

<a name="faq"></a>
## ❓ Dicas e problemas comuns

**O Windows SmartScreen diz que o app não é reconhecido.**
O `FragClip.exe` ainda não é assinado digitalmente. Clique em **Mais informações → Executar assim mesmo**.

**Não consigo baixar a demo pelo share code.**
Confira se a Steam está aberta, o CS2 fechado e se a conta tem CS2. O download usa o Game Coordinator via `boiler-writter` (sessão local da Steam). Se não resolver automaticamente, o app oferece informar uma URL direta ou enviar o arquivo `.dem`. Links de demo da Valve expiram em cerca de 1 mês.

**O render falhou ou o `playdemo` fica no menu do jogo.**
O CS2 não toca demos gravadas em builds antigas. Use uma demo gravada na build atual. Se o jogo acabou de receber um patch, clique em **Reinstalar** no HLAE em **Ajustes → Ferramentas** e tente de novo.

**O render demora muito.**
É normal: cada clipe abre o CS2, procura o momento na demo e grava em tempo quase real — de dezenas de segundos a alguns minutos por clipe. A fila processa um job por vez. Feche o CS2 antes de gerar clipes (com o jogo aberto o render nem começa) e não jogue durante a gravação; o primeiro render em um perfil novo do CS2 também pode demorar mais (compilação de shaders).

**O clipe saiu sem áudio.**
Pode acontecer raramente; o clipe final é gerado mesmo sem áudio. Vale conferir se a saída de áudio do Windows não está muda ou em um dispositivo desconectado e tentar de novo.

**Onde ficam meus dados e clipes?**
Em `data\`, na pasta do projeto (ou ao lado do `FragClip.exe`, no portátil) — demos, clipes em `data\clips\`, banco em `data\app.db` e logs em `data\logs\`. Se a pasta do executável não tiver permissão de escrita, o app usa `%LOCALAPPDATA%\FragClip\`.

**Preciso de conta Steam, API key ou Auth Code?**
Não. O fluxo normal (**Importar do CS2**, **Enviar demo** e **Colar share code**) não pede credenciais. A sincronização automática com a Valve é opcional — veja [Privacidade e rede](#privacidade) acima.

**Só funciona com partidas da Valve?**
Sim, no fluxo automático (Premier/Competitivo/Wingman via share code). Para FACEIT, ESEA ou outras plataformas, envie o `.dem` manualmente. O POV é o jogador em foco: o SteamID configurado (se houver credenciais) ou o maior matador da partida.

**O FragClip mexe na minha conta ou na minha config do CS2?**
O CS2 é sempre iniciado com `-insecure` e um perfil isolado (`data/cs2-cfg`); sua config real não é tocada. O plugin CS2 fica instalado só durante a gravação e o `gameinfo.gi` é restaurado no final, inclusive em erro ou timeout; se o FragClip for fechado no meio, a limpeza acontece na próxima vez que ele abrir. Ainda assim, não use o app conectado a servidores com VAC.

## 🧱 Limitações conhecidas (v0.1.0)

- Só matchmaking da Valve no fluxo por share code. FACEIT/ESEA podem ser usados enviando o `.dem`/`.gz` manualmente.
- Momentos detectados: 2+ kills do jogador em foco na mesma rodada (agrupadas com até 15 s entre elas) ou qualquer clutch 1vN vencido.
- O render grava só o POV do jogador em foco — sem troca de câmera, slow-motion, vertical 9:16 ou música. O EDL já prevê esses campos para evoluir.
- O executável portátil não é assinado digitalmente (SmartScreen pode pedir confirmação).
- A "data da partida" só aparece quando o Game Coordinator retorna `matchtime` ou quando a demo é analisada por upload (nesse caso usa-se a data de adição).
- Se o clipe bruto sair sem áudio (raro), o clipe final é gerado sem áudio.
- O primeiro render em um perfil novo do CS2 costuma ser mais demorado.

<a name="dev"></a>
## 🧑‍💻 Para programadores

<details>
<summary><b>Correr a partir do código</b></summary>

<br>

Requer **Python 3.12+** (testado com 3.14) e **Node.js 20+**.

```powershell
cd FragClip
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# frontend (uma vez; gera web/dist)
cd web
npm install
npm run build
cd ..

# sobe o app (servidor local + abre o navegador)
.\.venv\Scripts\python.exe -m fragclip.launcher
# ou: .\.venv\Scripts\python.exe -m fragclip   (sem abrir o navegador automaticamente)
```

`python -m fragclip.launcher --help` aceita `--port`, `--host` e `--no-browser`. Para desenvolver o frontend com hot reload: `cd web && npm run dev` (Vite em `http://localhost:5173`, proxy para a API na 8765).

Para gerar o portátil localmente:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe scripts\build_release.py
```

O resultado fica em `dist\FragClip\FragClip.exe`, `dist\FragClip-0.1.0-win64.zip` e `dist\SHA256SUMS.txt`.

Testes e utilitários:

```powershell
.\.venv\Scripts\python.exe -m pytest                        # testes unitários/API (sem GPU)
.\.venv\Scripts\python.exe scripts\fetch_map_assets.py      # rebaixa miniaturas dos mapas
```

</details>

<details>
<summary><b>Estrutura do repositório</b></summary>

<br>

```text
fragclip/                 backend Python (FastAPI + worker de jobs)
  main.py                 rotas /api e serving do frontend
  launcher.py             launcher do app (porta livre, abre o navegador) — entry do FragClip.exe
  security.py             bloqueio de acesso vindo de outros sites (Host/Origin)
  instance.py             uma instância por pasta de dados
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
    win_job.py            grupo de processos da gravação (encerra só o que o app abriu)
    compose.py            composição FFmpeg/Pillow do clipe final
    jobs.py               fila em processo + handlers (download/analyze/render/tools)
    tools.py              localizar/instalar CS2, HLAE, FFmpeg, plugin, boiler
  data/maps.json          catálogo de mapas (nomes + assets)
web/                      frontend React + TypeScript + Vite
  public/maps/            miniaturas e ícones dos mapas (WebP)
docs/API.md               contrato da API v1
docs/screenshots/         imagens usadas neste README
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

</details>

<details>
<summary><b>Pipeline por dentro</b></summary>

<br>

```text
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

</details>

<details>
<summary><b>Estado de validação (v0.1.0)</b></summary>

<br>

| Parte | Estado |
|---|---|
| Análise da demo (`demoparser2`) | ✅ validada em demos reais (73 e 26 rounds, 6 s para 644 MB) |
| API + frontend (Partidas, momentos, timeline, EDL, Ajustes, Fila, Biblioteca) | ✅ testada em headless browser contra o backend real |
| Fluxo sem credenciais (Colar share code, Importar do CS2, arrastar/soltar `.dem`) | ✅ API testada (pytest) e UI verificada em headless browser; importação de replays coberta por teste com pasta simulada |
| Instalação de HLAE/FFmpeg/plugin | ✅ via `POST /api/tools/install` (HLAE v2.194.0, FFmpeg 9.1, plugin CSDM) |
| Resolução de demo via GC (`boiler-writter`) | ✅ executou e falou com o GC; a conta testada não tinha partidas recentes no GC |
| Launcher em desktop separado (headless) | ✅ CS2 inicia e renderiza fora da área de trabalho (testado com comando simples e com CS2+HLAE) |
| Build portátil (`FragClip.exe`, PyInstaller onedir) | ✅ construído e testado localmente: sobe em ~3 s, cria `data/` e `config/` ao lado do exe, serve UI/API/mapas (200 MB descompactado; ~150 MB em zip) |
| Workflow de release (`.github/workflows/release.yml`) | ⏳ preparado (build + smoke test + zip + SHA256 + GitHub Release em tag `v*`); a release v0.1.0 ainda não foi publicada |
| **Gravação do clipe via CS2 + HLAE** | ⚠️ **ainda não confirmada de ponta a ponta**: as demos públicas usadas para testar foram gravadas em builds antigas do CS2 (13984 e 14137) e o cliente atual (1.42.0.2, 16/12/2026) não inicia o playback delas (`playdemo` fica no menu). Para validar, use uma demo gravada na build atual — o pipeline está implementado e coberto por testes unitários (actions file, comando do HLAE, composição FFmpeg) |

Para validar o render: suba o app com uma demo da build atual (**Enviar demo** na tela Partidas), abra a partida, clique em **Gerar 1 highlight** e acompanhe a Fila. Se falhar, o erro do job aparece na Fila e o log fica em `data/logs/jobs.log`.

</details>

<details>
<summary><b>API, configuração e release</b></summary>

<br>

Variáveis de ambiente: `FRAGCLIP_DATA` (padrão `data/`; no exe portátil, `data/` ao lado do `FragClip.exe` ou `%LOCALAPPDATA%\FragClip\data`), `FRAGCLIP_CONFIG` (idem), `FRAGCLIP_PORT` (padrão 8765) e `FRAGCLIP_HOST` (padrão 127.0.0.1).

O contrato completo da API está em [`docs/API.md`](docs/API.md).

Para publicar uma release:

```powershell
git tag v0.1.0
git push origin v0.1.0
```

O workflow `release.yml` roda no GitHub Actions (Windows), executa os testes, builda o `FragClip.exe`, faz um smoke test do executável, gera `FragClip-0.1.0-win64.zip` + `SHA256SUMS.txt` e anexa tudo ao GitHub Release da tag. **A release v0.1.0 ainda não foi publicada** — enquanto isso, use o build local descrito acima.

</details>

## 🙏 Créditos e licenças

O FragClip é distribuído sob a licença **MIT** — veja [`LICENSE`](LICENSE).

- Miniaturas/ícones dos mapas: [MurkyYT/cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons) (extraídos do jogo; assets da Valve Corporation) — convertidos para WebP por `scripts/fetch_map_assets.py`.
- Plugin CS2 (`server.dll`): [akiver/cs-demo-manager](https://github.com/akiver/cs-demo-manager) (MIT).
- [HLAE](https://github.com/advancedfx/advancedfx) e [FFmpeg](https://ffmpeg.org/) são baixados dos releases oficiais e seguem suas próprias licenças.
- `boiler-writter`: [akiver/boiler-writter](https://github.com/akiver/boiler-writter) (GPL-3.0-or-later), baixado sob demanda.
- [demoparser2](https://github.com/LaihoE/demoparser) (MIT) para leitura das demos.
- A mecânica de gravação (actions file + plugin + HLAE + `mirv_streams`) foi inspirada no fluxo do CS Demo Manager (MIT).

<div align="center">

**Se o FragClip te poupar tempo (ou te der uns bons clipes), paga um café:** [ko-fi.com/cowjuice69](https://ko-fi.com/cowjuice69) ☕

</div>
