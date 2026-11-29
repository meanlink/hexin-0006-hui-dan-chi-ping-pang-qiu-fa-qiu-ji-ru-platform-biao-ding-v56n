import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bounce.constants import OrderState  # noqa: E402
from bounce.planner import decide_schedule, move_count, ordered_zones, pick_profiles  # noqa: E402

LOCKED = '2026-11-24 07:15:00'


def profile(code, zone, mount, feed, locked_at=LOCKED):
    return {'code': code, 'zone_code': zone, 'mount_point': mount, 'feed': feed,
            'rpm': 1450, 'tilt': 20, 'locked_at': locked_at}


class TestMoveCount:
    def test_single_zone_has_no_move(self):
        assert move_count(['BS-NEAR']) == 0

    def test_each_zone_change_counts_one_move(self):
        assert move_count(['BS-NEAR', 'BS-LINE', 'BS-CROSS']) == 2

    def test_returning_to_a_zone_still_moves(self):
        assert move_count(['BS-NEAR', 'BS-LINE', 'BS-NEAR']) == 2

    def test_adjacent_duplicates_do_not_add_moves(self):
        assert ordered_zones(['A', 'A', 'B', 'B', 'A']) == ['A', 'B', 'A']
        assert move_count(['A', 'A', 'B']) == 1


class TestPickProfiles:
    def test_newest_active_preset_wins(self):
        profiles = [
            profile('DP-OLD', 'Z1', 'center', 'flat', '2026-11-20 09:00:00'),
            profile('DP-NEW', 'Z1', 'center', 'flat', '2026-11-24 09:00:00'),
        ]
        chosen, unreachable = pick_profiles(['Z1'], profiles, 'center', 'flat')
        assert chosen['Z1']['code'] == 'DP-NEW'
        assert unreachable == []

    def test_mount_and_feed_must_match(self):
        profiles = [profile('DP-1', 'Z1', 'left', 'flat')]
        chosen, unreachable = pick_profiles(['Z1'], profiles, 'center', 'flat')
        assert chosen == {}
        assert unreachable == ['Z1']

    def test_partial_reachability_reports_missing_zone(self):
        profiles = [profile('DP-1', 'Z1', 'center', 'flat')]
        chosen, unreachable = pick_profiles(['Z1', 'Z2'], profiles, 'center', 'flat')
        assert list(chosen) == ['Z1']
        assert unreachable == ['Z2']


class TestDecideSchedule:
    def _orders(self):
        return [
            {'code': 'PO-1', 'zones': ['Z1'], 'mount': 'center', 'feed': 'flat'},
            {'code': 'PO-2', 'zones': ['Z2'], 'mount': 'center', 'feed': 'flat'},
            {'code': 'PO-3', 'zones': ['Z3'], 'mount': 'center', 'feed': 'flat'},
        ]

    def test_first_ready_order_takes_machine_rest_wait(self):
        profiles = [profile('DP-1', 'Z1', 'center', 'flat'),
                    profile('DP-2', 'Z2', 'center', 'flat'),
                    profile('DP-3', 'Z3', 'center', 'flat')]
        actions, holder, report = decide_schedule(self._orders(), profiles)
        assert holder == 'PO-1'
        assert [a['action'] for a in actions] == ['scheduled', 'waiting', 'waiting']
        assert report == []

    def test_blocked_first_order_reports_zone_and_skips_to_next(self):
        # PO-1 cannot reach Z1; PO-2 and PO-3 are fully ready.
        profiles = [profile('DP-2', 'Z2', 'center', 'flat'),
                    profile('DP-3', 'Z3', 'center', 'flat')]
        actions, holder, report = decide_schedule(self._orders(), profiles)
        assert holder == 'PO-2'
        by_code = {a['code']: a for a in actions}
        assert by_code['PO-1']['action'] == 'blocked'
        assert by_code['PO-1']['unreachable'] == ['Z1']
        assert by_code['PO-2']['action'] == 'scheduled'
        assert by_code['PO-3']['action'] == 'waiting'
        assert report == [{'code': 'PO-1', 'zones': ['Z1']}]

    def test_blocked_order_does_not_consume_machine(self):
        # All three orders lack a safe preset: machine stays free, all blocked.
        actions, holder, report = decide_schedule(self._orders(), [])
        assert holder is None
        assert all(a['action'] == 'blocked' for a in actions)
        assert [item['code'] for item in report] == ['PO-1', 'PO-2', 'PO-3']

    def test_registration_order_remains_authoritative(self):
        # PO-2 would be ready first, but PO-1 is earlier and ready -> PO-1 wins.
        profiles = [profile('DP-1', 'Z1', 'center', 'flat'),
                    profile('DP-2', 'Z2', 'center', 'flat')]
        actions, holder, _ = decide_schedule(self._orders(), profiles)
        assert holder == 'PO-1'
        assert actions[0]['action'] == 'scheduled'

    def test_existing_holder_makes_retry_idempotent(self):
        profiles = [profile('DP-1', 'Z1', 'center', 'flat')]
        actions, holder, _ = decide_schedule(self._orders(), profiles, holder_code='PO-9')
        # Holder passed in is retained; every pending order just waits.
        assert holder == 'PO-9'
        assert all(a['action'] == 'waiting' for a in actions)

    def test_only_one_order_can_hold_machine(self):
        profiles = [profile(f'DP-{i}', f'Z{i}', 'center', 'flat') for i in (1, 2, 3)]
        actions, holder, _ = decide_schedule(self._orders(), profiles)
        scheduled = [a['code'] for a in actions if a['action'] == 'scheduled']
        assert scheduled == ['PO-1']
        assert holder == 'PO-1'

    def test_multi_zone_order_needs_every_zone_before_holding(self):
        orders = [{'code': 'PO-1', 'zones': ['Z1', 'Z2'],
                   'mount': 'center', 'feed': 'flat'}]
        profiles = [profile('DP-1', 'Z1', 'center', 'flat')]
        actions, holder, report = decide_schedule(orders, profiles)
        assert holder is None
        assert actions[0]['action'] == 'blocked'
        assert actions[0]['unreachable'] == ['Z2']
        assert report == [{'code': 'PO-1', 'zones': ['Z2']}]

    def test_scheduled_action_carries_profile_per_zone(self):
        orders = [{'code': 'PO-1', 'zones': ['Z1', 'Z2'],
                   'mount': 'center', 'feed': 'flat'}]
        profiles = [profile('DP-1', 'Z1', 'center', 'flat'),
                    profile('DP-2', 'Z2', 'center', 'flat')]
        actions, holder, _ = decide_schedule(orders, profiles)
        assert holder == 'PO-1'
        mapping = actions[0]['profile_by_zone']
        assert set(mapping) == {'Z1', 'Z2'}
        assert mapping['Z1']['code'] == 'DP-1'

    def test_order_state_enum_values_are_stable(self):
        assert OrderState.QUEUED == 'queued'
        assert OrderState.BLOCKED == 'blocked'
        assert OrderState.SCHEDULED == 'scheduled'
