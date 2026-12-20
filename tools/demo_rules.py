"""Compare four business-rule faults in disposable in-memory incident stores."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from tools.sabotage_catalogue import SABOTAGES, apply
from wrongdoor import delivery, publish, views
from wrongdoor.drillscript import B, R01_BODY
from wrongdoor.fixtures import load_sample
from wrongdoor.schedule import closures_from_list
from wrongdoor.store import Store


def issue(store, event, door):
    binding, _ = delivery.bind_door(store, event, door, kind="wall")
    now = store.event_time(event)
    card = views.door_card(store.revisions(event), door, 1, now.date(), now=now)
    served = delivery.issue_card(store, event, door, binding, card, views.card_fingerprint(card), 10.0)
    return {"binding": binding, "epoch": served.epoch, "serve_seq": served.serve_seq,
            "door_rev": served.door_rev, "fingerprint": served.fingerprint}


def old_sheet(store, event, now):
    sheet = delivery.create_sheet(store, event, B, 2, 0.0)
    verdict = delivery.record_sheet_event(store, event, sheet.sheet_id, "posted", "script:demo", "posted",
                                         sheet.check_code)
    if verdict != "recorded":
        raise RuntimeError(f"Could not post the sheet: {verdict}")
    store.set_replay_now(event, now + timedelta(days=1))
    for door in sorted(store.head(event).snapshot.rooms):
        result = delivery.accept_receipt(store, event, door, issue(store, event, door), 10.1)
        if result != "counted":
            raise RuntimeError(f"Could not report {door}: {result}")
    state = delivery.incident_state(store, event, 10.2)
    return "Closed" if state.closed else "Open"


def repeat_receipt(store, event, now):
    receipt = issue(store, event, B)
    first = delivery.accept_receipt(store, event, B, receipt, 10.1)
    if first != "counted":
        raise RuntimeError(f"Could not post the first receipt: {first}")
    return delivery.accept_receipt(store, event, B, receipt, 10.2)


def restart_ignored(store, event, now):
    receipt = issue(store, event, B)
    saved = (delivery._EPOCH, delivery._STARTED_AT)
    try:
        delivery.reset_epoch()
        return delivery.accept_receipt(store, event, B, receipt, 10.2)
    finally:
        delivery._EPOCH, delivery._STARTED_AT = saved


def sheet_code(store, event, now):
    sheet = delivery.create_sheet(store, event, B, 2, 0.0)
    wrong = "ZZZZ" if sheet.check_code != "ZZZZ" else "AAAA"
    return delivery.record_sheet_event(store, event, sheet.sheet_id, "posted", "script:demo", "posted", wrong)


RULES = {
    "old-sheet-current": old_sheet,
    "double-receipt": repeat_receipt,
    "restart-ignored": restart_ignored,
    "sheet-code": sheet_code,
}


def exercise(check):
    with closing(Store.open(Path(":memory:"), durable=False, reuse_connection=True)) as store:
        sample, now = load_sample()
        event = store.create_event("simulated-incident", sample, now)
        preview = publish.preview_closure(store, event, closures_from_list(R01_BODY["closures"]), {}, now)
        result = publish.publish(store, event, preview.id, "rule-demo", "rule-demo", "script:demo", now)
        if result.kind != "ok":
            raise RuntimeError(f"Could not prepare incident: {result.kind}")
        return check(store, event, now)


def compare(slug):
    check = RULES[slug]
    baseline = exercise(check)
    with apply(slug):
        broken = exercise(check)
    guard = next(guards[0] for name, _, _, guards in SABOTAGES if name == slug)
    return {"slug": slug, "normal": baseline, "broken": broken, "caught_by": guard}
