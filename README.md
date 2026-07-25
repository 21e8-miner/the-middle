# The Middle — Position Board

Bravias Financial live position board: **insurance → freight → differentials → flat price**.

Two books, one stickiness framework — oil dislocation (option-mode middle) and US gas deficit (toll-mode middle), with a Permian crossover book.

**→ [Open the board](https://21e8-miner.github.io/the-middle/)**

## What it is

A single self-contained HTML desk (`index.html`):

| Section | Content |
|---------|---------|
| **The tape** | Live Yahoo Finance prices (Brent, WTI, crack, HH, 10y) + derived spreads |
| **The book** | Position slips with stance, weight, thesis, falsifiers |
| **Desk gauges** | Manual prints for TD3C, TC, war-risk, Hormuz, Urals, 2028 strip… |
| **Tripwires** | Armed → watching → tripped falsifiers |
| **Sources** | Primary tapes only (Baltic, EIA, IEA, Lloyd’s…) |
| **Desk log** | Dated notes |

## Interactive features

- Auto-refresh prices every 5 minutes (countdown + pulse)
- Stance cycle, weight bars, filters, sort
- Sticky mini-tape on scroll
- Flash on price change
- `localStorage` persistence (`middle:v2`)
- Export / import desk state as JSON
- Keyboard: `R` refresh · `/` filter · `⌘/Ctrl+Enter` file log

## Local use (required for live prices)

Public CORS proxies to Yahoo are blocked. Run the local quote backend:

```bash
cd the-middle
python3 server.py
# → http://127.0.0.1:8765/
```

That serves the board **and** `/api/quotes` (yfinance → Yahoo). The page auto-detects the backend on ports `8765`/`8766` (and Bravias relay `5015`/`5016` if present).

```bash
# health
curl -s http://127.0.0.1:8765/api/health

# batch quotes
curl -s 'http://127.0.0.1:8765/api/quotes?symbols=CL=F,BZ=F,DHT' | python3 -m json.tool

# desk gauges (EIA, NG 2028 strip, WCS, TD3C scrape, …)
curl -s 'http://127.0.0.1:8765/api/gauges' | python3 -m json.tool
```

### Desk gauge sources

| Gauge | Auto? | Source |
|-------|-------|--------|
| Gas storage vs 5-yr | yes | EIA `wngsr.json` (official) |
| HH 2028 strip | yes | NYMEX monthly via Yahoo (12 contracts averaged) |
| WCS − WTI | yes | OilPrice WCS − Yahoo WTI |
| Urals − Brent | yes | OilPrice Urals − Yahoo Brent (when listed) |
| TD3C VLCC TCE | yes* | Baltic reprint via Hellenic RSS (scraped — verify) |
| VLCC 1y TC | often no | Weekly TC sheet is usually an image table |
| War-risk % | no | Broker / JWC — no free series |
| Hormuz transits | no | AIS / primary wire — no free series |

\*Scraped secondary. Green badge = auto; click badge or type to **lock** a manual print.

Opening `index.html` via `file://` still works for the UI, but prices need the backend running. A blank cell means the fetch failed — nothing is invented.

Deps: Python 3 + `yfinance` / `pandas` (auto-installed on first run if missing).

## Provenance

- **Fetched:** tape prices from Yahoo chart endpoint.
- **Entered:** gauges, notes, stance overrides, tripwires, log — yours; they persist and travel via Export/Import.
- **Argument:** stance, weight, and rationale are analytical positions, not data.

Personal research desk. Not investment advice.
