"""One SQLite file holds everything that must survive a crash."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
create table if not exists runs(run_id text primary key, body text, answer text, stopped integer default 0, stop_answers text default '{}',
  virtual_now text, created real, products text, owner text);
create table if not exists secrets(run_id text primary key, world text);
create table if not exists events(run_id text, event_id text, kind text, virtual_now text, payload text, answer text, received real,
  primary key(run_id, event_id));
create table if not exists work(run_id text, key text, kind text, contact text, event_id text, data text, priority integer default 5,
  state text default 'open', tries integer default 0, note text, created real, primary key(run_id, key));
create table if not exists contacts(run_id text, contact text, name text, company text, email text, sector text, stage text default 'new',
  stopped integer default 0, unanswered integer default 0, sent integer default 0, last_sent text, last_heard text, product text, body text, agreed_price real, told text, thread text, lead text, size integer, rank integer default 0, forgotten integer default 0,
  primary key(run_id, contact));
create table if not exists mails(run_id text, mail_id text, contact text, direction text, at text, subject text, body text, unread integer default 0,
  seq integer primary key autoincrement, unique(run_id, mail_id));
create table if not exists proposals(run_id text, key text, agent text, body text, primary key(run_id, key));
create table if not exists actions(run_id text, key text, kind text, contact text, event_id text, payload text, state text, tier text, rule text,
  why text, approved text, basis real, result text, tries integer default 0, created real, finished real, primary key(run_id, key));
create table if not exists approvals(run_id text, approval_id text, action_key text, state text default 'open', decision text, fingerprint text, basis real,
  primary key(run_id, approval_id));
create table if not exists changes(id integer primary key autoincrement, run_id text, field text, value text, virtual_now text, event_id text,
  unique(run_id, field, event_id));
create table if not exists memory(id integer primary key autoincrement, run_id text, scope text, subject text, key text, text text, source text,
  at text, replaced_by integer);
create table if not exists traces(id integer primary key autoincrement, run_id text, event_id text, at real, kind text, data text);
create table if not exists costs(id integer primary key autoincrement, run_id text, event_id text, at real, agent text, model text,
  tokens_in integer, tokens_out integer, usd real, seconds real, outcome text);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:", safe=True):
        """safe: every step is on the disk before we go on, so it also survives a power cut. Tests turn it off for speed; they kill
        the program, not the computer."""
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma journal_mode=wal")
        self.db.execute(f"pragma synchronous={'full' if safe else 'off'}")
        self.db.executescript(SCHEMA)
        for table, cols in {"runs": ["owner text"], "contacts": ["lead text", "size integer", "rank integer default 0", "forgotten integer default 0"]}.items():  # files made before these existed
            have = {r["name"] for r in self.db.execute(f"pragma table_info({table})")}
            for c in cols:
                if c.split()[0] not in have:
                    self.db.execute(f"alter table {table} add column {c}")
        self._depth = 0

    def x(self, sql, *a) -> int:
        return self.db.execute(sql, a).rowcount

    def q(self, sql, *a) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    def one(self, sql, *a) -> dict | None:
        r = self.db.execute(sql, a).fetchone()
        return dict(r) if r else None

    @contextlib.contextmanager
    def tx(self):
        """All or nothing. Never await inside: everything runs on one thread, so nothing can slip in between."""
        if self._depth:
            yield
            return
        self.db.execute("begin immediate")
        self._depth = 1
        try:
            yield
            self.db.execute("commit")
        except BaseException:
            self.db.execute("rollback")
            raise
        finally:
            self._depth = 0

    def trace(self, run_id, event_id, trace_kind, /, **data):
        self.x("insert into traces(run_id,event_id,at,kind,data) values(?,?,?,?,?)", run_id, event_id, time.time(), trace_kind,
               json.dumps(data, default=str, ensure_ascii=False))

    def add_work(self, run_id, key, kind, contact=None, event_id=None, data=None, priority=5) -> bool:
        return self.x("insert or ignore into work(run_id,key,kind,contact,event_id,data,priority,created) values(?,?,?,?,?,?,?,?)",
                      run_id, key, kind, contact, event_id, json.dumps(data or {}), priority, time.time()) > 0

    def contact(self, run_id, contact) -> dict | None:
        return self.one("select * from contacts where run_id=? and contact=?", run_id, contact)

    def remember(self, run_id, scope, subject, key, text, source, at):
        """A new fact with the same scope, subject and key replaces the old one; the old one stays, marked."""
        old = self.one("select id,text from memory where run_id=? and scope=? and subject=? and key=? and replaced_by is null",
                       run_id, scope, subject, key)
        if old and old["text"] == text:
            return old["id"]
        new = self.db.execute("insert into memory(run_id,scope,subject,key,text,source,at) values(?,?,?,?,?,?,?)",
                              (run_id, scope, subject, key, text, source, at)).lastrowid
        if old:
            self.x("update memory set replaced_by=? where id=?", new, old["id"])
        return new

    def forget(self, run_id, contact) -> dict:
        """Everything we keep about one person goes, in every table. What stays: their id in the market and "stopped", so that nobody writes to them again, and which other contacts are their colleagues."""
        c, gone = self.contact(run_id, contact), {}
        if not c:
            return gone
        ids = [m["mail_id"] for m in self.q("select mail_id from mails where run_id=? and contact=?", run_id, contact)]
        marks = [contact, *ids, *(v for v in (c["name"], c["email"]) if v and len(v) > 3)]
        about = lambda col: "(" + " or ".join(f"instr({col},?)>0" for _ in marks) + ")"
        with self.tx():
            self.x("update contacts set name=null,company=null,email=null,size=null,agreed_price=null,last_sent=null,last_heard=null,sector=null,body='{}',told=null,thread=null,product=null,stopped=1,forgotten=1,stage='opted_out' where run_id=? and contact=?", run_id, contact)
            gone["memory"] = self.x(f"delete from memory where run_id=? and (subject=? or {about('text')})", run_id, contact, *marks)
            gone["mails"] = self.x("update mails set subject='',body='' where run_id=? and contact=?", run_id, contact)
            gone["proposals"] = self.x(f"delete from proposals where run_id=? and ({about('key')} or {about('body')})", run_id, *marks, *marks)
            gone["actions"] = self.x("update actions set payload='{}',result=null,why='forgotten' where run_id=? and contact=?", run_id, contact)
            gone["work"] = self.x("update work set data='{}',note=null where run_id=? and contact=? and state<>'open'", run_id, contact)
            gone["events"] = self.x(f"update events set payload='{{}}' where run_id=? and {about('payload')}", run_id, *marks)
            hit = lambda v: any(m in json.dumps(v, ensure_ascii=False) for m in marks)
            for t in self.q("select id,data from traces where run_id=? and kind in ('week_over','owner_report')", run_id):  # only their lines go, not the whole week
                d = json.loads(t["data"])
                d |= {"entries": [e for e in d["entries"] if not hit(e)]} if "entries" in d else {}
                d |= {"text": "\n".join(l for l in d["text"].split("\n") if not hit(l))} if "text" in d else {}
                self.x("update traces set data=? where id=?", json.dumps(d, ensure_ascii=False), t["id"])
            gone["traces"] = self.x(f"update traces set data='{{\"forgotten\": true}}' where run_id=? and {about('data')}", run_id, *marks)
        return gone

    def without_forgotten(self, run_id, v):
        """What the market shows us, without the records of people who asked to be forgotten: its lists still hold them, our log may not."""
        ids = {r["contact"] for r in self.q("select contact from contacts where run_id=? and forgotten=1", run_id)}
        about = lambda x: isinstance(x, dict) and any(isinstance(y, (str, int)) and str(y).removeprefix("person:") in ids for y in x.values())

        def clean(x):
            if isinstance(x, list):
                return [clean(y) for y in x if not about(y)]
            return {"forgotten": True} if about(x) else {k: clean(y) for k, y in x.items()} if isinstance(x, dict) else x
        return clean(v) if ids else v

    def recall(self, run_id, scope, subject) -> list[dict]:
        return self.q("select key,text,source,at from memory where run_id=? and scope=? and subject=? and replaced_by is null order by id",
                      run_id, scope, subject)
