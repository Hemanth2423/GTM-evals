"""Pull a one-time offline snapshot of public SEC EDGAR facts for the demo companies.

Usage: python scripts/fetch_sec.py   (needs SEC_USER_AGENT in .env)
Writes data/sec_snapshot.json. Run once; the snapshot is committed so the demo needs no network.
"""
import json
import os
import ssl
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

import certifi
from dotenv import load_dotenv

load_dotenv()
TICKERS = ["TWLO", "DOCU", "DDOG", "HUBS", "DBX", "MDB", "BOX", "OKTA", "ZS", "GTLB", "CFLT"]
REVENUE_TAGS = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"]
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())  # python.org builds lack system certs
OUT = Path(__file__).resolve().parent.parent / "data" / "sec_snapshot.json"


def get_json(url):
    agent = os.environ["SEC_USER_AGENT"]
    time.sleep(0.2)  # SEC asks for at most 10 requests per second
    with urlopen(Request(url, headers={"User-Agent": agent, "Accept-Encoding": "identity"}), context=SSL_CONTEXT) as r:
        return json.load(r)


def latest_annual_revenue(facts):
    """Latest full-year revenue reported on a 10-K, across the usual revenue tags."""
    best = None
    for tag in REVENUE_TAGS:
        for row in facts.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", []):
            if row.get("form") != "10-K" or "start" not in row:
                continue
            days = (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days
            if not 350 <= days <= 380:
                continue
            if best is None or row["end"] > best["period_end"]:
                best = {"value_usd": row["val"], "period_start": row["start"], "period_end": row["end"],
                        "fiscal_year": row.get("fy"), "filed": row["filed"], "xbrl_tag": tag}
    return best


def main():
    index = {v["ticker"]: v for v in get_json("https://www.sec.gov/files/company_tickers.json").values()}
    companies, missing = [], []
    for ticker in TICKERS:
        if ticker not in index:
            missing.append(ticker)
            continue
        cik = f"{index[ticker]['cik_str']:010d}"
        sub_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        sub, facts = get_json(sub_url), get_json(facts_url)
        recent = sub["filings"]["recent"]
        ten_ks = [recent["filingDate"][i] for i, f in enumerate(recent["form"]) if f == "10-K"]
        addr = sub["addresses"]["business"]
        companies.append({
            "ticker": ticker,
            "cik": cik,
            "legal_name": sub["name"],
            "sic": sub.get("sic"),
            "industry": sub.get("sicDescription"),
            "hq_city": addr.get("city"),
            "hq_state": addr.get("stateOrCountry"),
            "latest_10k_filed": ten_ks[0] if ten_ks else None,
            "annual_revenue": latest_annual_revenue(facts),
            "sources": [sub_url, facts_url],
        })
        print(f"ok  {ticker:5} {sub['name']}")
    OUT.write_text(json.dumps({
        "source": "SEC EDGAR (public filings)",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "missing_tickers": missing,
        "companies": companies,
    }, indent=2))
    print(f"wrote {OUT} ({len(companies)} companies, missing: {missing or 'none'})")


if __name__ == "__main__":
    main()
