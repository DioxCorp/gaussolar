"""Engine settings for the rule tests.

The rule tests were written with a 10-minute start wait (the default until
0.2.0b6, now 5). They keep it, so their timelines stay as they are.
"""

from datetime import timedelta

from gaussolar_engine import GlobalConfig

TEN_MINUTES = timedelta(minutes=10)


def config(**values) -> GlobalConfig:
    """GlobalConfig with a 10-minute start wait unless one is given."""
    values.setdefault("start_delay", TEN_MINUTES)
    return GlobalConfig(**values)
