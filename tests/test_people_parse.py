import gzip, pathlib
from people_parse import parse

P = pathlib.Path(__file__).parent / "pages"


def page(name):
    return gzip.open(P / name, "rt", encoding="utf-8").read()


def test_people_page():
    r = parse(page("people-02005761.html.gz"))
    assert (r["din"], r["name"], r["din_status"], r["n_current"]) == ("02005761", "Shabnam Sharma", "Approved", 6)
    assert len(r["companies"]) == 6
    c = {x["cin"]: x for x in r["companies"]}
    assert c["AAX-2702"]["designation"] == "Designated Partner" and c["AAX-2702"]["status"] == "Active"
    assert c["U01122DL1994PTC061604"]["since"] == "December 1998"


def test_missing_page():
    assert parse(page("people-missing.html.gz")) == {"found": False}
