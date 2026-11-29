"""Practice-order planning engine.

The machine is shared by the whole venue and can serve one practice order per
lesson slot. Orders keep their registration order; an earlier order that has an
unreachable zone reports those zones and is skipped, so later orders can still
take the machine. All functions here are pure so the scheduling rules can be
tested without a database.
"""

from .constants import MACHINE_CAPACITY


def ordered_zones(zone_codes):
    """Drop consecutive duplicates while preserving the registered order."""
    result = []
    for code in zone_codes:
        if not result or result[-1] != code:
            result.append(code)
    return result


def move_count(zone_codes):
    """Every change of target zone along the practice order means one re-aim."""
    return max(len(ordered_zones(zone_codes)) - 1, 0)


def pick_profiles(zone_codes, profiles, mount, feed):
    """Choose one active safe preset per zone for the requested controls."""
    chosen = {}
    unreachable = []
    for zone in ordered_zones(zone_codes):
        candidates = [
            row for row in profiles
            if row['zone_code'] == zone
            and row['mount_point'] == mount
            and row['feed'] == feed
        ]
        if not candidates:
            unreachable.append(zone)
            continue
        # Newest locked preset wins; handed presets have locked_at set as well.
        chosen[zone] = max(candidates, key=lambda row: (row['locked_at'], row['code']))
    return chosen, unreachable


def decide_schedule(orders, profiles, holder_code=None):
    """Replay a slot's pending queue in registration order.

    ``orders`` are the queued/blocked practice orders (dicts with code, zones,
    mount and feed) already sorted by seq. ``profiles`` is every active preset
    in the venue. ``holder_code`` is the order already occupying the machine in
    this slot. Retrying with the same holder is idempotent: it never releases or
    re-books the machine. Returns ``(actions, holder_code, blocked_report)``.

    Each action is ``scheduled`` (takes/keeps the machine), ``blocked`` (has an
    unreachable zone, stays open) or ``waiting`` (machine already taken).
    """
    actions = []
    holder = holder_code
    blocked_report = []
    scheduled = 1 if holder_code else 0
    for order in orders:
        if holder is not None:
            actions.append({'code': order['code'], 'action': 'waiting',
                            'unreachable': [], 'profile_by_zone': {}})
            continue
        chosen, unreachable = pick_profiles(
            order['zones'], profiles, order['mount'], order['feed'],
        )
        if unreachable:
            blocked_report.append({'code': order['code'], 'zones': unreachable})
            actions.append({'code': order['code'], 'action': 'blocked',
                            'unreachable': unreachable, 'profile_by_zone': chosen})
            continue
        holder = order['code']
        scheduled += 1
        actions.append({'code': order['code'], 'action': 'scheduled',
                        'unreachable': [], 'profile_by_zone': chosen})
    if scheduled > MACHINE_CAPACITY:
        raise AssertionError('一台发球机同一课时只能被一张练习单占用。')
    return actions, holder, blocked_report
