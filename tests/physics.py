"""Deterministic collision, occlusion, cursor and platform API checks."""
import os
import sys
from unittest.mock import patch
from snow_windows import list_windows, visible_shelves

# Exercise the native enumeration API as well as the rendering mock, when available.
if sys.platform in ('darwin', 'win32'):
    os.environ.pop('QT_QPA_PLATFORM', None)
    assert isinstance(list_windows(), list)

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication
from snowfall import SnowOverlay, SpriteCache, DEFAULT_CONFIG

s = visible_shelves([(1, 100, 30, 200, 200), (2, 50, 100, 250, 250)], (0, 0, 300, 300))
assert s == [(1, 30, [(100, 200)]), (2, 100, [(50, 100), (200, 250)])], s
app = QApplication([])
cfg = dict(DEFAULT_CONFIG, flake_count=1, wind=0, gusts=0, speed=1, cursor_effect=False)
o = SnowOverlay(cfg, SpriteCache(), app.primaryScreen())
o.shelves = [(10, 105, [(0, 400)])]
o._shelf_depth = {10: 0}
f = o.flakes[0]
f.x = 200; f.y = 104; f.size = 6; f.speed_k = 1; f.push_x = f.push_y = 0; f.sway_amp = 0
o._update(0.05)
assert f.y < 0, f.y
assert o._shelf_depth[10] > 0

# No mouse button state is queried. A cursor to the left pushes the particle right.
cfg.update(cursor_effect=True, cursor_radius=100, speed=0, window_snow=False)
f.x = 200; f.y = 200; f.push_x = f.push_y = 0; f.sway_amp = 0
class Cursor:
    @staticmethod
    def pos():
        return o.mapToGlobal(QPoint(160, 200))
with patch('snowfall.QCursor', Cursor):
    o._update(0.05)
assert f.x > 200 and f.push_x > 0, (f.x, f.push_x)
o.show(); app.processEvents(); assert not o.grab().isNull()
o.close()
print('Native enumeration, shelf occlusion, landing and cursor physics: OK')
