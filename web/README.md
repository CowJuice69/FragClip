# FragClip — Frontend (web)

SPA em **React 18 + Vite + TypeScript (strict)** para o FragClip, o app de highlights de CS2.
Interface 100% em **pt-BR**, tema escuro seguindo o mockup visual do projeto.

O frontend **não inicia nem controla o backend**: ele só conversa com a API FastAPI local
(`http://127.0.0.1:8765`) através de `/api`, `/maps` e `/files`.

## Requisitos

- Node.js 18+ (recomendado 20/22/26) e npm
- Backend do FragClip rodando em `http://127.0.0.1:8765` (contrato em `../docs/API.md`)

## Como rodar (desenvolvimento)

```bash
cd web
npm install
npm run dev
```

- Abre em **http://localhost:5173** (porta fixa: `strictPort: true`).
- O Vite faz proxy de `/api`, `/maps` e `/files` para `http://127.0.0.1:8765` (veja `vite.config.ts`).
- As miniaturas/ícones dos mapas ficam em `public/maps/thumb/<key>.webp` e `public/maps/icon/<key>.webp`
  (créditos em `public/maps/CREDITS.md`). Mapas sem asset caem em fallback com gradiente + nome do mapa.

Se o backend não estiver de pé, o app mostra um painel amigável
("Não foi possível falar com o servidor local…") com botão **Tentar novamente** — nunca uma tela em branco.

## Build de produção

```bash
npm run build      # tsc --noEmit && vite build  ->  gera web/dist/
npm run preview    # serve o dist em http://localhost:4173 (sem proxy de API)
npm run typecheck  # apenas checagem de tipos
```

Em produção o `dist/` é servido pelo próprio backend FastAPI (com fallback de SPA para as rotas
`/partidas/:id`, `/biblioteca`, `/fila`, `/efeitos`, `/ajustes`).

## Variáveis de ambiente

Nenhuma variável é necessária no frontend. Todos os pedidos usam caminhos relativos
(`/api/...`), então a mesma build funciona atrás do proxy do Vite (dev) ou servida pelo backend.
Para apontar o proxy de dev para outro endereço, altere a constante `BACKEND` em `vite.config.ts`.

## Estrutura

```
web/
├─ index.html
├─ vite.config.ts          # React plugin + proxy /api, /maps, /files -> 127.0.0.1:8765
├─ tsconfig.json           # strict, noUnusedLocals/Parameters
├─ public/
│  ├─ favicon.svg
│  └─ maps/{thumb,icon}/   # assets dos mapas (webp) + CREDITS.md
└─ src/
   ├─ main.tsx             # bootstrap + ToastProvider/BrowserRouter/AppProvider
   ├─ App.tsx              # shell (Header/Footer), rotas, splash e estado offline
   ├─ api.ts               # cliente fetch tipado + ApiError (extrai {detail}, needs_url, etc.)
   ├─ types.ts             # tipos do contrato docs/API.md
   ├─ styles.css           # tema global (variáveis do mockup + componentes)
   ├─ context/
   │  ├─ ToastContext.tsx  # toasts globais (sucesso/erro/info, auto-dismiss)
   │  └─ AppContext.tsx    # status, partidas, biblioteca, jobs, presets/settings + polling
   ├─ hooks/
   │  ├─ useMatchDetail.ts # GET /api/matches/{id} com reload em conclusão de job
   │  ├─ useSteamSync.ts   # POST /api/steam/sync (toast; 400 -> /ajustes)
   │  └─ useUploadDemo.ts  # POST /api/matches/upload (multipart `file`)
   ├─ utils/format.ts      # datas pt-BR, ADR 1 casa, bytes, duração, pills, tags, jobs...
   ├─ components/          # Header, Footer, Icons (SVG inline), MapArt, Modal, JobParts...
   └─ pages/
      ├─ MatchesPage.tsx   # /partidas e /partidas/:id (lista + detalhe)
      ├─ match/            # MatchDetailPanel + abas (Highlights, Estatísticas, Rounds, Arquivos) + modal de URL
      ├─ LibraryPage.tsx   # /biblioteca (grid + player modal + excluir)
      ├─ QueuePage.tsx     # /fila (jobs recentes)
      ├─ EffectsPage.tsx   # /efeitos (presets + top N + lead-in/out + resolução)
      └─ SettingsPage.tsx  # /ajustes (Steam, ferramentas, sobre)
```

## Comportamento e decisões

- **Rotas**: `/` redireciona para `/partidas`; `/partidas` sem id seleciona automaticamente a partida
  mais recente e navega para `/partidas/:id`.
- **Polling**: `GET /api/jobs?limit=50` a cada **1,2 s** enquanto há job `queued`/`running`
  (a cada 4 s quando ocioso, para pegar jobs iniciados fora do app e manter badges/footer frescos).
  Quando um job ativo termina, o app recarrega partidas, o detalhe selecionado, a biblioteca, o
  status e os ajustes; erros de job viram toast com `job.error`.
- **Seleção de momentos**: modo "Automático (top N)" usa `settings.top_n`; desligar mantém a seleção
  atual e permite escolher manualmente; checkboxes individuais funcionam como override. Clicar em uma
  célula da timeline marca o primeiro momento daquele round.
- **Render**: `POST /api/matches/{id}/render` com `{ moment_ids, preset, resolution }`; cada job
  devolvido é rastreado para que a conclusão dispare os refreshes mesmo se terminar entre polls.
- **EDL**: botões "Exportar EDL" são `<a download>` para
  `/api/matches/{id}/edl?preset=…&moment_ids=a,b,c` (momentos selecionados; sem `moment_ids` o backend
  usa o padrão dele).
- **Demo ausente**: "Baixar demo" chama `POST /api/matches/{id}/download`; qualquer 4xx (incluindo
  `422 { needs_url: true }` e `409` de demo expirada) abre o modal para colar uma URL direta
  (`POST download { url }`) ou enviar um `.dem` via `/api/matches/upload`.
- **Upload**: cria uma nova partida (`source: "upload"`) e navega para ela; o input aceita
  `.dem, .dem.gz, .dem.bz2, .dem.zst` (limite ~500 MB validado no cliente).
- **Credenciais Steam** (`/ajustes`): campos em branco não são enviados (mantêm o valor atual);
  segredos nunca são pré-preenchidos — usamos `status.steam.api_key_set` / `auth_code_set` para os
  placeholders "já configurado (deixe em branco para manter)".
- **Formatação**: datas em pt-BR ("Hoje, 21:40" / "Ontem, 23:05" / "26/12, 19:44"), ADR e
  percentuais com 1 casa (`Intl.NumberFormat('pt-BR')`), durações `m:ss`.
- **Layout**: pensado para 1600×1000 (idêntico ao mockup) e utilizável a partir de 1280 px sem
  rolagem horizontal; abaixo de 1120 px as colunas empilham e a página rola normalmente.
- **Fallbacks**: imagens de mapa com `onError` (miniatura, ícone e banner do hero), thumbs de clipe
  com gradiente + nome do mapa, vídeo com mensagem amigável, partida sem mapa usa "Partida".
