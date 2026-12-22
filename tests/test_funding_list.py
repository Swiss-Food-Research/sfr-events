"""Sale of the funding list: the order check, Payrexx messages, access rules and the page."""
import hashlib
import hmac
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


def node(script: str):
    exe = shutil.which("node")
    if not exe or int(subprocess.check_output([exe, "-p", "process.versions.node.split('.')[0]"])) < 22:
        pytest.skip("needs Node 22 or newer")
    r = subprocess.run([exe, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e",
                        f'import * as m from "{(FN / "order.ts").as_uri()}";{script}'], capture_output=True, text=True)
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


def test_signature():
    body = '{"transaction":{"status":"confirmed"}}'
    sig = hmac.new(b"key", body.encode(), hashlib.sha256).hexdigest()
    out = node(f"""const raw = new TextEncoder().encode({json.dumps(body)});
      console.log(JSON.stringify([await m.signatureValid(raw, "{sig}", "key"), await m.signatureValid(raw, "{sig}", "other"),
        await m.signatureValid(raw, "", "key"), await m.signatureValid(raw, "{sig}", ""),
        await m.signatureValid(new TextEncoder().encode("{{}}"), "{sig}", "key")]))""")
    assert out == [True, False, False, False, False]


def test_payment_messages():
    ref = "FL-ABC234"
    t = {"status": "confirmed", "mode": "LIVE", "amount": 9000, "uuid": "abc", "referenceId": ref, "invoice": {"currency": "CHF"}}
    cases = [t, {**t, "mode": "TEST"}, {**t, "status": "waiting"}, {**t, "invoice": {"currency": "EUR"}}, {**t, "referenceId": "x"},
             {**t, "status": "refunded"}, {**t, "status": "chargeback"}, {**t, "status": "partially-refunded"},
             {**t, "referenceId": None, "invoice": {"currency": "CHF", "referenceId": ref}}]
    out = node(f"""console.log(JSON.stringify([...{json.dumps(cases)}.map((t) => m.readPayment({{ transaction: t }}, false).action),
      m.readPayment({{ transaction: {json.dumps(cases[1])} }}, true).action, m.readPayment(null, false).action]))""")
    assert out == ["confirm", "ignore", "ignore", "ignore", "ignore", "revoke", "revoke", "ignore", "confirm", "confirm", "ignore"]


def test_amounts():
    assert node('console.log(JSON.stringify([m.chf(9000), m.chf(4950), m.vatIncluded(9000, 8.1)]))') == ["CHF 90", "CHF 49.50", 674]


def test_popup_only_when_published(tmp_path, monkeypatch):
    from datetime import date

    def pages(name):
        build.build(tmp_path / name, [], date(2026, 12, 22))
        return [(tmp_path / name / p / "index.html").read_text() for p in ("knowledge", "stats", "privacy")]
    knowledge, stats, privacy = pages("a")
    assert "unlock.js" not in knowledge and 'id="fl"' not in knowledge
    assert "orders.js" not in stats and "Payrexx" not in privacy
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
    cur.execute("select funding.confirm_payment(%s, 9000, 't')", (ref,))       # Payrexx repeats its messages
    assert one(cur, until, p) == first
    assert cur.execute("select transaction_id, changed_by from funding.purchase where id = %s", (p,)).fetchone() == ("t", "payrexx")
    cur.execute("select funding.revoke_payment(%s)", (ref,))
    assert one(cur, has) is False
