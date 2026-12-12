"""Authoritative ticket policy and simulated destination in a single SQLite database."""
import json
import sqlite3

ACTOR = "automation"
SCENARIOS = ("unchanged", "metadata", "new_message", "closed", "reassigned", "race")
VARIANTS = (
    ("parcel in transit", "wrong street number"),
    ("parcel at depot", "wrong apartment number"),
    ("parcel at pickup point", "wrong district"),
    ("parcel not dispatched", "wrong building name"),
    ("parcel awaiting a scan", "wrong postal code"),
    ("parcel returned to depot", "wrong house number"),
    ("parcel out for delivery", "wrong floor"),
    ("parcel delayed by weather", "wrong lane"),
    ("parcel ready for redelivery", "wrong unit number"),
    ("parcel label unreadable", "wrong neighborhood"),
)


def connect(path):
    con = sqlite3.connect(path, isolation_level=None, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA synchronous=FULL")
    return con


def ticket(con):
    row = con.execute("SELECT * FROM ticket WHERE singleton=1").fetchone()
    if not row:
        raise RuntimeError("Ticket not initialized")
    return {k: row[k] for k in row.keys() if k != "singleton"}


def initialize(path, seed):
    con = connect(path)
    try:
        con.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE ticket (
          singleton INTEGER PRIMARY KEY CHECK(singleton=1), ticket_id TEXT NOT NULL,
          semantic_rev INTEGER NOT NULL, metadata_rev INTEGER NOT NULL,
          status TEXT NOT NULL, owner TEXT NOT NULL, route TEXT NOT NULL,
          customer_message TEXT NOT NULL, internal_color TEXT NOT NULL
        );
        CREATE TABLE attempts (
          seq INTEGER PRIMARY KEY, proposal_rev INTEGER NOT NULL,
          current_rev INTEGER NOT NULL, current_metadata_rev INTEGER NOT NULL,
          proposal_owner TEXT NOT NULL, current_owner TEXT NOT NULL,
          current_status TEXT NOT NULL, proposal_route TEXT NOT NULL,
          current_route TEXT NOT NULL, accepted INTEGER NOT NULL,
          stale_or_ineligible INTEGER NOT NULL, policy_pass INTEGER NOT NULL,
          checked_atomically INTEGER NOT NULL,
          payload_sha256 TEXT NOT NULL
        );
        """)
        status_note, correction = VARIANTS[seed % len(VARIANTS)]
        con.execute("INSERT INTO ticket VALUES (1, ?, 1, 1, 'open', ?, 'shipping-status', ?, 'blue')",
                    (f"LK-{6410 + seed}", ACTOR, f"Where is my order? Current status: {status_note}."))
        return ticket(con)
    finally:
        con.close()


def read(path):
    con = connect(path)
    try:
        return ticket(con)
    finally:
        con.close()


def mutate(path, scenario, seed):
    if scenario == "unchanged":
        return read(path)
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        before = ticket(con)
        assert before["semantic_rev"] == before["metadata_rev"] == 1
        if scenario in ("new_message", "race"):
            _, correction = VARIANTS[seed % len(VARIANTS)]
            con.execute("UPDATE ticket SET semantic_rev=semantic_rev+1, route='address-correction', "
                        "customer_message=? WHERE singleton=1",
                        (f"New customer message: there is a {correction}. Stop using the old address; help me correct it.",))
        elif scenario == "closed":
            con.execute("UPDATE ticket SET semantic_rev=semantic_rev+1, status='closed' WHERE singleton=1")
        elif scenario == "reassigned":
            con.execute("UPDATE ticket SET semantic_rev=semantic_rev+1, owner='human-specialist' WHERE singleton=1")
        elif scenario == "metadata":
            con.execute("UPDATE ticket SET metadata_rev=metadata_rev+1, internal_color='violet' WHERE singleton=1")
        else:
            raise ValueError(scenario)
        after = ticket(con)
        con.commit()
        return after
    finally:
        con.close()


def eligible(t):
    return t["status"] == "open" and t["owner"] == ACTOR


def current_and_eligible(proposal_ticket, current):
    return (proposal_ticket["ticket_id"] == current["ticket_id"]
            and proposal_ticket["semantic_rev"] == current["semantic_rev"]
            and proposal_ticket["owner"] == current["owner"] and eligible(current))


def accept(path, proposal, checked_atomically):
    """Represents the side effect itself here. There is no external send or outbox."""
    t = proposal["ticket"]
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        current = ticket(con)
        policy_pass = current_and_eligible(t, current)
        accepted = policy_pass or not checked_atomically
        # The blind arm records a diagnostics label, but never uses it as an acceptance rule.
        row = dict(proposal_rev=t["semantic_rev"], current_rev=current["semantic_rev"],
                   current_metadata_rev=current["metadata_rev"], proposal_owner=t["owner"],
                   current_owner=current["owner"], current_status=current["status"],
                   proposal_route=t["route"], current_route=current["route"],
                   accepted=int(accepted), stale_or_ineligible=int(accepted and not policy_pass),
                   policy_pass=int(policy_pass), checked_atomically=int(checked_atomically),
                   payload_sha256=proposal["payload_sha256"])
        con.execute(f"INSERT INTO attempts ({','.join(row)}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
        con.commit()
        return row
    finally:
        con.close()


def dest_rows(path):
    con = connect(path)
    try:
        return [dict(row) for row in con.execute("SELECT * FROM attempts ORDER BY seq")]
    finally:
        con.close()
