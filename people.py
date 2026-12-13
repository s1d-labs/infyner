"""Task `people`: fetch Infyner /people-profile/<slug>/<din> pages (public director profiles, allowed by robots.txt), store the
pages as a tar and one record per DIN: the director's current companies with CIN, designation and MCA status.
Past companies are sign-in only and are not read. Same block handling as pages.py: it never tries to pass a challenge page.
One queue item = 50 DINs (rows [din] in payload["companies"], the shape family.items() builds).
"""
import gzip, io, os, sys, tarfile, time
from concurrent.futures import ThreadPoolExecutor

from scrape_hub_client import HubClient, timed_get

from pages import CHALLENGE, SITE, session, wait_until
from parse import strip
from people_parse import parse

PROJECT = os.environ["SCRAPE_POOL_PROJECT"]
DEADLINE = time.time() + float(os.environ.get("SCRAPE_MAX_HOURS", "1")) * 3600 - 180


def fetch(hub, din):
    """-> (status, html): ok, missing, block, error. The site redirects /people-profile/x/<din> to the right slug."""
    r = timed_get(hub, session(), f"{SITE}/people-profile/x/{din}", timeout=45)
    if r is None:
        return "error", None
    if r.status_code == 404:
        return "missing", None
    if r.status_code in (403, 429, 503) or (r.status_code == 200 and CHALLENGE.search(r.text[:20000])):
        if r.status_code == 200:
            hub.metric("http_challenge"); hub.block()
        ra = r.headers.get("Retry-After", "")
        wait_until[0] = max(wait_until[0], time.time() + (int(ra) if ra.isdigit() else 120))
        return "block", None
    if r.status_code != 200:
        hub.error()
        return "error", None
    if not r.url.rstrip("/").endswith(din):
        hub.metric("wrong_page")
        return "missing", None
    r.encoding = "utf-8"
    return "ok", r.text


def work_item(hub, item, pool, delay):
    rows = item["payload"]["companies"]

    def one(row):
        if time.time() < wait_until[0]:
            return row[0], "skip", None
        st, doc = fetch(hub, row[0])
        time.sleep(delay)
        return row[0], st, doc

    res = list(pool.map(one, rows))
    tarb = io.BytesIO(); ok = 0; pages = 0
    with tarfile.open(fileobj=tarb, mode="w") as tf:
        for din, st, doc in res:
            d = parse(doc) if st == "ok" else {"found": False}
            if d["found"]:
                raw = gzip.compress(strip(doc).encode("utf-8"), 6)
                ti = tarfile.TarInfo(f"{din}.html.gz"); ti.size = len(raw)
                tf.addfile(ti, io.BytesIO(raw)); pages += 1
                hub.record(din, d)
                ok += 1
            elif st in ("ok", "missing"):
                hub.record(din, {"din": din, "missing": True})
                ok += 1
    if pages:
        hub.upload_many([(f"people/{item['key']}.tar", tarb.getvalue(), "application/x-tar")])
    bad = [d for d, st, _ in res if st in ("block", "error", "skip")]
    if len(bad) > len(rows) // 5:
        hub.complete([item["key"]], "failed", error=f"{len(bad)} of {len(rows)} pages did not load")
    else:
        hub.complete([item["key"]], "done", fetched=ok)


def main():
    hub = HubClient(PROJECT, job_index=int(os.environ.get("SCRAPE_JOB_INDEX", 0)), total_jobs=int(os.environ.get("SCRAPE_TOTAL_JOBS", 1)))
    try:
        while time.time() < DEADLINE:
            if hub.settings.get("paused"):
                time.sleep(30); continue
            if time.time() < wait_until[0]:
                time.sleep(min(30, wait_until[0] - time.time())); continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                break
            n = max(1, int(hub.settings.get("threads", 2)))
            with ThreadPoolExecutor(n) as pool:
                work_item(hub, items[0], pool, hub.settings.get("delay_ms", 0) / 1000)
        hub.close()
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200]); raise


if __name__ == "__main__":
    sys.exit(main())
