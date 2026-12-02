"""LOOQME Meta Ads -> Google Sheets sync. Read-only Meta access; write-only Sheet outputs."""
from __future__ import annotations

import json
import logging
import os
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import gspread
import requests
from google.oauth2.service_account import Credentials

LOG = logging.getLogger("looqme")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

META_TOKEN = os.environ["META_ACCESS_TOKEN"]
SHEET_ID = os.environ["GOOGLE_SHEET_ID"]
CREDENTIALS_JSON = os.environ["GOOGLE_CREDENTIALS_JSON"]
ACCOUNT_ID = "112735379517842"
API_VERSION = os.getenv("META_API_VERSION", "v27.0")
EXPECTED_CURRENCY = os.getenv("META_EXPECTED_CURRENCY", "USD")
START_DATE = date(2026, 11, 1)
LOOKBACK_DAYS = 35
KIEV = ZoneInfo("Europe/Kyiv")
GRAPH = "https://graph.facebook.com/" + API_VERSION
CREATIVE_SHEETS = {
    "LOOQME Hub": "Креативи · LOOQME Hub",
    "GetBuzz": "Креативи · GetBuzz",
    "Reports": "Креативи · Reports",
    "THINK": "Креативи · THINK",
}
DIRECTION_SHEETS = list(CREATIVE_SHEETS)
RAW_COLS = [
    "date", "direction", "ad_account_id", "campaign_id", "campaign_name",
    "adset_id", "adset_name", "ad_id", "spend", "impressions",
    "link_clicks", "all_clicks", "lpv", "leads", "instagram_follows",
    "purchases", "purchase_value", "currency", "ad_name", "creative_url",
    "sync_at", "registrations", "trial_starts", "qualified_leads",
    "action_types", "creative_id",
]
INSIGHTS_FIELDS = [
    "date_start", "campaign_id", "campaign_name", "adset_id", "adset_name",
    "ad_id", "ad_name", "spend", "impressions", "inline_link_clicks",
    "clicks", "actions", "action_values",
]

def action_names(env_name: str, defaults: list[str]) -> list[str]:
    extra = [x.strip() for x in os.getenv(env_name, "").split(",") if x.strip()]
    return list(dict.fromkeys(defaults + extra))

ACTION_TYPES = {
    "leads": [
        "offsite_conversion.fb_pixel_lead",
        "onsite_conversion.lead_grouped",
        "lead",
        "leadgen.other",
    ],
    "registrations": action_names("META_REGISTRATION_ACTION_TYPES", [
        "offsite_conversion.fb_pixel_complete_registration",
        "omni_complete_registration",
        "complete_registration",
    ]),
    "trial_starts": action_names("META_TRIAL_ACTION_TYPES", [
        "offsite_conversion.fb_pixel_start_trial",
        "omni_start_trial",
        "start_trial",
    ]),
    "qualified_leads": action_names("META_QUALIFIED_ACTION_TYPES", [
        "offsite_conversion.fb_pixel_qualified_lead",
        "qualified_lead",
    ]),
    "purchases": [
        "offsite_conversion.fb_pixel_purchase",
        "onsite_web_purchase",
        "omni_purchase",
        "purchase",
    ],
}

def classify(name: str) -> str:
    text = (name or "").upper()
    if "THINK" in text:
        return "THINK"
    if any(s in text for s in ("GETBUZZ", "GET-BUZZ", "GET BUZZ", "GET_BUZZ")):
        return "GetBuzz"
    if "REPORT" in text or "ЗВІТ" in text:
        return "Reports"
    if "LOOQME" in text or "LOOQ ME" in text or "HUB" in text:
        return "LOOQME Hub"
    return "Unmapped"

def first_action(source: dict[str, float], names: list[str], default=None):
    # Multiple Meta action types can describe the SAME purchase/lead.
    # Never sum aliases, since this would double-count one event.
    for name in names:
        if name in source:
            return int(source[name])
    return default

def numeric(val, default=0):
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

def _as_int(val):
    return int(numeric(val))

class Meta:
    def __init__(self):
        self.sess = requests.Session()
        self.sess.headers.update({"Authorization": "Bearer " + META_TOKEN})
        self.with_ig_follow = True

    def get(self, endpoint: str, params: dict[str, Any]) -> dict:
        url = GRAPH + "/" + endpoint.lstrip("/")
        for attempt in range(5):
            try:
                resp = self.sess.get(url, params=params, timeout=115)
                payload = resp.json()
            except (requests.RequestException, ValueError) as exc:
                if attempt == 4:
                    raise RuntimeError("Meta network/non-JSON failure") from exc
                time.sleep(3 * (2 ** attempt))
                continue
            if resp.ok:
                return payload
            err = payload.get("error", {}) if isinstance(payload, dict) else {}
            message = str(err.get("message", "unknown Meta API error"))
            code = err.get("code")
            if resp.status_code in (429, 500, 502, 503, 504) or code in (1, 2, 4, 17, 32, 613):
                if attempt == 4:
                    raise RuntimeError("Meta temporary error after retries: " + message)
                time.sleep(min(5 * (2 ** attempt), 90))
                continue
            # No tokens or query parameters are logged.
            raise RuntimeError("Meta API error (%s): %s" % (resp.status_code, message))
        raise RuntimeError("Meta API exhausted retries")

    def pages(self, endpoint: str, params: dict) -> list[dict]:
        results, after = [], None
        while True:
            args = dict(params)
            if after:
                args["after"] = after
            data = self.get(endpoint, args)
            results.extend(data.get("data", []))
            paging = data.get("paging", {})
            next_after = paging.get("cursors", {}).get("after")
            if not paging.get("next") or not next_after or next_after == after:
                break
            after = next_after
        return results

    def account_currency(self) -> str:
        meta = self.get("act_" + ACCOUNT_ID, {"fields": "account_id,currency"})
        return str(meta.get("currency", ""))

    def insights(self, start: date, end: date, currency: str) -> list[dict]:
        out = []
        day = start
        while day <= end:
            until = min(day + timedelta(days=6), end)
            LOG.info("Insights period %s .. %s", day, until)
            fields = INSIGHTS_FIELDS + (["instagram_profile_follow"] if self.with_ig_follow else [])
            params = {
                "level": "ad", "fields": ",".join(fields),
                "time_range": json.dumps({"since": day.isoformat(), "until": until.isoformat()}),
                "time_increment": 1, "limit": 200,
                "action_attribution_windows": '["7d_click","1d_view"]',
            }
            try:
                chunk = self.pages("act_" + ACCOUNT_ID + "/insights", params)
            except RuntimeError as exc:
                if self.with_ig_follow and "instagram_profile_follow" in str(exc).lower():
                    LOG.warning("Meta does not expose instagram_profile_follow; leaving follows blank")
                    self.with_ig_follow = False
                    params["fields"] = ",".join(INSIGHTS_FIELDS)
                    chunk = self.pages("act_" + ACCOUNT_ID + "/insights", params)
                else:
                    raise
            for x in chunk:
                aa = {a["action_type"]: numeric(a.get("value")) for a in x.get("actions", [])
                      if a.get("action_type")}
                av = {a["action_type"]: numeric(a.get("value")) for a in x.get("action_values", [])
                      if a.get("action_type")}
                follows = x.get("instagram_profile_follow")
                # Numeric is blank when the API does not return this field.
                if follows is None and "instagram_profile_follow" in aa:
                    follows = aa["instagram_profile_follow"]
                purchase_name = next((t for t in ACTION_TYPES["purchases"] if t in av), None)
                spend = numeric(x.get("spend"))
                out.append({
                    "date": str(x["date_start"]),
                    "direction": classify(x.get("campaign_name", "")),
                    "ad_account_id": ACCOUNT_ID,
                    "campaign_id": str(x.get("campaign_id", "")),
                    "campaign_name": x.get("campaign_name", ""),
                    "adset_id": str(x.get("adset_id", "")),
                    "adset_name": x.get("adset_name", ""),
                    "ad_id": str(x.get("ad_id", "")),
                    "spend": spend,
                    "impressions": _as_int(x.get("impressions")),
                    "link_clicks": _as_int(x.get("inline_link_clicks")),
                    "all_clicks": _as_int(x.get("clicks")),
                    "lpv": first_action(aa, ["landing_page_view"], 0),
                    "leads": first_action(aa, ACTION_TYPES["leads"], 0),
                    "instagram_follows": (_as_int(follows) if follows is not None else None),
                    "purchases": first_action(aa, ACTION_TYPES["purchases"], 0),
                    "purchase_value": numeric(av.get(purchase_name)) if purchase_name else None,
                    "currency": currency,
                    "ad_name": x.get("ad_name", ""),
                    "creative_url": "",
                    "sync_at": datetime.now(KIEV).isoformat(timespec="seconds"),
                    "registrations": first_action(aa, ACTION_TYPES["registrations"]),
                    "trial_starts": first_action(aa, ACTION_TYPES["trial_starts"]),
                    "qualified_leads": first_action(aa, ACTION_TYPES["qualified_leads"]),
                    "action_types": ",".join(sorted(aa.keys())),
                    "creative_id": "",
                })
            LOG.info("Received %s daily ad rows", len(chunk))
            day = until + timedelta(days=1)
            time.sleep(0.25)
        return out

    def creative(self, ad_id: str) -> dict:
        try:
            res = self.get(ad_id, {"fields": "creative{id,thumbnail_url,image_url}"})
            cr = res.get("creative", {}) or {}
            return {
                "creative_url": cr.get("thumbnail_url") or cr.get("image_url") or "",
                "creative_id": str(cr.get("id") or ""),
            }
        except Exception as exc:
            LOG.warning("Creative metadata missing for ad %s: %s", ad_id, type(exc).__name__)
            return {"creative_url": "", "creative_id": ""}

class Sheets:
    def __init__(self):
        creds = Credentials.from_service_account_info(
            json.loads(CREDENTIALS_JSON),
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        self.book = gspread.authorize(creds).open_by_key(SHEET_ID)

    def worksheet(self, title: str):
        return self.book.worksheet(title)

    def current(self) -> list[dict]:
        ws = self.worksheet("raw_meta")
        rows = ws.get("A4:Z20000", value_render_option="UNFORMATTED_VALUE")
        out = []
        for cells in rows:
            if not cells or not str(cells[0]).strip():
                continue
            full = (cells + [""] * len(RAW_COLS))[:len(RAW_COLS)]
            x = dict(zip(RAW_COLS, full))
            x["date"] = str(x["date"])[:10]
            x["ad_id"] = str(x.get("ad_id", "")).strip()
            for m in ("spend", "purchase_value"):
                x[m] = numeric(x[m], 0) if x[m] != "" else None
            for m in ("impressions", "link_clicks", "all_clicks", "lpv", "leads",
                      "instagram_follows", "purchases", "registrations",
                      "trial_starts", "qualified_leads"):
                x[m] = _as_int(x[m]) if x[m] != "" else None
            out.append(x)
        return out

    @staticmethod
    def capacity(ws, need: int):
        if ws.row_count < need:
            ws.resize(rows=need + 150)

    def rewrite(self, title: str, start_row: int, width: int, rows: list[list],
                input_type: str = "RAW"):
        ws = self.worksheet(title)
        self.capacity(ws, start_row + len(rows) + 25)
        last_col = gspread.utils.rowcol_to_a1(1, width).rstrip("1")
        ws.batch_clear([f"A{start_row}:{last_col}{ws.row_count}"])
        if not rows:
            return
        for i in range(0, len(rows), 350):
            chunk = rows[i:i + 350]
            s = start_row + i
            ws.update(range_name=f"A{s}:{last_col}{s + len(chunk) - 1}",
                      values=chunk, value_input_option=input_type)

    def write_raw(self, rows: list[dict]):
        if len(rows) > 19997:
            raise RuntimeError("raw_meta exceeds formula range (20,000 rows); extend template first")
        data = [[r.get(k) if r.get(k) is not None else "" for k in RAW_COLS] for r in rows]
        self.rewrite("raw_meta", 4, len(RAW_COLS), data)

    def write_campaigns(self, rows: list[dict]):
        for direction in DIRECTION_SHEETS:
            data = summarise(rows, ("direction", "campaign_id"), direction)
            output = []
            for s in data:
                spend, links = s["spend"], s["link_clicks"]
                lead, follows = s["leads"], s["instagram_follows"]
                output.append([
                    s["campaign_name"], "'" + s["campaign_id"], round(spend, 2),
                    s["impressions"], links, s["lpv"], lead, s["registrations"],
                    s["trial_starts"], s["purchases"], follows,
                    safe_div(links, s["impressions"]), safe_div(spend, links),
                    safe_div(spend, lead), safe_div(spend, follows),
                ] + (
                    ["Форма" if "форма" in s["campaign_name"].lower() else "Сайт"]
                    if direction == "Reports" else []
                ))
            self.rewrite(direction, 22, 16 if direction == "Reports" else 15,
                         output, "USER_ENTERED")
            LOG.info("Updated campaign breakdown %s (%s rows)", direction, len(output))

    def write_periods(self, rows: list[dict], complete_through: date):
        """Materialize daily and monthly views; sums always derive from raw ad-days."""
        for direction in DIRECTION_SHEETS:
            for granularity, suffix in (("day", "Дні"), ("month", "Місяці")):
                data = build_period_rows(rows, direction, granularity, complete_through)
                title = direction + " · " + suffix
                self.rewrite(title, 7, 23, data, "USER_ENTERED")
                LOG.info("Updated %s with %d periods", title, len(data))

    def write_creatives(self, rows: list[dict]):
        aggregates = summarise(rows, ("direction", "ad_id"), None)
        for direction in DIRECTION_SHEETS + ["ALL"]:
            these = aggregates if direction == "ALL" else [
                x for x in aggregates if x["direction"] == direction
            ]
            output = []
            for x in these:
                image_url = x["creative_url"].replace('"', "%22")
                preview = ('=IFERROR(IMAGE("' + image_url + '");"")') if image_url else ""
                spend, links = x["spend"], x["link_clicks"]
                lead, follows = x["leads"], x["instagram_follows"]
                if direction == "ALL":
                    output.append([
                        x["direction"], x["campaign_name"], x["adset_name"],
                        x["ad_name"], "'" + x["ad_id"], preview,
                        round(spend, 2), x["impressions"], links,
                        safe_div(links, x["impressions"]), safe_div(spend, links),
                        lead, safe_div(spend, lead), follows, safe_div(spend, follows),
                    ])
                else:
                    output.append([
                        preview, x["ad_name"], x["campaign_name"], x["adset_name"],
                        "'" + x["ad_id"], round(spend, 2), x["impressions"],
                        links, x["lpv"], lead, x["registrations"], x["trial_starts"],
                        x["purchases"], follows, safe_div(links, x["impressions"]),
                        safe_div(spend, links), safe_div(spend, lead),
                        safe_div(spend, follows), safe_div(lead, x["lpv"]),
                        safe_div(x["trial_starts"], x["registrations"]),
                        x["last_date"],
                    ])
            title = "Креативи" if direction == "ALL" else CREATIVE_SHEETS[direction]
            self.rewrite(title, 6 if direction == "ALL" else 5,
                         15 if direction == "ALL" else 21, output,
                         "USER_ENTERED")
            LOG.info("Updated creatives %s (%s rows)", title, len(output))

def build_period_rows(rows: list[dict], direction: str,
                      granularity: str, through: date) -> list[list]:
    """Aggregate ad-level facts by day/month, preserving missing conversion signals."""
    if granularity not in ("day", "month"):
        raise ValueError("granularity must be day or month")
    selected = [x for x in rows if x.get("direction") == direction
                and START_DATE.isoformat() <= x.get("date", "") <= through.isoformat()]
    if not selected:
        # No matching campaigns: unknown / unmapped is not silently reported as zero.
        return []

    fields = ("spend", "impressions", "link_clicks", "lpv", "leads",
              "registrations", "trial_starts", "purchases",
              "instagram_follows", "purchase_value")
    buckets = {}
    for item in selected:
        period = item["date"] if granularity == "day" else item["date"][:7]
        if period not in buckets:
            buckets[period] = {name: None for name in fields}
        values = buckets[period]
        for name in fields:
            value = item.get(name)
            if value is not None and value != "":
                values[name] = (values[name] or 0) + numeric(value)

    if granularity == "day":
        periods = []
        cursor = START_DATE
        while cursor <= through:
            periods.append(cursor.isoformat())
            cursor += timedelta(days=1)
    else:
        periods = []
        y, m = START_DATE.year, START_DATE.month
        while (y, m) <= (through.year, through.month):
            periods.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    output = []
    for period in reversed(periods):
        val = buckets.get(period)
        if val is None:
            # Known direction, but no delivery in this calendar bucket.
            val = {name: (0 if name in (
                "spend", "impressions", "link_clicks", "lpv",
                "leads", "purchases") else None) for name in fields}
        (spend, imps, clicks, lpv, leads, regs, trials, purchases,
         follows, revenue) = (val[k] for k in fields)

        def count_or_blank(v):
            return "" if v is None else int(v)

        output.append([
            period,
            round(spend or 0, 2),
            int(imps or 0),
            int(clicks or 0),
            int(lpv or 0),
            int(leads or 0),
            count_or_blank(regs),
            count_or_blank(trials),
            int(purchases or 0),
            count_or_blank(follows),
            round(revenue, 2) if revenue is not None else "",
            safe_div(1000 * (spend or 0), imps),
            safe_div(clicks, imps),
            safe_div(spend, clicks),
            safe_div(spend, leads),
            safe_div(spend, regs),
            safe_div(spend, trials),
            safe_div(spend, follows),
            safe_div(lpv, clicks),
            "" if direction == "Reports" else safe_div(leads, lpv),
            safe_div(regs, lpv),
            safe_div(trials, regs),
            safe_div(purchases, trials),
        ])
    return output


def safe_div(n, d):
    if n is None or d is None or not d:
        return ""
    return round(float(n) / float(d), 5)

def summarise(rows: list[dict], keys: tuple[str, ...], direction: str | None):
    groups = {}
    measures = ("spend", "impressions", "link_clicks", "all_clicks", "lpv",
                "leads", "instagram_follows", "registrations", "trial_starts",
                "qualified_leads", "purchases", "purchase_value")
    for x in rows:
        if direction is not None and x["direction"] != direction:
            continue
        key = tuple(x.get(k) for k in keys)
        if key not in groups:
            groups[key] = {k: x.get(k, "") for k in (
                "direction", "campaign_id", "campaign_name",
                "adset_name", "ad_id", "ad_name", "creative_url",
            )}
            groups[key]["last_date"] = x["date"]
            for m in measures:
                groups[key][m] = None
        g = groups[key]
        if x["date"] >= g["last_date"]:
            g["last_date"] = x["date"]
            for field in ("ad_name", "adset_name", "campaign_name", "creative_url"):
                if x.get(field):
                    g[field] = x[field]
        for m in measures:
            v = x.get(m)
            if v is not None and v != "":
                g[m] = (g[m] or 0) + numeric(v)
    for g in groups.values():
        for f in ("spend", "impressions", "link_clicks", "all_clicks", "lpv",
                  "leads", "purchases"):
            g[f] = g[f] or 0
        for f in ("impressions", "link_clicks", "all_clicks", "lpv",
                  "leads", "instagram_follows", "registrations",
                  "trial_starts", "qualified_leads", "purchases"):
            if g[f] is not None:
                g[f] = int(g[f])
    return sorted(groups.values(), key=lambda x: x["spend"], reverse=True)

def merge_rows(existing: list[dict], current: list[dict], start: date) -> list[dict]:
    cutoff = start.isoformat()
    by_key = {}
    for x in existing:
        if x["date"] < cutoff and x.get("ad_id"):
            by_key[(x["date"], x["ad_id"])] = x
    for x in current:
        if x.get("ad_id"):
            by_key[(x["date"], x["ad_id"])] = x
    return sorted(by_key.values(), key=lambda x: (x["date"], x["ad_id"]))

def run():
    today = datetime.now(KIEV).date()
    complete_through = today - timedelta(days=1)
    if complete_through < START_DATE:
        raise RuntimeError("No completed day yet since dashboard start")
    sheets = Sheets()
    old = sheets.current()
    latest = max((date.fromisoformat(x["date"]) for x in old), default=None)
    # First run: backfill entire history since 2026-11-01.
    # Subsequent runs: redo last 35 days to accommodate attribution adjustments.
    start = START_DATE if latest is None else max(
        START_DATE, min(complete_through - timedelta(days=LOOKBACK_DAYS - 1),
                        latest - timedelta(days=2))
    )
    LOG.info("Meta account %s, sync %s .. %s (completed days)", ACCOUNT_ID, start, complete_through)
    meta = Meta()
    currency = meta.account_currency()
    if currency != EXPECTED_CURRENCY:
        raise RuntimeError(
            "Meta account currency is %s, but dashboard expects %s. "
            "Fix reporting currency/labels before syncing." %
            (currency, EXPECTED_CURRENCY)
        )
    fresh = meta.insights(start, complete_through, currency)
    if not fresh:
        LOG.warning("Meta returned zero daily rows; original sheet left unchanged")
        return
    old_creatives = {
        r["ad_id"]: {
            "creative_url": r.get("creative_url") or "",
            "creative_id": r.get("creative_id") or "",
        }
        for r in old if r.get("ad_id") and r.get("creative_url")
    }
    all_ids = set(x["ad_id"] for x in fresh if x["ad_id"])
    for i, ad_id in enumerate(sorted(all_ids), 1):
        if ad_id not in old_creatives:
            old_creatives[ad_id] = meta.creative(ad_id)
            if i % 10 == 0:
                LOG.info("Read creative %d/%d", i, len(all_ids))
            time.sleep(0.4)
    for r in fresh:
        cr = old_creatives.get(r["ad_id"], {})
        r["creative_url"] = cr.get("creative_url", "")
        r["creative_id"] = cr.get("creative_id", "")
    merged = merge_rows(old, fresh, start)
    unique_actions = set()
    for x in fresh:
        unique_actions.update((x.get("action_types") or "").split(","))
    LOG.info("Reported Meta action types: %s", ",".join(sorted(unique_actions)))
    if all(r["direction"] != "GetBuzz" or r["trial_starts"] is None for r in fresh):
        LOG.warning("GetBuzz StartTrial action absent; trial figures will remain blank")
    if all(r["direction"] != "THINK" or r["instagram_follows"] is None for r in fresh):
        LOG.warning("THINK instagram_profile_follow metric not returned")
    unmapped = sorted(set(r["campaign_name"] for r in merged if r["direction"] == "Unmapped"))
    if unmapped:
        LOG.warning("Unmapped campaign names (not silently attributed): %s", unmapped)
    sheets.write_raw(merged)
    sheets.write_campaigns(merged)
    sheets.write_creatives(merged)
    sheets.write_periods(merged, complete_through)
    updated_at = datetime.now(KIEV).strftime("%d.%m.%Y %H:%M")
    sheets.worksheet("Огляд").update(
        range_name="A20",
        values=[["Meta Ads: оновлено %s | Google Ads: другий етап | CRM: не підключено" % updated_at]],
        value_input_option="RAW",
    )
    LOG.info("Success: %s historical Meta rows, %s new/updated", len(merged), len(fresh))

if __name__ == "__main__":
    run()
