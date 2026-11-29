import sys
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bounce.forms import PlanOrder  # noqa: E402


def make_form(**overrides):
    data = {
        'lesson_date': date(2026, 11, 25),
        'period': 'one',
        'training_group': '周三青训组',
        'mount_point': 'center',
        'feed': 'flat',
        'zones': ['BS-NEAR', 'BS-LINE'],
    }
    data.update(overrides)
    return PlanOrder(**data)


def test_valid_form_keeps_zone_order():
    form = make_form()
    assert form.zones == ['BS-NEAR', 'BS-LINE']
    assert form.lesson_date == date(2026, 11, 25)


def test_at_least_one_zone_required():
    with pytest.raises(ValidationError):
        make_form(zones=[])


def test_duplicate_zones_rejected():
    with pytest.raises(ValidationError):
        make_form(zones=['BS-NEAR', 'BS-LINE', 'BS-NEAR'])


def test_whitespace_is_stripped_before_duplicate_check():
    with pytest.raises(ValidationError):
        make_form(zones=['BS-NEAR', ' BS-NEAR '])
    form = make_form(zones=[' BS-NEAR ', 'BS-LINE'])
    assert form.zones == ['BS-NEAR', 'BS-LINE']


def test_controls_must_use_known_enums():
    with pytest.raises(ValidationError):
        make_form(mount_point='middle')
    with pytest.raises(ValidationError):
        make_form(feed='slice')
