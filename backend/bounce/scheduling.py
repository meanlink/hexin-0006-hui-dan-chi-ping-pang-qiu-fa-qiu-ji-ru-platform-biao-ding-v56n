from fastapi import HTTPException

from .constants import ACTIVE_PROFILE_STATES, LessonPeriod, OrderState, PERIOD_LABELS
from .planner import decide_schedule, move_count, ordered_zones
from .storage import code_with, fetch_zone


def slot_code(lesson_date, period):
    return f'LS-{lesson_date:%Y%d%m}-{period.value}'


def get_or_create_slot(db, lesson_date, period, lock=True):
    suffix = ' FOR UPDATE' if lock else ''
    slot = db.one(f'SELECT * FROM lesson_slots WHERE lesson_date=%s AND period=%s{suffix}',
                  (lesson_date, period.value))
    if slot is None:
        code = slot_code(lesson_date, period)
        db.execute(
            '''INSERT INTO lesson_slots (code,lesson_date,period,slot_label,machine_holder_code)
               VALUES (%s,%s,%s,%s,NULL)''',
            (code, lesson_date, period.value, PERIOD_LABELS[period]),
        )
        slot = db.one('SELECT * FROM lesson_slots WHERE code=%s', (code,))
    return slot


def active_profiles(db):
    placeholders = ','.join(['%s'] * len(ACTIVE_PROFILE_STATES))
    return db.all(
        f'''SELECT * FROM dial_profiles
            WHERE state IN ({placeholders}) ORDER BY locked_at DESC, code''',
        ACTIVE_PROFILE_STATES,
    )


def slot_orders(db, slot_code, lock=False):
    suffix = ' FOR UPDATE' if lock else ''
    return db.all(
        f'''SELECT * FROM practice_orders WHERE slot_code=%s ORDER BY seq, code{suffix}''',
        (slot_code,),
    )


def order_steps(db, order_code):
    return db.all(
        '''SELECT s.*, z.label AS zone_label
           FROM practice_order_steps s JOIN court_zones z ON s.zone_code=z.code
           WHERE s.order_code=%s ORDER BY s.step_no''',
        (order_code,),
    )


def zones_of(order):
    """Requested landing order, kept on the order itself before scheduling."""
    return [code for code in order['zone_sequence'].split(',') if code]


def order_payload(db, order):
    return {**order, 'zones': zones_of(order), 'steps': order_steps(db, order['code'])}


def slot_board(db, lesson_date=None):
    if lesson_date:
        slots = db.all(
            'SELECT * FROM lesson_slots WHERE lesson_date=%s ORDER BY period',
            (lesson_date,),
        )
    else:
        slots = db.all('SELECT * FROM lesson_slots ORDER BY lesson_date, period')
    zone_labels = {zone['code']: zone['label']
                   for zone in db.all('SELECT code,label FROM court_zones')}
    for slot in slots:
        orders = [order_payload(db, row) for row in slot_orders(db, slot['code'])]
        slot['orders'] = orders
        slot['order_count'] = len(orders)
        slot['scheduled_count'] = sum(row['state'] == OrderState.SCHEDULED for row in orders)
        slot['blocked_count'] = sum(row['state'] == OrderState.BLOCKED for row in orders)
        slot['blocked_report'] = [
            {'code': row['code'],
             'zones': [code for code in row['blocked_zones'].split(',') if code],
             'labels': [zone_labels.get(code, code)
                        for code in row['blocked_zones'].split(',') if code]}
            for row in orders if row['state'] == OrderState.BLOCKED
        ]
    return slots


def _persist_steps(db, order_code, zones, profile_by_zone):
    # Re-dispatch must replace any earlier plan instead of colliding on the
    # (order_code, step_no) primary key or leaving stale zones behind.
    db.execute('DELETE FROM practice_order_steps WHERE order_code=%s', (order_code,))
    for step_no, zone in enumerate(ordered_zones(zones), 1):
        profile = profile_by_zone[zone]
        db.execute(
            '''INSERT INTO practice_order_steps
               (order_code,step_no,zone_code,profile_code,rpm,tilt,mount_point,feed)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
            (order_code, step_no, zone, profile['code'], profile['rpm'], profile['tilt'],
             profile['mount_point'], profile['feed']),
        )


def submit_order(db, form, actor):
    try:
        period = LessonPeriod(form.period)
    except ValueError:
        raise HTTPException(422, '课时必须是第一至第四课时之一。') from None
    zones = ordered_zones(form.zones)
    for zone in zones:
        fetch_zone(db, zone)
    slot = get_or_create_slot(db, form.lesson_date, period, lock=True)
    seq = db.one('SELECT COALESCE(MAX(seq),0)+1 AS next_seq FROM practice_orders WHERE slot_code=%s',
                 (slot['code'],))['next_seq']
    code = code_with('PO')
    db.execute(
        '''INSERT INTO practice_orders
           (code,slot_code,seq,training_group,mount_point,feed,zone_sequence,state,move_count,
            blocked_zones,note,submitted_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
        (code, slot['code'], seq, form.training_group, form.mount_point, form.feed,
         ','.join(zones), OrderState.QUEUED, move_count(zones), '', '', actor),
    )
    result = dispatch_slot(db, form.lesson_date, period)
    created = next(order for order in result['orders'] if order['code'] == code)
    return {'order': created, 'slot': result}


def dispatch_slot(db, lesson_date, period):
    try:
        period = LessonPeriod(period) if not isinstance(period, LessonPeriod) else period
    except ValueError:
        raise HTTPException(422, '课时必须是第一至第四课时之一。') from None
    slot = get_or_create_slot(db, lesson_date, period, lock=True)
    orders = slot_orders(db, slot['code'], lock=True)
    holder_code = slot['machine_holder_code']
    pending = [row for row in orders if row['state'] != OrderState.SCHEDULED]
    if not pending:
        return {'slot': slot, 'orders': [order_payload(db, row) for row in orders],
                'blocked_report': []}
    profiles = active_profiles(db)
    queued = [
        {'code': row['code'], 'zones': zones_of(row),
         'mount': row['mount_point'], 'feed': row['feed']}
        for row in pending
    ]
    actions, holder, blocked_report = decide_schedule(queued, profiles, holder_code)
    zone_labels = {zone['code']: zone['label']
                   for zone in db.all('SELECT code,label FROM court_zones')}
    action_by_code = {action['code']: action for action in actions}
    zones_by_code = {item['code']: item['zones'] for item in queued}
    for row in pending:
        action = action_by_code[row['code']]
        if action['action'] == 'scheduled':
            _persist_steps(db, row['code'], zones_by_code[row['code']],
                           action['profile_by_zone'])
            db.execute(
                '''UPDATE practice_orders
                   SET state=%s,blocked_zones='',note='',scheduled_at=CURRENT_TIMESTAMP
                   WHERE code=%s''',
                (OrderState.SCHEDULED, row['code']),
            )
        elif action['action'] == 'blocked':
            labels = '、'.join(zone_labels[code] for code in action['unreachable'])
            note = f"以下落点暂无安全档位：{labels}"
            db.execute(
                'UPDATE practice_orders SET state=%s,blocked_zones=%s,note=%s WHERE code=%s',
                (OrderState.BLOCKED, ','.join(action['unreachable']), note, row['code']),
            )
        else:
            db.execute(
                '''UPDATE practice_orders
                   SET state=%s,blocked_zones='',note=%s WHERE code=%s''',
                (OrderState.QUEUED, '等待前序练习单释放发球机。', row['code']),
            )
    if holder != holder_code:
        db.execute(
            'UPDATE lesson_slots SET machine_holder_code=%s,dispatched_at=CURRENT_TIMESTAMP WHERE code=%s',
            (holder, slot['code']),
        )
    refreshed = slot_orders(db, slot['code'])
    report = [
        {'code': item['code'], 'zones': item['zones'],
         'labels': [zone_labels[code] for code in item['zones']]}
        for item in blocked_report
    ]
    slot = db.one('SELECT * FROM lesson_slots WHERE code=%s', (slot['code'],))
    return {'slot': slot, 'orders': [order_payload(db, row) for row in refreshed],
            'blocked_report': report}
