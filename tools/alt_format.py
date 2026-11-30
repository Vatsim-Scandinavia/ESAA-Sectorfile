"""Altitude label formatting for TopSky/GRP MVA and TMA maps.

Uses transition altitude from TopSkyAirspace.txt (TA_CIRCLE + default ES5000).
At/below TA: thousands with dot (5000 -> 5.0). Above TA: FL number (FL70 -> 70).
"""

from __future__ import annotations

import math
import re
from pathlib import Path

ESAA = Path(__file__).resolve().parents[1]
AIRSPACE = ESAA / "Plugins" / "TopSkyAirspace.txt"

EARTH_NM = 3440.065
DEFAULT_TA_FT = 5000

_coord_re = re.compile(r"([NSEW])(\d+)\.(\d+)\.(\d+)\.(\d+)")


def parse_dms(tok: str) -> float:
    m = _coord_re.fullmatch(tok.strip())
    if not m:
        raise ValueError(f"bad coord: {tok!r}")
    hemi, deg, mn, sec, frc = m.groups()
    val = int(deg) + int(mn) / 60.0 + (int(sec) + int(frc) / 1000.0) / 3600.0
    return -val if hemi in "SW" else val


def dist_nm(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_NM * math.asin(min(1.0, math.sqrt(h)))


def load_ta_data(
    path: Path = AIRSPACE,
) -> tuple[int, dict[str, int], list[tuple[int, float, float, float]]]:
    """Return (default_ta_ft, icao->ta_ft, circles as (ta, lat, lon, radius_nm))."""
    default_ta = DEFAULT_TA_FT
    by_icao: dict[str, int] = {}
    circles: list[tuple[int, float, float, float]] = []
    text = path.read_bytes().decode("cp1252", errors="replace")
    for line in text.splitlines():
        s = line.split("//", 1)[0].strip()
        if not s:
            continue
        if s.startswith("TA_CIRCLE:"):
            p = s.split(":")
            # TA_CIRCLE:alt:lat:lon:radius
            if len(p) >= 5:
                ta = int(p[1])
                lat, lon = parse_dms(p[2]), parse_dms(p[3])
                radius = float(p[4])
                circles.append((ta, lat, lon, radius))
                # ICAO from comment if present
                if "//" in line:
                    icao = line.split("//", 1)[1].strip().split()[0]
                    if re.fullmatch(r"[A-Z]{4}", icao):
                        by_icao[icao] = ta
            continue
        if s.startswith("QNHTL:"):
            # QNHTL:ICAO,...:table  — TA from //ES5000-style comment
            comment = line.split("//", 1)[1].strip() if "//" in line else ""
            m = re.search(r"ES(\d{4,})", comment)
            if not m:
                continue
            ta = int(m.group(1))
            icaos = s.split(":")[1].split(",")
            for icao in icaos:
                icao = icao.strip()
                if icao == "ES":
                    default_ta = ta
                elif re.fullmatch(r"[A-Z]{4}", icao):
                    by_icao.setdefault(icao, ta)
    return default_ta, by_icao, circles


_DEFAULT_TA, _ICAO_TA, _CIRCLES = load_ta_data()


def ta_for_icao(icao: str | None) -> int:
    if not icao:
        return _DEFAULT_TA
    return _ICAO_TA.get(icao.upper(), _DEFAULT_TA)


def ta_for_coord(lat: float, lon: float) -> int:
    pt = (lat, lon)
    best: tuple[float, int] | None = None
    for ta, clat, clon, radius in _CIRCLES:
        d = dist_nm(pt, (clat, clon))
        if d <= radius and (best is None or d < best[0]):
            best = (d, ta)
    return best[1] if best else _DEFAULT_TA


def format_ft(ft: int, ta_ft: int) -> str:
    """Format altitude in feet AMSL against local TA."""
    if ft > ta_ft:
        return str(ft // 100)
    return f"{ft / 1000:.1f}"


def format_hundreds(n: int, ta_ft: int) -> str:
    """TopSky MVA hundreds (45=4500, 70=7000) against local TA."""
    return format_ft(n * 100, ta_ft)


def parse_hundreds_token(tok: str) -> int | None:
    """45 / 4.5 / 4,5 / 70 -> hundreds of feet."""
    tok = tok.strip()
    m = re.fullmatch(r"(\d+)[.,](\d)", tok)
    if m:
        return int(m.group(1)) * 10 + int(m.group(2))
    m = re.fullmatch(r"(\d+)", tok)
    if m:
        return int(m.group(1))
    return None


def parse_feet_token(tok: str) -> int | None:
    """4500 / FL65 / 4.5 / 65 -> feet AMSL (FL/hundreds n<1000 => n*100)."""
    tok = tok.strip()
    m = re.fullmatch(r"FL(\d+)", tok, re.I)
    if m:
        return int(m.group(1)) * 100
    m = re.fullmatch(r"(\d+)[.,](\d)", tok)
    if m:
        return int(m.group(1)) * 1000 + int(m.group(2)) * 100
    m = re.fullmatch(r"(\d+)", tok)
    if m:
        n = int(m.group(1))
        if n < 1000:
            return n * 100
        return n
    return None


def convert_mva_label(lab: str, ta_ft: int) -> str:
    lab = lab.strip()

    def conv(prefix: str, num: str, suffix: str) -> str | None:
        hundreds = parse_hundreds_token(num)
        if hundreds is None:
            return None
        return f"{prefix}{format_hundreds(hundreds, ta_ft)}{suffix}"

    m = re.fullmatch(r"(\d+[.,]?\d*)(\s.*)?", lab)
    if m:
        out = conv("", m.group(1), m.group(2) or "")
        if out is not None:
            return out
    m = re.fullmatch(r"([A-Za-z]+)\s+(\d+[.,]?\d*)(\s.*)?", lab)
    if m:
        out = conv(f"{m.group(1)} ", m.group(2), m.group(3) or "")
        if out is not None:
            return out
    m = re.search(r"(\d+[.,]?\d*)\s*$", lab)
    if m:
        hundreds = parse_hundreds_token(m.group(1))
        if hundreds is not None:
            return lab[: m.start()] + format_hundreds(hundreds, ta_ft)
    return lab


def convert_tma_token(tok: str, ta_ft: int) -> str:
    ft = parse_feet_token(tok)
    if ft is None:
        return tok.strip()
    return format_ft(ft, ta_ft)


def convert_tma_label(lab: str, ta_ft: int) -> str:
    return " / ".join(convert_tma_token(p, ta_ft) for p in lab.split(" / "))
