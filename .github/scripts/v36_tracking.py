"""V36.1 persistent tracking. Does not qualify stocks or query providers."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import re

VERSION = "V36.1-TRACKING-1"
WINDOW = timedelta(days=90)
LIMIT = 10000

WATCH = {"MRNO", "COOT", "CETX", "VRAX", "VWAV"}

MATCHES = {
    "LATEST_AVAILABLE_PROVIDER_MATCH_REVIEW",
    "LATEST_AVAILABLE_PROVIDER_MATCH_CTB_MISSING_REVIEW",
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def utc(value):
    t = datetime.fromisoformat(value)
    require(t.tzinfo is not None, "Timestamp needs timezone")
    return t.astimezone(timezone.utc)


def low(n):
    return type(n) is int and 0 <= n <= LIMIT


def valid(c, f):
    return (
        isinstance(c, str) and isinstance(f, str)
        and bool(re.fullmatch(r"[1-9][0-9]*", c))
        and bool(re.fullmatch(r"BBG[A-Z0-9]{9}", f))
    )


def key(r):
    return (
        r["symbol"],
        r.get("conid") or None,
        r.get("figi") or None,
    )


def build_watch(
    usd, aliases, recovery, snapshot, low_rows, market_rows,
    previous, previous35, meta, now
):
    now = utc(now.isoformat())
    retrieved = utc(meta["ibkr_retrieved_utc"])

    require(
        retrieved <= now,
        "Future source retrieval"
    )

    fresh = (
        meta.get("source_dates_ok") is True
        and now - retrieved <= timedelta(hours=24)
    )

    stamp = meta["ibkr_snapshot"]
    digest = meta["ibkr_sha256"]

    require(
        bool(re.fullmatch(r"[0-9a-f]{64}", digest)),
        "Invalid source hash"
    )

    seeds = {}
    anchors = defaultdict(set)

    def anchor(k):
        if valid(k[1], k[2]):
            anchors[k[:2]].add(k[2])

    def add(k, at, available, reasons, source, historical=None):

        at = utc(at) if isinstance(at, str) else at

        require(
            at <= now,
            "Future tracking observation"
        )

        if now - at > WINDOW:
            return

        require(
            low(available),
            "Tracking seed must be within limit"
        )

        require(
            isinstance(k[0], str) and k[0],
            "Missing symbol"
        )

        anchor(k)

        entry = dict(
            symbol=k[0],
            conid=k[1],
            figi=k[2],
            previous_available=available,
            observation_utc=at.isoformat(),
            source_snapshot=source,
            reasons=sorted(set(reasons)),
            market_review=(historical or {}).get("market_review"),
        )

        old = seeds.get(k)

        if old:

            entry["reasons"] = sorted(
                set(entry["reasons"] + old["reasons"])
            )

            if (
                utc(old["observation_utc"]) >= at
                or (
                    source is not None
                    and old["source_snapshot"] == source
                )
            ):

                old["reasons"] = entry["reasons"]
                return

        seeds[k] = entry

    # Keep last observed low values, not the date of a missing observation.

    if previous:

        state = previous.get("tracking_state")

        if state is not None:

            require(
                state["version"] == VERSION,
                "Invalid tracking state version"
            )

            require(
                isinstance(state["entries"], list),
                "Invalid tracking state"
            )

            require(
                len({key(r) for r in state["entries"]})
                == len(state["entries"]),
                "Duplicate tracking identity"
            )

            require(
                stamp >= state["source_snapshot"],
                "Source moved backwards"
            )

            require(
                stamp != state["source_snapshot"]
                or digest == state["source_sha256"],
                "Conflicting source snapshot"
            )

            if digest == state["source_sha256"]:

                retrieved = min(
                    retrieved,
                    utc(state["source_observation_utc"])
                )

            for r in state["entries"]:

                add(
                    key(r),
                    r["observation_utc"],
                    r["previous_available"],
                    r["reasons"],
                    r["source_snapshot"],
                    r
                )

        elif previous["summary"].get("tracking_version") is not None:

            raise ValueError("Previous tracking state missing")

    # Seed historical candidate and market observations with their original times.

    bootstrap_previous = (
        previous
        if previous and previous.get("tracking_state") is None
        else None
    )

    for report, label in [
        (previous35, "V35_MATCH"),
        (bootstrap_previous, "V36_MATCH")
    ]:

        if not report:
            continue

        s = report["summary"]

        if not (
            s.get("source_dates_ok") is True
            and s.get("source_dates_ok_at_report") is True
        ):

            continue

        for r in report["market_rows"]:

            if r["status"] in MATCHES:

                a = r["source"]

                if (
                    a.get("currency") == "USD"
                    and low(a["available"])
                ):

                    add(
                        key(a),
                        s["ibkr_retrieved_utc"],
                        a["available"],
                        [label],
                        s["ibkr_snapshot"]
                    )

    for r in recovery["rows"]:

        if low(r.get("previous_available")):

            add(
                key(r),
                r["observation_utc"],
                r["previous_available"],
                ["RECOVERY_" + r["status"]],
                r.get("origin"),
                r
            )

    # A memory event without FIGI can use an independently anchored identity.

    memory_ids = defaultdict(set)

    for r in snapshot["rows"]:

        if (
            r["currency"] == "USD"
            and valid(r["conid"], r["figi"])
        ):

            memory_ids[
                (r["symbol"], r["conid"])
            ].add(r["figi"])

    for e in recovery["memory_events"]:

        if e["currency"] != "USD" or e["status"] not in (
            "SHORT_DROP",
            "EXPLICIT_ZERO",
            "DISAPPEARED"
        ):

            continue

        # Only a confirmed current low observation renews retention.
        # A disappearance is already retained through historical observations.

        n = e.get("current_available")

        if not low(n):
            continue

        k = (
            e["symbol"],
            e["conid"]
        )

        fs = set(anchors[k])

        if e.get("source_snapshot") == snapshot["snapshot"]:

            fs.update(memory_ids[k])

        f = next(iter(fs)) if len(fs) == 1 else None

        add(
            (*k, f),
            e["detected_utc"],
            n,
            ["MEMORY_" + e["status"]],
            e.get("source_snapshot")
        )

    # Every current eligible low-share row can be rechecked later.

    if fresh:

        for r in low_rows:

            if (
                r["status"] == "PENDING_MARKET_SCAN"
                and low(r["available"])
            ):

                add(
                    key(r),
                    retrieved,
                    r["available"],
                    ["CURRENT_ELIGIBLE_LOW"],
                    stamp
                )

    symbols = defaultdict(list)
    conids = defaultdict(list)
    figis = defaultdict(list)

    for r in usd:

        require(
            r["currency"] == "USD",
            "Unexpected currency"
        )

        n = r["available"]

        require(
            n is None or (
                type(n) is int and n >= 0
            ),
            "Invalid availability"
        )

        symbols[r["symbol"]].append(r)

        if r["conid"]:
            conids[r["conid"]].append(r)

        if r["figi"]:
            figis[r["figi"]].append(r)

    market_by_row = {
        r["source"]["row_id"]: r["status"]
        for r in market_rows
    }

    ledger_by_row = {
        r["row_id"]: r["status"]
        for r in low_rows
    }

    targets = dict(seeds)

    for symbol in WATCH:

        if not any(k[0] == symbol for k in targets):

            targets[(symbol, None, None)] = None

    out = []

    for k, historical in sorted(
        targets.items(),
        key=lambda x: tuple(str(v) for v in x[0])
    ):

        sym, c, f = k

        hits = symbols[sym]

        collisions = (
            conids.get(c, [])
            + figis.get(f, [])
        )

        a = hits[0] if len(hits) == 1 else None

        if (
            historical is not None or c or f
        ) and not valid(c, f):

            a = None
            status = "IDENTITY_REVIEW"

        elif not hits and not collisions:

            a = None

            status = (
                "AVAILABILITY_UNKNOWN"
                if not fresh else
                "ABSENT_NOT_ZERO"
                if valid(c, f) else
                "NOT_IN_SOURCE"
            )

        elif (
            not a
            or not valid(a["conid"], a["figi"])
            or len(conids[a["conid"]]) != 1
            or len(figis[a["figi"]]) != 1
            or ((c or f) and key(a) != k)
        ):

            a = None
            status = "IDENTITY_REVIEW"

        elif not fresh or a["available"] is None:

            status = "AVAILABILITY_UNKNOWN"

        elif a["available"] == 0:

            status = "EXPLICIT_ZERO"

        elif low(a["available"]):

            status = "LOW_AVAILABLE"

        else:

            status = "ABOVE_LIMIT"

        n = a["available"] if a and fresh else None

        listings = aliases.get(sym, [])

        listing = (

            listings[0]

            if len(listings) == 1

            and listings[0]["eligible"]

            and listings[0]["symbol"] == sym

            else {}

        )

        rowid = a["row_id"] if a else None

        out.append(dict(

            symbol=sym,

            status=status,

            available=n,

            ctb_pct=a["ctb_pct"] if a and fresh else None,

            current_identity=a if fresh else None,

            history=historical,

            market_status=(
                market_by_row.get(rowid)
                or ledger_by_row.get(rowid)
            ),

            listing_exchange=listing.get("exchange"),

            historical_market_only=None,

            tracking_identity=dict(
                symbol=sym,
                conid=c,
                figi=f
            ),

            source_dates_ok=fresh,

        ))

        # Renew retention only for an exact, fresh low observation.

        if (
            a
            and fresh
            and low(n)
            and (
                historical is not None
                or sym in WATCH
            )
        ):

            add(
                key(a),
                retrieved,
                n,
                ["OBSERVED_LOW"],
                stamp,
                historical
            )

    require(
        len(out) == len(targets),
        "Tracking coverage mismatch"
    )

    for r in out:

        if r["status"] in (
            "ABSENT_NOT_ZERO",
            "NOT_IN_SOURCE",
            "IDENTITY_REVIEW",
            "AVAILABILITY_UNKNOWN"
        ):

            require(
                r["available"] is None,
                "Unknown must remain null"
            )

        elif r["status"] == "EXPLICIT_ZERO":

            require(
                r["available"] == 0,
                "Invalid explicit zero"
            )

    state = dict(

        version=VERSION,

        source_snapshot=stamp,

        source_sha256=digest,

        source_observation_utc=retrieved.isoformat(),

        entries=[

            seeds[k]

            for k in sorted(
                seeds,
                key=lambda k: tuple(str(v) for v in k)
            )

        ],

    )

    return out, state


def self_test():

    t = datetime(
        2026,
        12,
        29,
        tzinfo=timezone.utc
    )

    k = dict(
        symbol="TEST",
        conid="123",
        figi="BBG000000001"
    )

    a = dict(
        k,
        currency="USD",
        row_id=1,
        available=100,
        ctb_pct=24.49
    )

    h = dict(
        k,
        previous_available=8000,
        observation_utc=(
            t - timedelta(days=1)
        ).isoformat(),
        status="ABSENT_NOT_ZERO",
        origin="test"
    )

    rec = dict(
        rows=[h],
        memory_events=[]
    )

    snap = dict(
        snapshot="2026.12.28|00:00:00",
        rows=[a]
    )

    m = dict(
        ibkr_snapshot="2026.12.29|00:00:00",
        ibkr_sha256="a" * 64,
        ibkr_retrieved_utc=t.isoformat(),
        source_dates_ok=True
    )

    def run(
        rows,
        prior=None,
        recovery=rec,
        meta=m,
        at=t
    ):

        w, s = build_watch(
            rows,
            {},
            recovery,
            snap,
            [],
            [],
            prior,
            None,
            meta,
            at
        )

        return [
            r for r in w
            if r["symbol"] == "TEST"
        ], s

    cases = [

        (
            [],
            "ABSENT_NOT_ZERO",
            None
        ),

        (
            [dict(a, available=0)],
            "EXPLICIT_ZERO",
            0
        ),

        (
            [a],
            "LOW_AVAILABLE",
            100
        ),

        (
            [dict(a, available=10000)],
            "LOW_AVAILABLE",
            10000
        ),

        (
            [dict(a, available=10001)],
            "ABOVE_LIMIT",
            10001
        ),

        (
            [dict(a, available=None)],
            "AVAILABILITY_UNKNOWN",
            None
        ),

        (
            [a, a],
            "IDENTITY_REVIEW",
            None
        ),

        (
            [dict(a, figi="BBG000000002")],
            "IDENTITY_REVIEW",
            None
        ),

        (
            [dict(a, symbol="OTHER")],
            "IDENTITY_REVIEW",
            None
        ),

        (
            [a, dict(a, symbol="OTHER")],
            "IDENTITY_REVIEW",
            None
        ),

    ]

    for rows, status, n in cases:

        w, _ = run(rows)

        require(
            (w[0]["status"], w[0]["available"])
            == (status, n),
            "Test: " + status
        )

    w, s = run([a])

    prior = dict(
        tracking_state=s,
        summary=dict(
            tracking_version=VERSION
        ),
        market_rows=[]
    )

    empty = dict(
        rows=[],
        memory_events=[]
    )

    w2, s2 = run(
        [],
        prior,
        empty
    )

    require(
        w2[0]["status"] == "ABSENT_NOT_ZERO",
        "Persistence failed"
    )

    require(
        s2["entries"] == s["entries"],
        "Absence renewed retention"
    )

    later = t + timedelta(days=91)

    newer = dict(
        m,
        ibkr_snapshot="2027.03.30|00:00:00",
        ibkr_sha256="b" * 64,
        ibkr_retrieved_utc=later.isoformat()
    )

    recovered, _ = run(
        [a],
        prior,
        empty,
        dict(
            m,
            ibkr_snapshot="2026.12.29|01:00:00",
            ibkr_sha256="c" * 64,
            ibkr_retrieved_utc=(
                t + timedelta(hours=1)
            ).isoformat()
        ),
        t + timedelta(hours=1)
    )

    require(
        recovered[0]["status"] == "LOW_AVAILABLE",
        "Reappearance failed"
    )

    expired, _ = run(
        [],
        prior,
        empty,
        newer,
        later
    )

    require(
        not expired,
        "90-day expiration failed"
    )

    stale, _ = run(
        [a],
        meta=dict(
            m,
            source_dates_ok=False
        )
    )

    require(
        stale[0]["available"] is None,
        "Stale source exposed"
    )

    same, st = run(
        [a],
        prior,
        empty,
        dict(
            m,
            ibkr_retrieved_utc=(
                t + timedelta(hours=1)
            ).isoformat()
        ),
        t + timedelta(hours=1)
    )

    require(
        st["source_observation_utc"]
        == s["source_observation_utc"],
        "Same snapshot renewed"
    )

    event = dict(
        symbol="TEST",
        conid="123",
        currency="USD",
        status="SHORT_DROP",
        current_available=100,
        detected_utc=t.isoformat(),
        source_snapshot=snap["snapshot"]
    )

    w3, _ = run(
        [],
        recovery=dict(
            rows=[],
            memory_events=[event]
        )
    )

    require(
        w3[0]["status"] == "ABSENT_NOT_ZERO",
        "Memory event lost"
    )

    w4, _ = run(
        [a],
        recovery=dict(
            rows=[],
            memory_events=[
                dict(
                    event,
                    source_snapshot="other"
                )
            ]
        )
    )

    require(
        w4[0]["status"] == "IDENTITY_REVIEW",
        "Unanchored event promoted"
    )

    noid = dict(
        h,
        conid=None,
        figi=None
    )

    w5, _ = run(
        [a],
        recovery=dict(
            rows=[noid],
            memory_events=[]
        )
    )

    require(
        w5[0]["status"] == "IDENTITY_REVIEW",
        "Missing identity promoted"
    )

    w6, _ = run(
        [],
        meta=dict(
            m,
            source_dates_ok=False
        )
    )

    require(
        w6[0]["status"] == "AVAILABILITY_UNKNOWN",
        "Stale absence promoted"
    )

    print("V36.1 tracking: all 20 checks passed")


if __name__ == "__main__":
    self_test()
