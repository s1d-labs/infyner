"""Pure parsing of one Infyner /people-profile/<slug>/<din> page. parse(html) -> dict. No network.

The public page lists the director's current companies (name, CIN, designation, MCA status, incorporation date, place).
Past companies and appointment dates in the table are sign-in only: not read. The summary text names "director since
<Month YYYY>" for a few companies; those dates are kept as `since`.
"""
import html as H
import re

TAG = re.compile(r"<[^>]+>")
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
TD = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
CO = re.compile(r'class="dp-v1-co-name">\s*<a href="/company/[^"]*/([A-Z0-9-]+)"[^>]*>(.*?)</a>', re.S)
ROLE = re.compile(r'class="dp-v1-co-role">(.*?)</div>', re.S)
SINCE = re.compile(r"([A-Z][\w&.,' -]+?) \((?:director|designated partner|[a-z ]+) since ([A-Z][a-z]+ \d{4})\)")


def txt(s):
    return re.sub(r"\s+", " ", H.unescape(TAG.sub(" ", s or ""))).strip()


def _after(doc, label):
    m = re.search(r">\s*" + re.escape(label) + r"\s*<.*?>\s*([^<\s][^<]{0,80}?)\s*<", doc, re.S)
    return txt(m.group(1)) if m else None


def parse(doc):
    """-> {found, din, name, din_status, location, gender, nationality, n_current, about, companies:[{cin, name,
    designation, status, incorporated, location, since}]}. found=False on a page that names no director."""
    t = re.search(r"<title>(.*?) - DIN (\d{8}) -", doc, re.S)
    if not t:
        return {"found": False}
    about = re.search(r">\s*About\s*<(.*?)Registry details", doc, re.S)
    about = " ".join(txt(x) for x in re.findall(r"<p[^>]*>(.*?)</p>", about.group(1), re.S)) if about else None
    # keys may carry the sentence start ("among the current boards are x"): matched on the name's ending below
    since = {txt(n).lower(): d for n, d in SINCE.findall(about or "")}
    cur = doc[doc.find("Current companies ("):doc.find("<!-- Past companies -->")] if "Current companies (" in doc else ""
    cos, seen = [], set()
    for row in ROW.findall(cur):
        m = CO.search(row)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        tds = [txt(x) for x in TD.findall(row)]
        role = ROLE.search(row)
        name = txt(m.group(2))
        cos.append({"cin": m.group(1), "name": name, "designation": txt(role.group(1)) if role else None,
                    "status": tds[2] if len(tds) > 2 else None, "incorporated": tds[3] if len(tds) > 3 else None,
                    "location": tds[4] if len(tds) > 4 else None,
                    "since": next((d for k, d in since.items() if k == name.lower() or k.endswith(" " + name.lower())), None)})
    names = [c["name"].lower() for c in cos]
    for c in cos:                          # two companies with one name: the summary date cannot be placed
        if names.count(c["name"].lower()) > 1:
            c["since"] = None
    n = re.search(r"Current companies \((\d+)\)", doc)
    return {"found": True, "din": t.group(2), "name": txt(t.group(1)), "din_status": _after(doc, "DIN " + t.group(2)),
            "location": _after(doc, "Location"), "gender": _after(doc, "GENDER"), "nationality": _after(doc, "NATIONALITY"),
            "n_current": int(n.group(1)) if n else len(cos), "about": about, "companies": cos}
