import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bounce import seed as seed_mod
from bounce.constants import OrderState
from tests.test_scheduling import FakeDB


class SeedDB(FakeDB):
    def __init__(self):
        super().__init__()
        self.observations = []

    def one(self, sql, params=()):
        s = ' '.join(sql.split())
        if 'FROM feed_observations WHERE profile_code IS NULL LIMIT 1' in s:
            return None
        if s.startswith('SELECT COUNT(*) AS n FROM'):
            table = sql.split('FROM')[1].strip().split()[0]
            bucket = {
                'court_zones': 'zones', 'lesson_slots': 'slots',
                'practice_orders': 'orders', 'practice_order_steps': 'steps',
                'dial_profiles': 'profiles', 'feed_observations': 'observations',
            }[table]
            return {'n': len(getattr(self, bucket))}
        return super().one(sql, params)

    def execute(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('INSERT IGNORE INTO court_zones'):
            self.zones.setdefault(params[0], {'code': params[0], 'label': params[1]})
            return 1
        if s.startswith('INSERT IGNORE INTO feed_observations'):
            self.observations.append(params)
            return 1
        if 'DP-CLUB-WED' in s:
            self.profiles.append({
                'code': 'DP-CLUB-WED', 'zone_code': 'BS-NEAR', 'training_group': '周三基础班',
                'rpm': 1450, 'tilt': 20, 'mount_point': 'center', 'feed': 'flat',
                'state': 'handed', 'locked_at': '2026-11-24 06:23:00'})
            return 1
        if s.startswith('INSERT IGNORE INTO dial_profiles'):
            self.profiles.append({
                'code': params[0], 'zone_code': params[1], 'training_group': params[2],
                'rpm': params[3], 'tilt': params[4], 'mount_point': str(params[5]),
                'feed': str(params[6]), 'state': params[9],
                'locked_at': '2026-11-24 07:15:00'})
            return 1
        if s.startswith('INSERT IGNORE INTO practice_orders'):
            if params[0] in self.orders:
                return 0
            return super().execute(s.replace('INSERT IGNORE INTO', 'INSERT INTO'), params)
        if s.startswith('INSERT IGNORE INTO practice_order_steps'):
            key = (params[0], params[1])
            if any((st['order_code'], st['step_no']) == key for st in self.steps):
                return 0
            return super().execute(s.replace('INSERT IGNORE INTO', 'INSERT INTO'), params)
        if s.startswith('INSERT IGNORE INTO lesson_slots'):
            code, lesson_date, period, label = params
            holder = 'PO-DEMO-1' if "'PO-DEMO-1'" in s else None
            self.slots[(lesson_date, period)] = {
                'code': code, 'lesson_date': lesson_date, 'period': period,
                'slot_label': label, 'machine_holder_code': holder,
                'dispatched_at': '2026-11-24 08:00:00'}
            return 1
        return super().execute(sql, params)


def test_seed_builds_consistent_demo_slot():
    db = SeedDB()
    counts = seed_mod.seed(db)
    assert counts['practice_orders'] == 3
    assert counts['lesson_slots'] == 1
    states = {code: order['state'] for code, order in db.orders.items()}
    assert states['PO-DEMO-1'] == OrderState.SCHEDULED
    assert states['PO-DEMO-2'] == OrderState.BLOCKED
    assert states['PO-DEMO-3'] == OrderState.QUEUED
    blocked = db.orders['PO-DEMO-2']
    assert blocked['blocked_zones'] == 'BS-NEAR'
    holder = next(iter(db.slots.values()))['machine_holder_code']
    assert holder == 'PO-DEMO-1'
    steps = [st for st in db.steps if st['order_code'] == 'PO-DEMO-1']
    assert [st['zone_code'] for st in steps] == ['BS-NEAR', 'BS-LINE']
    # The three planner presets plus the legacy handover preset all exist.
    assert len(db.profiles) == 4


def test_seed_is_idempotent():
    db = SeedDB()
    seed_mod.seed(db)
    first = dict(db.orders)
    seed_mod.seed(db)
    assert set(db.orders) == set(first)
    assert len(db.steps) == 2
