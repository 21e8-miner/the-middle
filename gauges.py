#!/usr/bin/env python3
"""
Desk-gauge collectors for The Middle.

Returns verified public prints where possible. Never invents numbers.
Each result: {v, d, source, url?, quality, meta?}

  quality: official | market | scraped | unavailable
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from typing import Any, Callable
from xml.etree import ElementTree as ET

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Longer TTL — these are weekly/desk prints, not tick data
GAUGE_CACHE_TTL = 30 * 60  # 30 minutes
_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


def _http_get(url: str, timeout: float = 18.0, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_text(url: str, timeout: float = 18.0) -> str:
    raw = _http_get(url, timeout=timeout)
    # strip BOM
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return raw.decode("utf-8", "replace")


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _num(s: str) -> float:
    return float(str(s).replace(",", "").replace("$", "").strip())


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html)
    html = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


# ── collectors ──────────────────────────────────────────────


def collect_ngstor() -> dict | None:
    """EIA Weekly Natural Gas Storage vs 5-year average (%)."""
    url = "https://ir.eia.gov/ngs/wngsr.json"
    try:
        j = json.loads(_http_text(url))
    except Exception as e:
        return _fail("ngstor", f"EIA fetch failed: {e}")

    series = j.get("series") or []
    total = next((s for s in series if "lower 48" in (s.get("name") or "").lower()), None)
    if not total:
        total = series[0] if series else None
    if not total:
        return _fail("ngstor", "EIA series missing")

    calc = total.get("calculated") or {}
    pct = calc.get("pct-chg_5yr-avg")
    if pct is None:
        return _fail("ngstor", "no 5yr pct")

    week = j.get("current_week") or (total.get("data") or [[None]])[0][0]
    stocks = None
    data = total.get("data") or []
    if data:
        stocks = data[0][1] if len(data[0]) > 1 else None
    avg5 = calc.get("5yr-avg")

    return {
        "k": "ngstor",
        "v": f"{float(pct):.1f}",
        "d": str(week)[:10],
        "source": "EIA Weekly Natural Gas Storage Report",
        "url": "https://ir.eia.gov/ngs/ngs.html",
        "quality": "official",
        "meta": {
            "stocks_bcf": stocks,
            "five_yr_avg_bcf": avg5,
            "net_change_bcf": calc.get("net_change"),
            "release": j.get("release_date"),
        },
    }


def collect_ng28() -> dict | None:
    """Henry Hub 2028 calendar strip — mean of listed monthly NYMEX contracts."""
    try:
        import yfinance as yf
    except ImportError:
        return _fail("ng28", "yfinance missing")

    # Standard CME month codes
    months = {
        "F": 1, "G": 2, "H": 3, "J": 4, "K": 5, "M": 6,
        "N": 7, "Q": 8, "U": 9, "V": 10, "X": 11, "Z": 12,
    }
    # Prefer full year average of 2028 contracts that actually have data
    symbols = [f"NG{m}28.NYM" for m in months]
    prices: dict[str, float] = {}
    for sym in symbols:
        try:
            h = yf.Ticker(sym).history(period="5d", auto_adjust=True)
            if h is not None and len(h):
                prices[sym] = float(h["Close"].iloc[-1])
        except Exception:
            continue

    if not prices:
        # fall back to Dec-28 only if nothing else
        try:
            h = yf.Ticker("NGZ28.NYM").history(period="5d", auto_adjust=True)
            if h is not None and len(h):
                prices["NGZ28.NYM"] = float(h["Close"].iloc[-1])
        except Exception:
            pass

    if not prices:
        return _fail("ng28", "no 2028 NG contracts resolved")

    avg = sum(prices.values()) / len(prices)
    return {
        "k": "ng28",
        "v": f"{avg:.3f}",
        "d": _today(),
        "source": f"NYMEX HH via Yahoo ({len(prices)} of 12 months)",
        "url": "https://www.cmegroup.com/markets/energy/natural-gas/natural-gas.html",
        "quality": "market",
        "meta": {
            "months_resolved": len(prices),
            "contracts": {k: round(v, 4) for k, v in sorted(prices.items())},
            "method": "simple average of available 2028 monthly last closes",
        },
    }


def collect_wcs() -> dict | None:
    """WCS − WTI ($/bbl). WCS flat from OilPrice charts; WTI from Yahoo CL=F."""
    try:
        import yfinance as yf
    except ImportError:
        return _fail("wcs", "yfinance missing")

    wcs_px = None
    try:
        html = _http_text("https://oilprice.com/oil-price-charts/")
        # Locate Western Canadian Select row, then first data-price
        idx = html.find("Western Canadian Select")
        if idx >= 0:
            snip = html[idx : idx + 600]
            m = re.search(r"data-price=['\"]([-\d.]+)['\"]", snip)
            if m:
                wcs_px = float(m.group(1))
    except Exception as e:
        return _fail("wcs", f"oilprice: {e}")

    if wcs_px is None:
        return _fail("wcs", "WCS not found on oilprice charts")

    try:
        h = yf.Ticker("CL=F").history(period="5d", auto_adjust=True)
        wti = float(h["Close"].iloc[-1])
    except Exception as e:
        return _fail("wcs", f"WTI: {e}")

    diff = wcs_px - wti  # typically negative
    return {
        "k": "wcs",
        "v": f"{diff:.2f}",
        "d": _today(),
        "source": "OilPrice WCS − Yahoo WTI (CL=F)",
        "url": "https://oilprice.com/oil-price-charts/",
        "quality": "market",
        "meta": {"wcs_flat": wcs_px, "wti": round(wti, 3), "note": "1-day delay on OilPrice blends"},
    }


def collect_td3c() -> dict | None:
    """
    TD3C VLCC spot TCE ($/day) from the latest Hellenic Shipping News
    article that reprints Baltic panel assessments (public mirror of weekly Baltic).
    """
    feed = "https://www.hellenicshippingnews.com/?s=TD3C&feed=rss2"
    try:
        xml = _http_text(feed)
    except Exception as e:
        return _fail("td3c", f"RSS: {e}")

    links: list[tuple[str, str | None]] = []
    try:
        root = ET.fromstring(xml)
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = item.findtext("pubDate")
            if not link:
                continue
            # Prefer VLCC / tanker rate pieces over orderbook chatter
            score = 0
            tl = title.lower()
            if "td3c" in tl or "vlcc" in tl:
                score += 2
            if "rate" in tl or "market" in tl:
                score += 1
            if "orderbook" in tl or "monitor" in tl:
                score -= 1
            if score > 0:
                links.append((link, pub))
    except ET.ParseError:
        # regex fallback
        for m in re.finditer(
            r"<item>.*?<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>.*?<link>(.*?)</link>.*?<pubDate>(.*?)</pubDate>",
            xml,
            re.S | re.I,
        ):
            title, link, pub = m.group(1), m.group(2), m.group(3)
            if re.search(r"vlcc|td3c|tanker rate", title, re.I):
                links.append((link.strip(), pub.strip()))

    if not links:
        return _fail("td3c", "no candidate articles in RSS")

    last_err = None
    for link, pub in links[:6]:
        try:
            html = _http_text(link)
            plain = _strip_html(html)
            parsed = _parse_td3c_tce(plain)
            if not parsed:
                last_err = "pattern miss"
                continue
            tce, ws = parsed
            d = _rss_date(pub) or _today()
            return {
                "k": "td3c",
                "v": str(int(round(tce))),
                "d": d,
                "source": "Hellenic Shipping News (Baltic TD3C reprint)",
                "url": link,
                "quality": "scraped",
                "meta": {"ws": ws, "unit": "$/day TCE", "route": "MEG→China 270kt"},
            }
        except Exception as e:
            last_err = str(e)
            continue

    return _fail("td3c", f"could not parse TCE ({last_err})")


def _parse_td3c_tce(plain: str) -> tuple[float, float | None] | None:
    """
    Examples:
      TD3C route ... at WS372, which corresponds to a daily round-trip TCE at $368,900
      TD3C ... WS450.56 ... TCE of nearly $461,000
    """
    patterns = [
        r"TD3C[^.]{0,220}?WS\s*([0-9]{2,3}(?:\.\d+)?)[^.]{0,160}?TCE[^\d$]{0,50}\$?\s*([0-9]{1,3},[0-9]{3}|[0-9]{5,7})",
        r"TD3C[^.]{0,220}?TCE[^\d$]{0,50}\$?\s*([0-9]{1,3},[0-9]{3}|[0-9]{5,7})[^.]{0,80}?WS\s*([0-9]{2,3}(?:\.\d+)?)",
    ]
    m = re.search(patterns[0], plain, re.I)
    if m:
        return _num(m.group(2)), float(m.group(1))
    m = re.search(patterns[1], plain, re.I)
    if m:
        return _num(m.group(1)), float(m.group(2))
    # looser: first TCE after TD3C mention
    idx = plain.upper().find("TD3C")
    if idx >= 0:
        snip = plain[idx : idx + 400]
        m = re.search(r"TCE[^\d$]{0,40}\$?\s*([0-9]{1,3},[0-9]{3}|[0-9]{5,7})", snip, re.I)
        ws_m = re.search(r"WS\s*([0-9]{2,3}(?:\.\d+)?)", snip, re.I)
        if m:
            return _num(m.group(1)), float(ws_m.group(1)) if ws_m else None
    return None


def collect_tc1y() -> dict | None:
    """
    VLCC 1-year time charter ($/day) from Hellenic weekly TC estimates, if the
    article body exposes a parseable VLCC 1-year figure (many weeks are image tables).
    """
    feed = "https://www.hellenicshippingnews.com/category/report-analysis/weekly-tanker-time-charter-estimates/feed/"
    try:
        xml = _http_text(feed)
    except Exception as e:
        return _fail("tc1y", f"RSS: {e}")

    link = None
    pub = None
    try:
        root = ET.fromstring(xml)
        item = root.find(".//item")
        if item is not None:
            link = (item.findtext("link") or "").strip()
            pub = item.findtext("pubDate")
    except ET.ParseError:
        m = re.search(r"<item>.*?<link>(.*?)</link>.*?<pubDate>(.*?)</pubDate>", xml, re.S)
        if m:
            link, pub = m.group(1).strip(), m.group(2).strip()

    if not link:
        return _fail("tc1y", "no TC estimate article")

    try:
        plain = _strip_html(_http_text(link))
    except Exception as e:
        return _fail("tc1y", f"article: {e}")

    # Patterns: "VLCC ... 1 year ... 110,000" / "VLCC 1yr 110000"
    candidates = []
    for m in re.finditer(
        r"VLCC[^.]{0,80}?(?:1[\-\s]?ye?a?r|12[\-\s]?mo(?:nth)?)[^.]{0,40}?\$?\s*([0-9]{2,3},?[0-9]{3})",
        plain,
        re.I,
    ):
        candidates.append(_num(m.group(1)))
    for m in re.finditer(
        r"(?:1[\-\s]?ye?a?r|12[\-\s]?mo(?:nth)?)[^.]{0,40}?VLCC[^.]{0,40}?\$?\s*([0-9]{2,3},?[0-9]{3})",
        plain,
        re.I,
    ):
        candidates.append(_num(m.group(1)))

    # Reasonable band for VLCC 1y TC
    candidates = [c for c in candidates if 20_000 <= c <= 250_000]
    if not candidates:
        return {
            "k": "tc1y",
            "v": None,
            "d": _rss_date(pub),
            "source": "Hellenic weekly TC estimates (table not machine-readable)",
            "url": link,
            "quality": "unavailable",
            "meta": {
                "hint": "Open the linked weekly TC sheet and enter VLCC 1-year manually",
            },
            "error": "no parseable VLCC 1-year figure (often published as an image/table)",
        }

    # Prefer the first in-band figure near VLCC
    tce = candidates[0]
    return {
        "k": "tc1y",
        "v": str(int(round(tce))),
        "d": _rss_date(pub) or _today(),
        "source": "Hellenic weekly tanker time-charter estimates",
        "url": link,
        "quality": "scraped",
        "meta": {"candidates": candidates[:5]},
    }


def collect_urals() -> dict | None:
    """Urals discount to Brent if OilPrice lists an Urals flat price."""
    try:
        import yfinance as yf
    except ImportError:
        return _fail("urals", "yfinance missing")

    try:
        html = _http_text("https://oilprice.com/oil-price-charts/")
    except Exception as e:
        return _fail("urals", f"oilprice: {e}")

    urals = None
    # Prefer exact 'Urals' blend name not 'Urals-Brent'
    for m in re.finditer(r">([^<]*Urals[^<]*)</span>", html, re.I):
        name = m.group(1).strip()
        if "brent" in name.lower() and "ural" in name.lower():
            # might already be a differential label
            snip = html[m.end() : m.end() + 500]
            pm = re.search(r"data-price=['\"]([-\d.]+)['\"]", snip)
            if pm:
                # if name implies spread, use directly
                val = float(pm.group(1))
                if abs(val) < 40:  # looks like a differential
                    return {
                        "k": "urals",
                        "v": f"{val:.2f}",
                        "d": _today(),
                        "source": f"OilPrice ({name})",
                        "url": "https://oilprice.com/oil-price-charts/",
                        "quality": "market",
                        "meta": {"raw_label": name},
                    }
            continue
        snip = html[m.end() : m.end() + 500]
        pm = re.search(r"data-price=['\"]([-\d.]+)['\"]", snip)
        if pm and "ural" in name.lower():
            urals = float(pm.group(1))
            break

    if urals is None:
        return _fail("urals", "Urals blend not listed with a machine-readable price")

    try:
        h = yf.Ticker("BZ=F").history(period="5d", auto_adjust=True)
        brent = float(h["Close"].iloc[-1])
    except Exception as e:
        return _fail("urals", f"Brent: {e}")

    diff = urals - brent
    return {
        "k": "urals",
        "v": f"{diff:.2f}",
        "d": _today(),
        "source": "OilPrice Urals − Yahoo Brent (BZ=F)",
        "url": "https://oilprice.com/oil-price-charts/",
        "quality": "market",
        "meta": {"urals_flat": urals, "brent": round(brent, 3)},
    }


def collect_hormuz() -> dict | None:
    """
    Hormuz transit count is not published as a clean free series.
    Surface the best-matching public headline so the desk can enter a verified print.
    """
    feed = "https://www.hellenicshippingnews.com/?s=Hormuz+tanker&feed=rss2"
    try:
        xml = _http_text(feed, timeout=12)
    except Exception as e:
        return _fail("hormuz", f"RSS: {e}")

    best = None  # (score, link, pub, title)
    try:
        root = ET.fromstring(xml)
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = item.findtext("pubDate")
            tl = title.lower()
            score = 0
            if "hormuz" in tl:
                score += 3
            if any(w in tl for w in ("transit", "strait", "tanker count", "both sides")):
                score += 2
            if "container" in tl or "xeneta" in tl or "freight rate" in tl:
                score -= 3
            if score > 0 and link:
                cand = (score, link, pub, title)
                if best is None or cand[0] > best[0]:
                    best = cand
    except ET.ParseError:
        pass

    link = pub = title = None
    if best:
        _, link, pub, title = best

    return {
        "k": "hormuz",
        "v": None,
        "d": _rss_date(pub),
        "source": "No free transit-count API — enter from AIS / primary wire",
        "url": link,
        "quality": "unavailable",
        "meta": {
            "latest_headline": title,
            "hint": "Pre-war ~135/day. Enter only a verified AIS or official count.",
        },
        "error": "no automated transit series",
    }


def collect_warrisk() -> dict | None:
    return {
        "k": "warrisk",
        "v": None,
        "d": None,
        "source": "Joint War Committee listed areas (broker quotes)",
        "url": "https://www.lmalloyds.com/LMA/Underwriting/Marine/JWC/Joint_War.aspx",
        "quality": "unavailable",
        "meta": {
            "hint": "No free continuous series. Enter broker % of hull for Gulf listed areas.",
        },
        "error": "no free war-risk premium feed",
    }


def _rss_date(pub: str | None) -> str | None:
    if not pub:
        return None
    try:
        return parsedate_to_datetime(pub).strftime("%Y-%m-%d")
    except Exception:
        return None


def _fail(k: str, msg: str) -> dict:
    return {
        "k": k,
        "v": None,
        "d": None,
        "source": None,
        "quality": "unavailable",
        "error": msg,
    }


COLLECTORS: dict[str, Callable[[], dict | None]] = {
    "td3c": collect_td3c,
    "tc1y": collect_tc1y,
    "warrisk": collect_warrisk,
    "hormuz": collect_hormuz,
    "urals": collect_urals,
    "wcs": collect_wcs,
    "ng28": collect_ng28,
    "ngstor": collect_ngstor,
}


def fetch_all_gauges(force: bool = False) -> dict:
    now = time.time()
    if not force and _CACHE["data"] and now - _CACHE["ts"] < GAUGE_CACHE_TTL:
        out = dict(_CACHE["data"])
        out["cached"] = True
        out["cache_age_s"] = round(now - _CACHE["ts"], 1)
        return out

    gauges: dict[str, dict] = {}
    t0 = time.time()
    for k, fn in COLLECTORS.items():
        try:
            res = fn()
            if res:
                gauges[k] = res
            else:
                gauges[k] = _fail(k, "collector returned nothing")
        except Exception as e:
            gauges[k] = _fail(k, str(e))

    auto_ok = sum(1 for g in gauges.values() if g.get("v") not in (None, ""))
    payload = {
        "gauges": gauges,
        "auto_ok": auto_ok,
        "auto_total": len(COLLECTORS),
        "elapsed_ms": int((time.time() - t0) * 1000),
        "ts": time.time(),
        "cached": False,
        "legend": {
            "official": "Primary public statistical release",
            "market": "Exchange or public market page",
            "scraped": "Parsed from a public secondary reprint — verify before size decisions",
            "unavailable": "No free automated series; enter a verified print",
        },
    }
    _CACHE["ts"] = time.time()
    _CACHE["data"] = payload
    return payload


if __name__ == "__main__":
    import pprint

    pprint.pp(fetch_all_gauges(force=True))
