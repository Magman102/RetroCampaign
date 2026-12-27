"""Moving a naval control point moves its ground objects and every unit with it."""

from types import SimpleNamespace as NS

from converter.naval import move_control_point


class P:
    def __init__(self, x, y):
        self.x, self.y = x, y


def test_move_control_point_moves_everything_by_the_same_offset():
    units = [NS(position=P(100, 200)), NS(position=P(150, 260))]
    tgo = NS(position=P(100, 200), groups=[NS(units=units)])
    cp = NS(position=P(100, 200), ground_objects=[tgo])
    move_control_point(cp, P(1100, -800))
    assert (cp.position.x, cp.position.y) == (1100, -800)
    assert (tgo.position.x, tgo.position.y) == (1100, -800)
    assert [(u.position.x, u.position.y) for u in units] == [(1100, -800), (1150, -740)]
