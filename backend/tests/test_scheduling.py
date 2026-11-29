import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bounce import scheduling
from bounce.constants import LessonPeriod, OrderState
from bounce.forms import PlanOrder


class FakeDB:
    """Minimal Session stand-in that routes the scheduling module's SQL to
    in-memory tables. It only implements the statement shapes used there."""

    def __init__(self):
        self.zones = {
            'BS-NEAR': {'code': 'BS-NEAR', 'label': '中路控短'},
            'BS-LINE': {'code': 'BS-LINE', 'label': '右角送长'},
            'BS-CROSS': {'code': 'BS-CROSS', 'label': '左线训练'},
        }
        self.profiles = []
        self.slots = {}
        self.orders = {}
        self.steps = []
        self._seq = 0
        self._po = 0

    # -- helpers -----------------------------------------------------------
    def add_profile(self, code, zone, mount='center', feed='flat', state='locked',
                    locked_at='2026-11-24 07:15:00'):
        self.profiles.append({'code': code, 'zone_code': zone, 'mount_point': mount,
                              'feed': feed, 'state': state, 'rpm': 1450, 'tilt': 20,
                              'locked_at': locked_at})

    def one(self, sql, params=()):
        s = ' '.join(sql.split())
        if 'FROM court_zones WHERE code' in s:
            return self.zones.get(params[0])
        if 'FROM lesson_slots WHERE lesson_date' in s:
            key = (params[0], params[1])
            return self.slots.get(key)
        if 'FROM lesson_slots WHERE code' in s:
            return next((row for row in self.slots.values() if row['code'] == params[0]), None)
        if 'MAX(seq)' in s:
            orders = [o for o in self.orders.values() if o['slot_code'] == params[0]]
            return {'next_seq': (max((o['seq'] for o in orders), default=0) + 1)}
        if 'FROM practice_orders WHERE code' in s:
            return self.orders.get(params[0])
        raise AssertionError(f'unhandled one(): {s}')

    def all(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('SELECT * FROM dial_profiles'):
            states = tuple(params)
            rows = [dict(p) for p in self.profiles if p['state'] in states]
            return sorted(rows, key=lambda p: (p['locked_at'], p['code']), reverse=True)
        if 'FROM practice_orders WHERE slot_code' in s:
            rows = [dict(o) for o in self.orders.values() if o['slot_code'] == params[0]]
            return sorted(rows, key=lambda o: (o['seq'], o['code']))
        if 'practice_order_steps s JOIN court_zones' in s:
            out = []
            for st in self.steps:
                if st['order_code'] == params[0]:
                    row = dict(st)
                    row['zone_label'] = self.zones[st['zone_code']]['label']
                    out.append(row)
            return sorted(out, key=lambda r: r['step_no'])
        if s.startswith('SELECT code,label FROM court_zones'):
            return [dict(z) for z in self.zones.values()]
        if 'FROM lesson_slots WHERE lesson_date' in s:
            return sorted((dict(v) for v in self.slots.values() if v['lesson_date'] == params[0]),
                          key=lambda r: r['period'])
        if 'FROM lesson_slots ORDER BY' in s:
            return sorted((dict(v) for v in self.slots.values()),
                          key=lambda r: (r['lesson_date'], r['period']))
        raise AssertionError(f'unhandled all(): {s}')

    def execute(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('INSERT INTO lesson_slots'):
            code, lesson_date, period, label = params[:4]
            self.slots[(lesson_date, period)] = {
                'code': code, 'lesson_date': lesson_date, 'period': period,
                'slot_label': label, 'machine_holder_code': None, 'dispatched_at': None}
            return 1
        if s.startswith('INSERT INTO practice_orders '):
            (code, slot_code_, seq, group, mount, feed, zone_sequence, state, moves,
             blocked, note, actor) = params
            self.orders[code] = {
                'code': code, 'slot_code': slot_code_, 'seq': seq, 'training_group': group,
                'mount_point': mount, 'feed': feed, 'zone_sequence': zone_sequence,
                'state': state, 'move_count': moves, 'blocked_zones': blocked, 'note': note,
                'submitted_by': actor, 'scheduled_at': None}
            return 1
        if s.startswith('DELETE FROM practice_order_steps'):
            before = len(self.steps)
            self.steps = [st for st in self.steps if st['order_code'] != params[0]]
            return before - len(self.steps)
        if s.startswith('INSERT INTO practice_order_steps'):
            (order_code, step_no, zone, profile_code, rpm, tilt, mount, feed) = params
            self.steps.append({'order_code': order_code, 'step_no': step_no, 'zone_code': zone,
                               'profile_code': profile_code, 'rpm': rpm, 'tilt': tilt,
                               'mount_point': mount, 'feed': feed})
            return 1
        if s.startswith("UPDATE practice_orders SET state=%s,blocked_zones='',note=%s"):
            state, note, code = params
            self.orders[code].update(state=state, blocked_zones='', note=note)
            return 1
        if "blocked_zones=''" in s and s.startswith('UPDATE practice_orders'):
            state, code = params
            self.orders[code].update(state=state, blocked_zones='', note='')
            if state == OrderState.SCHEDULED:
                self.orders[code]['scheduled_at'] = '2026-11-25 09:00:00'
            return 1
        if s.startswith('UPDATE practice_orders SET state=%s,blocked_zones=%s,note=%s'):
            state, blocked, note, code = params
            self.orders[code].update(state=state, blocked_zones=blocked, note=note)
            return 1
        if s.startswith('UPDATE lesson_slots SET machine_holder_code'):
            holder, code = params
            for slot in self.slots.values():
                if slot['code'] == code:
                    slot['machine_holder_code'] = holder
                    slot['dispatched_at'] = '2026-11-25 09:00:00'
            return 1
        raise AssertionError(f'unhandled execute(): {s}')


def form(**overrides):
    data = {'lesson_date': date(2026, 11, 25), 'period': 'one', 'training_group': '周三青训组',
            'mount_point': 'center', 'feed': 'flat', 'zones': ['BS-NEAR', 'BS-LINE']}
    data.update(overrides)
    return PlanOrder(**data)


class TestSchedulingFlow:
    def setup_method(self):
        self.db = FakeDB()
        self.db.add_profile('DP-NEAR', 'BS-NEAR')
        self.db.add_profile('DP-LINE', 'BS-LINE')
        self.db.add_profile('DP-CROSS', 'BS-CROSS')

    def test_first_order_holds_machine_and_persists_steps(self):
        result = scheduling.submit_order(self.db, form(), 'operator@demo.test')
        order = result['order']
        assert order['state'] == OrderState.SCHEDULED
        assert order['move_count'] == 1
        assert [st['zone_code'] for st in order['steps']] == ['BS-NEAR', 'BS-LINE']
        assert result['slot']['slot']['machine_holder_code'] == order['code']

    def test_later_ready_order_waits_behind_holder(self):
        first = scheduling.submit_order(self.db, form(), 'op@demo.test')['order']
        second = scheduling.submit_order(
            self.db, form(training_group='周五提高班', zones=['BS-CROSS']), 'op@demo.test')['order']
        assert first['state'] == OrderState.SCHEDULED
        assert second['state'] == OrderState.QUEUED
        assert '等待' in second['note']

    def test_blocked_order_reports_zone_and_next_order_takes_machine(self):
        # BS-CROSS only has a center/flat preset; asking for the left rail has
        # no safe preset, so the order is blocked and reports the zone name.
        blocked = scheduling.submit_order(
            self.db, form(zones=['BS-CROSS'], mount_point='left'), 'op@demo.test')['order']
        assert blocked['state'] == OrderState.BLOCKED
        assert blocked['blocked_zones'] == 'BS-CROSS'
        ready = scheduling.submit_order(
            self.db, form(training_group='周五提高班', zones=['BS-NEAR']), 'op@demo.test')['order']
        assert ready['state'] == OrderState.SCHEDULED
        board = scheduling.slot_board(self.db, date(2026, 11, 25))
        slot = board[0]
        assert slot['blocked_count'] == 1
        report = slot['blocked_report'][0]
        assert report['zones'] == ['BS-CROSS']
        assert report['labels'] == ['左线训练']

    def test_separate_lesson_slots_get_independent_machine(self):
        slot_one = scheduling.submit_order(
            self.db, form(period='one', zones=['BS-NEAR']), 'op@demo.test')
        slot_two = scheduling.submit_order(
            self.db, form(period='two', zones=['BS-LINE']), 'op@demo.test')
        assert slot_one['order']['state'] == OrderState.SCHEDULED
        assert slot_two['order']['state'] == OrderState.SCHEDULED
        assert slot_one['slot']['slot']['code'] != slot_two['slot']['slot']['code']

    def test_redispatch_is_idempotent_for_existing_holder(self):
        created = scheduling.submit_order(self.db, form(), 'op@demo.test')
        holder_before = created['slot']['slot']['machine_holder_code']
        again = scheduling.dispatch_slot(self.db, date(2026, 11, 25), LessonPeriod.ONE)
        assert again['slot']['machine_holder_code'] == holder_before
        scheduled = [o for o in again['orders'] if o['state'] == OrderState.SCHEDULED]
        assert len(scheduled) == 1
        # Steps were replaced, not duplicated by the primary key.
        assert len(self.db.steps) == 2

    def test_redispatch_replaces_steps_when_plan_changes(self):
        created = scheduling.submit_order(
            self.db, form(zones=['BS-NEAR', 'BS-LINE']), 'op@demo.test')['order']
        assert len(created['steps']) == 2
        # Re-plan the same order with a single zone by dispatching again after
        # simulating an updated zone list: confirm delete-then-insert works.
        scheduling._persist_steps(
            self.db, created['code'], ['BS-CROSS'],
            {'BS-CROSS': self.db.profiles[2]})
        zones = [st['zone_code'] for st in self.db.steps if st['order_code'] == created['code']]
        assert zones == ['BS-CROSS']
        assert len(zones) == 1

    def test_registration_seq_is_monotonic(self):
        first = scheduling.submit_order(self.db, form(), 'op@demo.test')['order']
        second = scheduling.submit_order(self.db, form(), 'op@demo.test')['order']
        assert second['seq'] == first['seq'] + 1

    def test_waiting_after_block_clears_stale_blocked_zones(self):
        # PO-1 starts blocked (left rail has no preset); another order holds the
        # machine, then PO-1 becomes reachable and must wait without stale zones.
        blocked = scheduling.submit_order(
            self.db, form(zones=['BS-CROSS'], mount_point='left'), 'op@demo.test')['order']
        assert blocked['blocked_zones'] == 'BS-CROSS'
        scheduling.submit_order(
            self.db, form(training_group='周五提高班', zones=['BS-NEAR']), 'op@demo.test')
        # Add the missing preset so PO-1 is now reachable, then redispatch.
        self.db.add_profile('DP-CROSS-LEFT', 'BS-CROSS', mount='left', feed='flat')
        result = scheduling.dispatch_slot(self.db, date(2026, 11, 25), LessonPeriod.ONE)
        waiting = next(o for o in result['orders'] if o['code'] == blocked['code'])
        assert waiting['state'] == OrderState.QUEUED
        assert waiting['blocked_zones'] == ''

    def test_unknown_zone_raises_404(self):
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc:
            scheduling.submit_order(self.db, form(zones=['BS-GHOST']), 'op@demo.test')
        assert exc.value.status_code == 404
