"""KAMIS market prices -> the lake, raw.

    python ingestion/kamis.py                    # every product in config.PRODUCTS, new rows only
    python ingestion/kamis.py 1 61               # just products 1 and 61
    python ingestion/kamis.py --full             # ignore what the lake holds and read the whole history

The site lists prices newest first. For each product the script reads pages from the top until it reaches rows older
than (the newest date already in the lake) minus LOOKBACK_DAYS, so rows the site adds or corrects a few days late are
still caught. The first run for a product has nothing in the lake, so it reads everything.
Nothing is parsed or cleaned: every value is saved as the text the site shows. Rows the lake already holds are skipped,
so re-running is safe.
"""
import argparse
import sys
import time
from datetime import datetime, timedelta

import lxml.html
import pandas as pd
from playwright.sync_api import sync_playwright

import config
import lake
import schema

BASE = "https://kamis.kilimo.go.ke/site/market"
LOOKBACK_DAYS = 7
PER_PAGE = 500
FULL_PER_PAGE = 3000          # the site's maximum per page, used when the lake has nothing yet
SLEEP_BETWEEN_PAGES = 1.5
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# ---------------------------------------------------------------- reading a page
def page_url(product, offset, per_page):
    path = BASE if offset == 0 else f"{BASE}/{offset}"
    return f"{path}?product={product}&per_page={per_page}"


def read_table(html):
    """The first table on the page as a list of {column: text}. Values are the cell text as shown, nothing else."""
    tables = lxml.html.fromstring(html).xpath("//table")
    if not tables:
        return []
    table = tables[0]
    head = [" ".join(th.text_content().split()) for th in (table.xpath(".//thead//th") or table.xpath(".//tr[1]/th"))]
    if set(head) != set(schema.headers):
        raise RuntimeError(f"the table's columns are not what we expect: {head}")
    names = [schema.headers[h] for h in head]
    rows = []
    for tr in table.xpath(".//tbody/tr") or table.xpath(".//tr[position()>1]"):
        cells = [td.text_content().strip() for td in tr.xpath("./td")]
        if len(cells) == len(names):
            rows.append(dict(zip(names, cells)))
    return rows


def day_of(text):
    # only used to decide where to stop reading; the saved value stays the site's own text
    try:
        return pd.to_datetime(text).date()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- fetching
def fetch_since(page, product, cutoff, per_page):
    """Read pages newest-first until a page reaches rows older than cutoff (None = read everything).
    Returns (rows, pages_read, rows_read); rows are the ones on or after the cutoff."""
    rows, offset, pages_read, rows_read = [], 0, 0, 0
    while True:
        url = page_url(product, offset, per_page)
        print(f"  GET {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=120000)
        try:
            page.wait_for_selector("table tbody tr", timeout=120000)
        except Exception:
            if pages_read == 0:
                raise RuntimeError("no table on the first page: the site did not answer or blocked us")
            print("  no table rows -> that was the end")
            break

        found = read_table(page.content())
        if not found:
            break
        pages_read += 1
        rows_read += len(found)
        days = [day_of(r["date"]) for r in found]

        # loud failure if the site ever changes its ordering (stopping early relies on it)
        known = [d for d in days if d is not None]
        if any(a < b for a, b in zip(known, known[1:])):
            raise RuntimeError("page is not newest-first: stopping rather than saving a partial window")

        rows += [r for r, d in zip(found, days) if cutoff is None or d is None or d >= cutoff]
        reached_old = cutoff is not None and bool(known) and min(known) < cutoff
        if reached_old or len(found) < per_page:
            break
        offset += per_page
        time.sleep(SLEEP_BETWEEN_PAGES)
    return rows, pages_read, rows_read


# ---------------------------------------------------------------- run
def cutoff_for(con, product, full):
    """The date to read back to, or None for everything."""
    if full:
        return None
    held = [d for d in (day_of(t) for t in lake.dates_in_lake(con, product)) if d is not None]
    return (max(held) - timedelta(days=LOOKBACK_DAYS)) if held else None


def run_product(con, page, product):
    name = config.PRODUCTS.get(product, "?")
    started = datetime.now()
    cutoff = cutoff_for(con, product, ARGS.full)
    per_page = PER_PAGE if cutoff is not None else FULL_PER_PAGE
    print(f"\n[{product} {name}] " + (f"reading back to {cutoff}" if cutoff else "reading everything"))
    log = {"started_at": started, "product_id": product, "cutoff": str(cutoff) if cutoff else None,
           "pages_read": 0, "rows_read": 0, "outcome": "failed"}
    rows = []
    try:
        rows, log["pages_read"], log["rows_read"] = fetch_since(page, product, cutoff, per_page)
        log["outcome"] = "finished"
    finally:
        new = lake.save(con, product, rows if log["outcome"] == "finished" else [], log)
    print(f"  read {log['rows_read']} rows, {new} new")
    return new


def main(products):
    started = time.time()
    con = lake.connect()
    lake.create_tables(con)
    failed, total_new = [], 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(user_agent=UA).new_page()
        for product in products:
            try:
                total_new += run_product(con, page, product)
            except Exception as error:
                print(f"  product {product} failed: {error}")
                failed.append(product)
                if "no table on the first page" in str(error):
                    print("  the site is not answering: skipping the rest")
                    break
        browser.close()
    con.close()
    print(f"\ndone in {time.time() - started:.0f}s: {total_new} new rows saved"
          + (f"; failed: {failed}" if failed else ""))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="KAMIS market prices -> the lake")
    parser.add_argument("products", nargs="*", type=int, help="product ids; none = all in config.PRODUCTS")
    parser.add_argument("--full", action="store_true", help="read the whole history for each product")
    ARGS = parser.parse_args()
    unknown = [p for p in ARGS.products if p not in config.PRODUCTS]
    if unknown:
        raise SystemExit(f"not in config.PRODUCTS: {unknown}")
    main(ARGS.products or list(config.PRODUCTS))
