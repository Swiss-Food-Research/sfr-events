"""Sale of the funding list: the order check, the TWINT connection, access rules and the pop-up."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from web import build

ROOT = Path(__file__).parents[1]
FN = ROOT / "supabase" / "functions" / "funding-list"


def node(script: str, module: str = "order"):
    exe = shutil.which("node")
    if not exe or int(subprocess.check_output([exe, "-p", "process.versions.node.split('.')[0]"])) < 22:
        pytest.skip("needs Node 22 or newer")
    r = subprocess.run([exe, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e",
                        f'import * as m from "{(FN / (module + ".ts")).as_uri()}";{script}'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_order_check():
    good = {"name": " Anna ", "company": "Startup AG", "terms": True}
    cases = [good, {**good, "terms": "yes"}, {**good, "company": ""}, {**good, "name": None}]
    out = node(f"console.log(JSON.stringify({json.dumps(cases)}.map(m.readOrder)))")
    assert out == [{"name": "Anna", "company": "Startup AG"}, "terms", "company", "name"]


def test_order_numbers():
    refs = node("console.log(JSON.stringify(Array.from({ length: 500 }, m.newReference)))")
    assert len(set(refs)) == 500 and all(re.fullmatch(r"FL-[2-9A-HJKMNP-Z]{6}", r) for r in refs)


STORE = "11111111-2222-3333-4444-555555555555"
ORDER = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def answer(kind, status, reason, amount="90.00", currency="CHF"):
    """An answer in the form of the samples in TWINT's kit (nested Status elements, varying prefixes)."""
    return f"""<e:Envelope xmlns:e="x"><e:Header><v8:ResponseHeaderElement><v8:MessageId>1</v8:MessageId></v8:ResponseHeaderElement></e:Header>
<e:Body><v81:{kind}ResponseElement><v81:Order type="PAYMENT_IMMEDIATE" confirmationNeeded="true"><v81:PostingType>GOODS</v81:PostingType>
<v81:RequestedAmount>
 <v82:Amount>{amount}</v82:Amount><v82:Currency>{currency}</v82:Currency></v81:RequestedAmount>
<v81:MerchantTransactionReference>FL-ABC234</v81:MerchantTransactionReference><v81:Uuid>{ORDER}</v81:Uuid>
<v81:Status>\r\n <v81:Status code="1">{status}</v81:Status><v81:Reason code="2">{reason}</v81:Reason></v81:Status>
<v81:PaymentAmount><v81:Amount><v82:Amount>1</v82:Amount></v81:Amount></v81:PaymentAmount></v81:Order></v81:{kind}ResponseElement></e:Body></e:Envelope>"""


def test_payment_states():
    cases = [("IN_PROGRESS", "ORDER_RECEIVED"), ("IN_PROGRESS", "ORDER_CONFIRMATION_PENDING"), ("SUCCESS", "ORDER_OK"),
             ("FAILURE", "CLIENT_TIMEOUT")]
    bodies = [answer("MonitorOrder", *c) for c in cases] + [answer("MonitorOrder", "SUCCESS", "ORDER_OK", "90", "EUR")]
    out = node(f"console.log(JSON.stringify({json.dumps(bodies)}.map(m.readPayment)))", "twint")
    assert [o["state"] for o in out] == ["open", "approved", "paid", "failed", "paid"]
    assert out[0] == {"state": "open", "uuid": ORDER, "reference": "FL-ABC234", "rappen": 9000, "reason": "ORDER_RECEIVED"}
    assert out[4]["rappen"] is None                                           # another currency never matches a price
    assert node(f"""let e = 0; for (const b of ["", {json.dumps(answer("MonitorOrder", "NEW", "X"))}])
      try {{ m.readPayment(b) }} catch {{ e++ }} console.log(e)""", "twint") == 2


def test_payment_calls():
    start = (f"<StartOrderResponseElement><OrderUuid>{ORDER}</OrderUuid><Token>12345</Token>%s</StartOrderResponseElement>")
    qr, page = start % "<QRCode>data:image/png;base64,iVBOR=</QRCode>", start % "<TwintURL>https://pay.twint.ch/p?a=1&amp;b=2</TwintURL>"
    evil = start % "<TwintURL>https://twint.ch.example.org/</TwintURL>"
    out = node(f"""const sent = []; let next;
      const t = new m.Twint("{STORE}", async (action, body) => {{ sent.push([action, body]);
        return {{ status: 200, body: action === "EnrollCashRegister" ? "<EnrollCashRegisterResponseElement/>" : next }} }});
      next = {json.dumps(qr)}; const a = await t.start("FL-ABC234", 9000, false);
      next = {json.dumps(page)}; const b = await t.start("FL-ABC234", 4950, true);
      next = {json.dumps(evil)}; const c = await t.start("FL-ABC234", 9000, true).catch(() => "refused");
      next = {json.dumps(answer("ConfirmOrder", "SUCCESS", "ORDER_OK"))}; const d = await t.confirm("{ORDER}", 9000);
      next = "<Fault><faultstring>no</faultstring></Fault>"; const e = await t.monitor("{ORDER}").catch((x) => x.message);
      console.log(JSON.stringify({{ sent, a, b, c, d, e }}))""", "twint")
    assert [s[0] for s in out["sent"]] == ["EnrollCashRegister", "StartOrder", "StartOrder", "StartOrder", "ConfirmOrder", "MonitorOrder"]
    first, second = out["sent"][1][1], out["sent"][2][1]
    assert 'confirmationNeeded="true"' in first and "<b:Amount>90.00</b:Amount>" in first and "QRCodeRendering" in first
    assert "PAYMENT_PAGE" in second and "<b:Amount>49.50</b:Amount>" in second
    assert out["a"]["qr"].startswith("data:image/png;base64,") and out["a"]["code"] == "12345"
    assert out["b"]["link"] == "https://pay.twint.ch/p?a=1&b=2" and out["c"] == "refused"
    assert out["d"]["state"] == "paid" and out["e"] == "twint MonitorOrder 200 no"


def test_http_answers():
    ok = "HTTP/1.1 200 OK\r\n"
    cases = [ok + "Content-Length: 5\r\n\r\nZüri", ok + "Content-Length: 9\r\n\r\nZüri",
             ok + "Transfer-Encoding: chunked\r\n\r\n3\r\nZü\r\n2\r\nri\r\n0\r\n\r\n", ok + "\r\nabc"]
    out = node(f"""console.log(JSON.stringify({json.dumps(cases)}.map((c) => [false, true].map((end) =>
      m.readHttp(new TextEncoder().encode(c), end)))))""", "twint")
    assert out[0] == [{"status": 200, "body": "Züri"}] * 2 and out[1] == [None, None]
    assert out[2] == out[0]
    assert out[3] == [None, {"status": 200, "body": "abc"}]


def test_amounts():
    assert node('console.log(JSON.stringify([m.chf(9000), m.chf(4950), m.vatIncluded(9000, 8.1)]))') == ["CHF 90", "CHF 49.50", 674]


def test_popup_only_when_published(tmp_path, monkeypatch):
    from datetime import date

    def pages(name):
        build.build(tmp_path / name, [], date(2026, 12, 22))
        return [(tmp_path / name / p / "index.html").read_text() for p in ("knowledge", "stats", "privacy")]
    knowledge, stats, privacy = pages("a")
    assert "unlock.js" not in knowledge and 'id="fl"' not in knowledge
    assert "orders.js" not in stats and "TWINT" not in privacy
    monkeypatch.setattr(build, "funding_list_published", lambda: True)
    knowledge, stats, privacy = pages("b")
    assert knowledge.index("knowledge/unlock.js") < knowledge.index("knowledge/app.js")
    assert 'id="fl"' in knowledge and "CHF 90" not in knowledge          # the price comes from the function
    assert "orders.js" in stats and 'id="funding-list"' in privacy


# ------------------------------------------------------------------ database (see test_sync_db.py)

DB = os.environ.get("TEST_DB_URL")


@pytest.fixture(scope="module")
def cur():
    if not DB:
        pytest.skip("TEST_DB_URL not set")
    import psycopg

    from tests.test_sync_db import STUB
    name = "sfrfunding"
    with psycopg.connect(DB.replace("dbname=sfrtest", "dbname=postgres"), autocommit=True) as admin:
        admin.execute(f"drop database if exists {name}")
        admin.execute(f"create database {name}")
    with psycopg.connect(DB.replace("dbname=sfrtest", f"dbname={name}"), autocommit=True) as c:
        c.execute(STUB)
        for f in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
            c.execute(f.read_text())
        yield c


def buy(c, email, months=12):
    return c.execute("insert into funding.purchase (reference, email, name, company, amount_rappen, vat_percent, months) "
                     "values (gen_random_uuid(), %s, 'A', 'B', 9000, 8.1, %s) returning id", (email, months)).fetchone()[0]


def one(c, sql, *p):
    return c.execute(sql, p).fetchone()[0]


def test_sales_start_switched_off(cur):
    assert one(cur, "select enabled from funding.offer") is False


def test_payment_opens_access_once(cur):
    p = buy(cur, "anna@startup.ch")
    gate = "select public.events_before_user_created(jsonb_build_object('user', jsonb_build_object('email', %s::text))) ? 'error'"
    assert one(cur, gate, "anna@startup.ch") is True                                  # not paid yet
    assert cur.execute("select * from funding.confirm(%s, 'anna@startup.ch')", (p,)).fetchall() == []   # not staff
    assert one(cur, "select funding.has_access('anna@startup.ch')") is False
    assert len(cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall()) == 1
    assert cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall() == []  # clicked twice
    assert one(cur, "select funding.has_access('Anna@Startup.ch')") is True
    assert one(cur, gate, "anna@startup.ch") is False
    # buying the list opens nothing else
    assert one(cur, "select knowledge.can_read('anna@startup.ch')") is False
    # a second purchase starts when the first ends
    q = buy(cur, "anna@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (q,))
    assert one(cur, "select (select access_from from funding.purchase where id = %s) = "
                    "(select access_until from funding.purchase where id = %s)", q, p) is True


def test_refund_and_expiry_close_access(cur):
    p = buy(cur, "bert@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    cur.execute("select funding.revoke(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    assert one(cur, "select funding.has_access('bert@startup.ch')") is False
    assert cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,)).fetchall() == []   # stays closed after a refund
    p = buy(cur, "cleo@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (p,))
    cur.execute("update funding.purchase set access_until = now() - interval '1 minute' where id = %s", (p,))
    assert one(cur, "select funding.has_access('cleo@startup.ch')") is False


def test_only_unpaid_orders_are_purged(cur):
    old, paid = buy(cur, "dora@startup.ch"), buy(cur, "emil@startup.ch")
    cur.execute("select * from funding.confirm(%s, 'staff.test@swissfoodresearch.ch')", (paid,))
    cur.execute("update funding.purchase set created_at = now() - interval '31 days' where id in (%s, %s)", (old, paid))
    cur.execute("select events.purge_old_usage()")
    assert [r[0] for r in cur.execute("select id from funding.purchase where id in (%s, %s)", (old, paid))] == [paid]


def test_anyone_may_sign_up_only_while_the_sale_is_on(cur):
    may = "select events.may_sign_up('new@startup.ch')"
    assert one(cur, may) is False
    cur.execute("update funding.offer set enabled = true")
    assert one(cur, may) is True and one(cur, "select knowledge.can_read('new@startup.ch')") is False
    cur.execute("update funding.offer set enabled = false")
    assert one(cur, may) is False


def test_visitors_cannot_read_purchases(cur):
    for role in ("anon", "authenticated"):
        assert one(cur, "select has_schema_privilege(%s, 'funding', 'usage')", role) is False
        assert one(cur, "select has_function_privilege(%s, 'funding.confirm(uuid, text)', 'execute')", role) is False


def test_reported_payment(cur):
    p = buy(cur, "fritz@startup.ch")
    ref = one(cur, "select reference from funding.purchase where id = %s", p)
    has = "select funding.has_access('fritz@startup.ch')"
    until = "select access_until from funding.purchase where id = %s"
    cur.execute("select funding.confirm_payment(%s, 100, 't')", (ref,))        # wrong amount
    assert one(cur, has) is False
    cur.execute("select funding.confirm_payment(%s, 9000, 't')", (ref,))
    first = one(cur, until, p)
    assert one(cur, has) is True and first is not None
    cur.execute("select funding.confirm_payment(%s, 9000, 't')", (ref,))       # asked twice
    assert one(cur, until, p) == first
    assert cur.execute("select transaction_id, changed_by from funding.purchase where id = %s", (p,)).fetchone() == ("t", "twint")


def test_start_up_members_with_a_low_fee_buy_too(cur):
    """Only while the sale is on, never staff, and never when another member shares the domain."""
    members = [(901, "low-fee.ch", True), (902, "paying.ch", False), (903, "unknown.ch", None),
               (904, "shared.ch", True), (905, "shared.ch", False)]
    for i, domain, free in members:
        cur.execute("insert into public.crm_members (domain, status, item_id, name) values (%s, 'active', %s, 'X')", (domain, i))
        cur.execute("insert into events.member_item (item_id, name, low_fee_startup) values (%s, 'X', %s)", (i, free))
    cur.execute("insert into public.crm_members (domain, status, item_id, name) values ('not-copied.ch', 'active', 906, 'X')")

    def reads(domain):
        return one(cur, "select funding.may_read(%s)", f"A@{domain}")
    free, others = "low-fee.ch", ["paying.ch", "unknown.ch", "shared.ch", "not-copied.ch"]
    assert all(map(reads, [free, *others]))                                  # the sale is off: nothing changes
    cur.execute("update funding.offer set enabled = true")
    assert not reads(free) and all(map(reads, others)) and not reads("stranger.ch")
    assert one(cur, "select knowledge.can_read(%s)", f"a@{free}")            # topics, search and gaps stay open
    cur.execute("select * from funding.open_access(%s, 'twint')", (buy(cur, f"a@{free}"),))
    assert reads(free) and not one(cur, "select funding.may_read(%s)", f"b@{free}")


def test_fee_mark_from_monday():
    from sync.members import parse

    def low(fee, size="Start-up", contract="Start-up"):
        cols = {"mitgliedsbeitrag__1": fee, "companysize__1": size, "contractformat__1": contract}
        row = parse({"id": "1", "name": "X", "column_values": [{"id": k, "text": v} for k, v in cols.items()]})
        assert not {"fee", "contract"} & set(row)                            # only the yes or no is kept
        return row["low_fee_startup"]
    assert low("0") and low("150") and low("150.0", contract="Association") and low("150", size="Research")
    assert not any([low("151"), low("200"), low(""), low(None), low("n/a"), low("150", "SME", "Wirt: 0.5Mio"),
                    low("0", "Organization", "gegenseitige Mitgliedschaft")])
