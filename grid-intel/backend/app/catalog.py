"""Catalogue of every time series the collectors write, with source and licence.

Series ids are stable strings (zone.topic.measure). Two families are created on the fly:
generation by fuel (be.gen.<fuel>) and cross-border flows (be.flow.<country>).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ELIA_LICENCE = "Elia Open Data Licence"
EC_LICENCE = "CC BY 4.0, Bundesnetzagentur | SMARD.de via Energy-Charts (Fraunhofer ISE)"
REGELLEISTUNG_LICENCE = "Public tender results, regelleistung.net (German TSOs)"
ENTSOE_LICENCE = "ENTSO-E Transparency Platform terms (attribution required)"


def ods(*ids: str) -> str:
    return f"https://opendata.elia.be/explore/dataset/{ids[0]}/"


@dataclass(frozen=True)
class SeriesDef:
    id: str
    name: str
    unit: str
    category: str
    source: str
    source_url: str
    license: str
    resolution: str
    description: str = ""
    sort_order: int = 1000


CATEGORIES = [
    "Imbalance",
    "Balancing (1 min)",
    "Reserves offered",
    "Balancing calculations",
    "Forecast error",
    "Typical day",
    "Prices",
    "Load",
    "Wind",
    "Solar",
    "Generation by fuel",
    "Cross-border flows",
    "FCR capacity",
    "Outages",
    "Neighbour generation",
]

IMB_SRC = "Elia Open Data ods134 (history from 22 May 2024) + ods162 (near real-time, today)"
LOAD_SRC = "Elia Open Data ods001 (history) + ods002 (near real-time)"
WIND_SRC = "Elia Open Data ods031 (history) + ods086 (near real-time), summed over regions"
SOLAR_SRC = "Elia Open Data ods032 (to 25 Oct 2026) / ods209 (from 26 Oct 2026) + ods210 (near real-time), region Belgium"
MIN_SRC = "Elia Open Data ods169 (near real-time, current day only)"

_STATIC: list[SeriesDef] = []


def _add(*defs: SeriesDef) -> None:
    _STATIC.extend(defs)


def _s(id, name, unit, category, source, url, lic, res, desc="") -> SeriesDef:
    return SeriesDef(id, name, unit, category, source, url, lic, res, desc, sort_order=len(_STATIC))


# Imbalance (15 min)
_add(_s("be.imbalance.price", "Imbalance price", "€/MWh", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M",
        "Single imbalance price per quarter-hour. Near real-time values are provisional and are revised; the quality flag is kept per point."))
_add(_s("be.imbalance.si", "System imbalance (15 min)", "MW", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M",
        "Positive = system long (surplus), negative = system short (deficit)."))
_add(_s("be.imbalance.ace", "Area control error (15 min)", "MW", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M"))
_add(_s("be.imbalance.mip", "Marginal incremental price (MIP)", "€/MWh", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M",
        "Price of the most expensive upward balancing energy activated in the quarter-hour."))
_add(_s("be.imbalance.mdp", "Marginal decremental price (MDP)", "€/MWh", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M",
        "Price of the cheapest downward balancing energy activated in the quarter-hour."))
_add(_s("be.imbalance.alpha", "Alpha component", "€/MWh", "Imbalance", IMB_SRC, ods("ods134"), ELIA_LICENCE, "PT15M",
        "Additional incentive component applied in large imbalances."))
_add(_s("be.imbalance.price_pos", "Positive imbalance price (until May 2024)", "€/MWh", "Imbalance",
        "Elia Open Data ods047 (2015 to 21 May 2024)", ods("ods047"), ELIA_LICENCE, "PT15M",
        "Legacy design: price for BRPs with a positive imbalance. Replaced by the single imbalance price on 22 May 2024."))
_add(_s("be.imbalance.price_neg", "Negative imbalance price (until May 2024)", "€/MWh", "Imbalance",
        "Elia Open Data ods047 (2015 to 21 May 2024)", ods("ods047"), ELIA_LICENCE, "PT15M"))

# Balancing, 1 minute (only the current day is published, so history builds up while the collector runs)
_add(_s("be.imbalance.si_1m", "System imbalance (1 min)", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M",
        "Near real-time only; history accumulates from when this collector started. Positive = long, negative = short."))
_add(_s("be.imbalance.ace_1m", "Area control error (1 min)", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M"))
_add(_s("be.balancing.afrr_up_1m", "aFRR activated, upward", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M"))
_add(_s("be.balancing.afrr_down_1m", "aFRR activated, downward", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M"))
_add(_s("be.balancing.igcc_up_1m", "IGCC volume, upward", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M",
        "Imbalance netting with neighbouring TSOs (International Grid Control Cooperation)."))
_add(_s("be.balancing.igcc_down_1m", "IGCC volume, downward", "MW", "Balancing (1 min)", MIN_SRC, ods("ods169"), ELIA_LICENCE, "PT1M"))

# Prices
EC_ZONES = {"BE": "Belgium", "NL": "Netherlands", "FR": "France", "DE-LU": "Germany-Luxembourg", "AT": "Austria", "CH": "Switzerland"}


def price_series_id(zone: str) -> str:
    return f"{zone.lower()}.price.da"


for _zone, _label in EC_ZONES.items():
    _add(_s(price_series_id(_zone), f"Day-ahead price, {_label}", "€/MWh", "Prices",
            f"Energy-Charts price API (bzn={_zone})", f"https://api.energy-charts.info/price?bzn={_zone}", EC_LICENCE,
            "PT60M→PT15M", "Day-ahead auction result. Hourly until 30 Sep 2025, quarter-hourly from 1 Oct 2025."))
_add(_s("be.price.da_entsoe", "Day-ahead price, Belgium (ENTSO-E)", "€/MWh", "Prices",
        "ENTSO-E Transparency Platform, documentType A44, BZN 10YBE----------2",
        "https://transparency.entsoe.eu/", ENTSOE_LICENCE, "PT15M/PT60M",
        "Only collected when ENTSOE_TOKEN is set. Cross-check for the Energy-Charts series."))

# Load
_add(_s("be.load.measured", "Total load, measured", "MW", "Load", LOAD_SRC, ods("ods001"), ELIA_LICENCE, "PT15M"))
_add(_s("be.load.forecast", "Total load, most recent forecast", "MW", "Load", LOAD_SRC, ods("ods001"), ELIA_LICENCE, "PT15M"))
_add(_s("be.load.forecast_da", "Total load, day-ahead forecast", "MW", "Load", LOAD_SRC, ods("ods001"), ELIA_LICENCE, "PT15M"))

# Wind
_add(_s("be.wind.measured", "Wind, measured (total)", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M",
        "Sum of offshore and onshore. A quarter-hour is only stored when every region reported."))
_add(_s("be.wind.forecast", "Wind, most recent forecast", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M"))
_add(_s("be.wind.forecast_da", "Wind, day-ahead forecast", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M"))
_add(_s("be.wind.capacity", "Wind, monitored capacity", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M"))
_add(_s("be.wind.offshore.measured", "Wind offshore, measured", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M"))
_add(_s("be.wind.onshore.measured", "Wind onshore, measured", "MW", "Wind", WIND_SRC, ods("ods031"), ELIA_LICENCE, "PT15M"))

# Solar
_add(_s("be.solar.measured", "Solar, measured (upscaled)", "MW", "Solar", SOLAR_SRC, ods("ods209"), ELIA_LICENCE, "PT15M",
        "Estimated total PV output for Belgium, upscaled from monitored installations."))
_add(_s("be.solar.forecast", "Solar, most recent forecast", "MW", "Solar", SOLAR_SRC, ods("ods209"), ELIA_LICENCE, "PT15M"))
_add(_s("be.solar.forecast_da", "Solar, day-ahead forecast", "MW", "Solar", SOLAR_SRC, ods("ods209"), ELIA_LICENCE, "PT15M"))
_add(_s("be.solar.capacity", "Solar, monitored capacity", "MW", "Solar", SOLAR_SRC, ods("ods209"), ELIA_LICENCE, "PT15M"))

# FCR capacity auction (regelleistung.net common auction)
FCR_SRC = "regelleistung.net FCR capacity tender results (daily, 4-hour products)"
FCR_URL = "https://www.regelleistung.net/apps/datacenter/tenders/"
_add(_s("fcr.be.price", "FCR settlement capacity price, Belgium", "€/MW", "FCR capacity", FCR_SRC, FCR_URL, REGELLEISTUNG_LICENCE, "PT4H",
        "Price per MW for the 4-hour product block."))
_add(_s("fcr.be.demand", "FCR demand, Belgium", "MW", "FCR capacity", FCR_SRC, FCR_URL, REGELLEISTUNG_LICENCE, "PT4H"))
_add(_s("fcr.cb.price", "FCR cross-border settlement price", "€/MW", "FCR capacity", FCR_SRC, FCR_URL, REGELLEISTUNG_LICENCE, "PT4H"))

# Offered balancing energy (ENTSO-E A24: aggregated balancing energy bids, Belgian control area)
BIDS_SRC = "ENTSO-E Transparency Platform, aggregated balancing energy bids (A24), Belgian control area"
for _p, _pt in (("afrr", "A51"), ("mfrr", "A47")):
    for _d, _label in (("up", "upward"), ("down", "downward")):
        _add(_s(f"be.reserve.{_p}_offered_{_d}", f"{_p[0]}{_p[1:].upper()} energy bids offered, {_label}", "MW",
                "Reserves offered", f"{BIDS_SRC}, processType {_pt}", "https://transparency.entsoe.eu/",
                ENTSOE_LICENCE, "PT15M",
                "Balancing energy that BSPs offer to Elia for the quarter-hour, as published by Elia on the ENTSO-E "
                "Transparency Platform (EB GL art. 12.3.e). Offered, not activated."))

# Balancing calculations. Derived by app/balancing.py from the series above; each description says what is measured
# (Elia's own numbers) and what is an estimate. Sign convention as Elia: SI and ACE negative = system short.
CALC_SRC = "Calculated by Grid Intel (app/balancing.py) from Elia Open Data and ENTSO-E"
CALC_URL = "https://opendata.elia.be/explore/dataset/ods169/"
_CALC = [
    ("be.calc.nrv_partial_1m", "Net regulation volume, aFRR + IGCC (1 min)", "MW", "Balancing calculations", "PT1M",
     "aFRR up − aFRR down + IGCC up − IGCC down, from Elia's 1-minute data. Positive = upward regulation. Partial: mFRR "
     "and other activations are not published per minute."),
    ("be.calc.nrv_other_1m", "Regulation not explained by aFRR + IGCC (1 min)", "MW", "Balancing calculations", "PT1M",
     "(ACE − SI) − partial NRV. Elia defines SI = ACE − NRV, so ACE − SI is the full net regulation volume; what aFRR "
     "and IGCC do not explain is mostly mFRR (an inference, not a published value)."),
    ("be.calc.si_proj15_1m", "System imbalance, projected 15 min ahead (1 min)", "MW", "Balancing calculations", "PT1M",
     "Estimate of SI in 15 minutes (the time mFRR needs to deliver): the mean of the last 15 minutes of Elia's 1-minute "
     "system imbalance. In a backtest (7-10 Dec 2026) this was closer than the last value or an extended trend: mean "
     "error 127 MW. Negative = short."),
    ("be.calc.afrr_use_up_pct_1m", "aFRR upward in use (% of offered)", "%", "Balancing calculations", "PT1M",
     "Activated aFRR up (Elia, 1 min) as a share of the aFRR up energy offered for the quarter-hour (ENTSO-E A24)."),
    ("be.calc.afrr_use_down_pct_1m", "aFRR downward in use (% of offered)", "%", "Balancing calculations", "PT1M",
     "Activated aFRR down (Elia, 1 min) as a share of the aFRR down energy offered for the quarter-hour (ENTSO-E A24)."),
    ("be.calc.reserve_margin_up_1m", "Upward reserve margin after projected need", "MW", "Balancing calculations", "PT1M",
     "aFRR + mFRR up offered for the quarter-hour minus the projected upward need (−SI in 15 min, when short). "
     "Negative = the offered reserves would not cover it. Estimate."),
    ("be.calc.reserve_margin_down_1m", "Downward reserve margin after projected need", "MW", "Balancing calculations", "PT1M",
     "aFRR + mFRR down offered for the quarter-hour minus the projected downward need (SI in 15 min, when long). "
     "Negative = the offered reserves would not cover it. Estimate."),
    ("be.calc.reserve_left_up_pct_1m", "Upward reserves left after projected need", "%", "Balancing calculations", "PT1M",
     "Upward reserve margin as a share of the upward reserves offered. Below 30%: low; below 0%: cannot cover. Estimate."),
    ("be.calc.reserve_left_down_pct_1m", "Downward reserves left after projected need", "%", "Balancing calculations", "PT1M",
     "Downward reserve margin as a share of the downward reserves offered. Below 30%: low; below 0%: cannot cover. Estimate."),
    ("be.calc.mfrr_advice_1m", "mFRR advisory (+1 up, −1 down, 0 none)", "flag","Balancing calculations", "PT1M",
     "Advisory, not an instruction: +1 / −1 when the projected need in 15 minutes exceeds 1.25× the aFRR offered in "
     "that direction, so aFRR alone would run short; mFRR needs about 15 minutes to deliver. Backtest 7-10 Dec 2026: "
     "when it said 'up', regulation beyond aFRR + IGCC (mostly mFRR) followed 74% of the time."),
    ("be.calc.imb_price_est", "Imbalance price, estimate during the quarter-hour", "€/MWh", "Balancing calculations", "PT15M",
     "Estimate made with what is known during the quarter-hour: direction from Elia's 1-minute SI (else the 15-minute SI), "
     "MIP / MDP of the previous quarter-hour, and α as the median Elia applied at similar imbalances over the past year. "
     "Elia's rule (checked exactly on all quarter-hours since 2025): price = MIP + α when short, MDP − α when long."),
]
for _k, _label in (("load", "Load"), ("wind", "Wind"), ("solar", "Solar")):
    _CALC += [
        (f"be.calc.fc_err.{_k}.mae_24h", f"{_label} forecast error, mean absolute, last 24 h", "MW", "Forecast error", "PT15M",
         f"Mean of |measured − day-ahead forecast| over the 24 hours up to each quarter-hour (Elia data)."),
        (f"be.calc.fc_err.{_k}.bias_24h", f"{_label} forecast bias, last 24 h", "MW", "Forecast error", "PT15M",
         f"Mean of (measured − day-ahead forecast) over the last 24 hours. Positive = more than forecast."),
        (f"be.calc.fc_err.{_k}.mae_7d", f"{_label} forecast error, mean absolute, last 7 days", "MW", "Forecast error", "PT15M",
         f"Mean of |measured − day-ahead forecast| over the 7 days up to each quarter-hour: the trend behind the 24-hour value."),
    ]
for _k, _label, _u in (("si", "System imbalance", "MW"), ("price", "Imbalance price", "€/MWh")):
    for _q in ("p10", "p50", "p90"):
        _CALC.append((f"be.calc.typical.{_k}.{_q}", f"{_label}, typical {_q} for this weekday and time", _u, "Typical day",
                      "PT15M", f"{_q} of Elia's values on the same weekday, same quarter-hour ± 15 min (Brussels time), "
                      "over the previous 8 weeks."))
    _CALC.append((f"be.calc.typical.{_k}.score", f"{_label} vs typical for this weekday and time", "×", "Typical day", "PT15M",
                  "(value − typical median) / (typical p90 − p10). Beyond ±1.5: unusual for this weekday and time."))
for _sid, _name, _unit, _cat, _res, _desc in _CALC:
    _add(_s(_sid, _name, _unit, _cat, CALC_SRC, CALC_URL, ELIA_LICENCE + " (derived); ENTSO-E terms for offered bids",
            _res, _desc))

STATIC: dict[str, SeriesDef] = {d.id: d for d in _STATIC}


def slug(text: str) -> str:
    """'UnitedKingdom' / 'United Kingdom' -> 'united-kingdom'."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text.strip())
    return re.sub(r"[^a-z0-9]+", "-", spaced.lower()).strip("-")


def _title(slug_text: str) -> str:
    return " ".join(w.capitalize() for w in slug_text.split("-"))


ZONE_NAMES = {"be": "Belgium", "fr": "France", "nl": "Netherlands", "de-lu": "Germany-Luxembourg"}
OUTAGE_FUELS = {"total": "all units", "forced": "unplanned outages", "nuclear": "nuclear", "gas": "gas", "coal": "coal and lignite",
                "hydro": "hydro"}
GEN_FUELS = {"total": "total", "nuclear": "nuclear", "gas": "gas", "hard-coal": "hard coal", "lignite": "lignite", "wind": "wind",
             "solar": "solar", "hydro": "hydro", "biomass": "biomass"}
ENTSOE_URL = "https://transparency.entsoe.eu/"


def _zone_part(series_id: str, kind: str) -> tuple[str, str] | None:
    """'fr.outage.nuclear' -> ('fr', 'nuclear') for kind 'outage'."""
    m = re.fullmatch(rf"([a-z]+(?:-[a-z]+)?)\.{kind}\.([a-z-]+)", series_id)
    return (m.group(1), m.group(2)) if m and m.group(1) in ZONE_NAMES else None


def definition(series_id: str) -> SeriesDef | None:
    if series_id in STATIC:
        return STATIC[series_id]
    if (zp := _zone_part(series_id, "outage")) and zp[1] in OUTAGE_FUELS:
        zone, fuel = ZONE_NAMES[zp[0]], OUTAGE_FUELS[zp[1]]
        return SeriesDef(series_id, f"Unavailable capacity, {zone}: {fuel}", "MW", "Outages",
                         "ENTSO-E Transparency Platform, unavailability of production and generation units (A80, REMIT)",
                         ENTSOE_URL, ENTSOE_LICENCE, "PT60M",
                         "Sum of the capacity that power plants report as unavailable, hour by hour, planned and unplanned. "
                         "Each unit counts once, even when two reports overlap. Future hours show planned outages as reported "
                         "now. Outages that last more than half a year (construction, mothballing, closure) are included.",
                         700 + list(OUTAGE_FUELS).index(zp[1]))
    if (zp := _zone_part(series_id, "gen")) and zp[0] != "be" and zp[1] in GEN_FUELS:
        zone, fuel = ZONE_NAMES[zp[0]], GEN_FUELS[zp[1]]
        return SeriesDef(series_id, f"Generation, {zone}: {fuel}", "MW", "Neighbour generation",
                         "ENTSO-E Transparency Platform, actual generation per production type (A75)", ENTSOE_URL, ENTSOE_LICENCE,
                         "PT60M", "Hourly average of the published values. Published with about an hour's delay, and the last "
                         "hours are often revised.", 800 + list(GEN_FUELS).index(zp[1]))
    if series_id.startswith("be.gen."):
        fuel = _title(series_id.removeprefix("be.gen."))
        return SeriesDef(series_id, f"Generation: {fuel}", "MW", "Generation by fuel",
                         "Elia Open Data ods201 (actual generation per fuel type, D+1)", ods("ods201"), ELIA_LICENCE, "PT15M",
                         "Updated about once a day; the most recent hours appear with a delay.", 500)
    if series_id.startswith("be.flow."):
        country = _title(series_id.removeprefix("be.flow."))
        return SeriesDef(series_id, f"Physical flow, Belgium–{country}", "MW", "Cross-border flows",
                         "Elia Open Data ods026 (history) + ods160 (near real-time)", ods("ods026"), ELIA_LICENCE, "PT15M",
                         "Physical flow at the border, sign as published by Elia.", 600)
    return None
