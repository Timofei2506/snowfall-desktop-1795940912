"""End-to-end snowball rolling without mouse clicks."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from unittest.mock import patch
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication
from snowfall import DEFAULT_CONFIG, SnowOverlay, SpriteCache
from snowman import SnowmanGame

app = QApplication([])
cfg = dict(DEFAULT_CONFIG, flake_count=10, cursor_effect=False, snowman_game=True)
o = SnowOverlay(cfg, SpriteCache(), app.primaryScreen())
w, h = o.width(), o.height()
class Cursor:
    current = QPoint(100, h-10)
    @staticmethod
    def pos():
        return o.mapToGlobal(Cursor.current)

def tick(x, y=None, n=1):
    Cursor.current = QPoint(int(x), int(h-10 if y is None else y))
    for _ in range(n):
        o._update(0.05)

def roll_then_hold():
    # Roll back and forth to grow, using no click/button API.
    tick(200)
    for _ in range(15):
        tick(235); tick(200)
    assert o.snowman.ball_radius == o.snowman.TARGETS[len(o.snowman.parts)]
    tick(200, n=30)

with patch('snowfall.QCursor', Cursor):
    for expected in (1, 2, 3):
        roll_then_hold()
        assert len(o.snowman.parts) == expected
    assert o.snowman.complete
    assert len(o.snowman.centers(h)) == 3
    o.show(); app.processEvents()
    assert not o.grab().isNull()
    o.snowman.reset()
    assert not o.snowman.parts and o.snowman.anchor_x is None
    # Above the edge, horizontal travel must not start a snowball.
    tick(100, h-300); tick(300, h-300)
    assert o.snowman.ball_radius == 0
    # A full second ball cannot be placed away from the first one.
    o.snowman.parts = [32.0]
    o.snowman.anchor_x = 100
    o.snowman.ball_radius = 23.0
    o.snowman.ball_x = 400
    tick(400, n=50)
    assert len(o.snowman.parts) == 1
o.close()
print('Three snowballs rolled and stacked without clicking; reset and safety checks OK')
