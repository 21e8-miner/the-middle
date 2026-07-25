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

## Local use

Open `index.html` in a browser, or serve:

```bash
python3 -m http.server 8765
# → http://localhost:8765
```

Prices use Yahoo Finance via CORS proxies. A blank cell means the fetch failed — nothing is invented.

## Provenance

- **Fetched:** tape prices from Yahoo chart endpoint.
- **Entered:** gauges, notes, stance overrides, tripwires, log — yours; they persist and travel via Export/Import.
- **Argument:** stance, weight, and rationale are analytical positions, not data.

Personal research desk. Not investment advice.
