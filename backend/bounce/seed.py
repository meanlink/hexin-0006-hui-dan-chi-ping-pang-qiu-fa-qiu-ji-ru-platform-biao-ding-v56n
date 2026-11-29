from .constants import Feed, LessonPeriod, Mount, OrderState, PERIOD_LABELS
from .planner import move_count, ordered_zones
from .reference import ZONES, reference_feeds

# (profile, zone, rpm, tilt, mount, feed, predicted_x, predicted_y, group, state)
# PO-DEMO-1 (center/flat, NEAR+LINE) is fully covered; PO-DEMO-2 (left/flat,
# CROSS+NEAR) finds CROSS but no left/flat preset for NEAR, so it is blocked.
PLANNER_PROFILES = (
    ('DP-PLAN-NEAR', 'BS-NEAR', 1450, 20, Mount.CENTER, Feed.FLAT, 68.5, 0.4, '周三青训组', 'handed'),
    ('DP-PLAN-LINE', 'BS-LINE', 1500, 22, Mount.CENTER, Feed.FLAT, 96.0, 41.0, '周三青训组', 'locked'),
    ('DP-PLAN-CROSS', 'BS-CROSS', 1600, 18, Mount.LEFT, Feed.FLAT, 92.0, -42.0, '周三青训组', 'locked'),
)

# Demo slot: the first order takes the machine, the second lacks a safe preset
# for one zone and is reported, the third can only wait for the same slot.
PLANNER_DEMO_DATE = '2026-11-25'
PLANNER_ORDERS = (
    ('PO-DEMO-1', '周三青训组', Mount.CENTER, Feed.FLAT, ('BS-NEAR', 'BS-LINE'), OrderState.SCHEDULED,
     '已占机，按练球顺序两区连练。'),
    ('PO-DEMO-2', '周五提高班', Mount.LEFT, Feed.FLAT, ('BS-CROSS', 'BS-NEAR'), OrderState.BLOCKED,
     '以下落点暂无安全档位：中路控短'),
    ('PO-DEMO-3', '周六兴趣班', Mount.CENTER, Feed.FLAT, ('BS-LINE',), OrderState.QUEUED,
     '等待前序练习单释放发球机。'),
)
PROFILE_BY_ZONE = {row[1]: row for row in PLANNER_PROFILES}


def _seed_planner(db):
    period = LessonPeriod.ONE
    slot = f'LS-20262511-{period.value}'
    for code, zone, rpm, tilt, mount, feed, x, y, group, state in PLANNER_PROFILES:
        db.execute(
            '''INSERT IGNORE INTO dial_profiles
               (code,zone_code,training_group,rpm,tilt,mount_point,feed,predicted_x,predicted_y,
                mae_x,mae_y,sweep_count,state,proposed_by,proposed_at,locked_by,locked_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,3.6,2.5,150,%s,'operator@demo.test',
                       '2026-11-24 07:00:00','admin@demo.test','2026-11-24 07:15:00')''',
            (code, zone, group, rpm, tilt, mount, feed, x, y, state),
        )
    db.execute(
        '''INSERT IGNORE INTO lesson_slots
           (code,lesson_date,period,slot_label,machine_holder_code,dispatched_at)
           VALUES (%s,%s,%s,%s,'PO-DEMO-1','2026-11-24 08:00:00')''',
        (slot, PLANNER_DEMO_DATE, period.value, PERIOD_LABELS[period]),
    )
    for seq, (code, group, mount, feed, zones, state, note) in enumerate(PLANNER_ORDERS, 1):
        blocked = 'BS-NEAR' if state == OrderState.BLOCKED else ''
        db.execute(
            '''INSERT IGNORE INTO practice_orders
               (code,slot_code,seq,training_group,mount_point,feed,zone_sequence,state,move_count,
                blocked_zones,note,submitted_by,submitted_at,scheduled_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'operator@demo.test','2026-11-24 07:40:00',%s)''',
            (code, slot, seq, group, mount, feed, ','.join(ordered_zones(zones)), state,
             move_count(zones), blocked, note,
             '2026-11-24 08:00:00' if state == OrderState.SCHEDULED else None),
        )
        if state == OrderState.SCHEDULED:
            for step_no, zone in enumerate(ordered_zones(zones), 1):
                p = PROFILE_BY_ZONE[zone]
                db.execute(
                    '''INSERT IGNORE INTO practice_order_steps
                       (order_code,step_no,zone_code,profile_code,rpm,tilt,mount_point,feed)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (code, step_no, zone, p[0], p[2], p[3], p[4], p[5]),
                )


def seed(db):
    for row in ZONES:
        db.execute(
            '''INSERT IGNORE INTO court_zones (code,label,x_min,x_max,y_min,y_max)
               VALUES (%s,%s,%s,%s,%s,%s)''', row,
        )
    if not db.one('SELECT code FROM feed_observations WHERE profile_code IS NULL LIMIT 1'):
        for row in reference_feeds():
            db.execute(
                '''INSERT IGNORE INTO feed_observations
                   (code,sweep_code,rpm,tilt,mount_point,feed,observed_x,observed_y,recorded_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'2026-11-24 03:00:00')''', row,
            )
    db.execute(
        '''INSERT IGNORE INTO dial_profiles
           (code,zone_code,training_group,rpm,tilt,mount_point,feed,predicted_x,predicted_y,mae_x,
            mae_y,sweep_count,state,proposed_by,proposed_at,locked_by,locked_at,received_by,received_at)
           VALUES ('DP-CLUB-WED','BS-NEAR','周三基础班',1450,20,'center','flat',69.1,0.2,3.8,2.7,
                  150,'handed','operator@demo.test','2026-11-24 06:10:00',
                  'admin@demo.test','2026-11-24 06:23:00','球馆 李教练','2026-11-24 06:27:00')''',
    )
    for index, (x, y) in enumerate(((69.1, -1), (71.8, 1.9), (70, 2.8)), 1):
        db.execute(
            '''INSERT IGNORE INTO feed_observations
               (code,profile_code,sweep_code,rpm,tilt,mount_point,feed,observed_x,observed_y,recorded_at)
               VALUES (%s,'DP-CLUB-WED','DP-CLUB-WED',1450,20,'center','flat',%s,%s,'2026-11-24 06:18:00')''',
            (f'FT-CLUB-{index}', x, y),
        )
    _seed_planner(db)
    return {table: db.one(f'SELECT COUNT(*) AS n FROM {table}')['n']
            for table in ('court_zones', 'dial_profiles', 'feed_observations',
                          'lesson_slots', 'practice_orders', 'practice_order_steps')}
