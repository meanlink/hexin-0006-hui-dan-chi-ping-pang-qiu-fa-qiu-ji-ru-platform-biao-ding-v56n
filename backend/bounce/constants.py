from enum import StrEnum


class Mount(StrEnum):
    LEFT = 'left'
    CENTER = 'center'
    RIGHT = 'right'


class Feed(StrEnum):
    FLAT = 'flat'
    TOPSPIN = 'topspin'


class ProfileState(StrEnum):
    DRAFT = 'draft'
    LOCKED = 'locked'
    HANDED = 'handed'
    RETIRED = 'retired'


class LessonPeriod(StrEnum):
    ONE = 'one'
    TWO = 'two'
    THREE = 'three'
    FOUR = 'four'


class OrderState(StrEnum):
    QUEUED = 'queued'
    BLOCKED = 'blocked'
    SCHEDULED = 'scheduled'


PERIOD_LABELS = {
    LessonPeriod.ONE: '第一课时',
    LessonPeriod.TWO: '第二课时',
    LessonPeriod.THREE: '第三课时',
    LessonPeriod.FOUR: '第四课时',
}
ACTIVE_PROFILE_STATES = (ProfileState.LOCKED, ProfileState.HANDED)
# 全馆只有一台发球机，同一课时最多一张练习单占机。
MACHINE_CAPACITY = 1

TOLERANCE_CM = 14
REPEAT_COUNT = 3
