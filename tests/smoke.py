"""Run Qt's offscreen backend on each build OS; native compositor still needs manual testing."""
import os
import tempfile
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='snowfall-test-')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from snowfall import Controller
app = QApplication([])
c = Controller()
c.start()
app.processEvents()
assert c.overlays and c.settings and c.menu
for overlay in c.overlays:
    assert overlay.windowFlags() & Qt.WindowTransparentForInput
    for _ in range(10):
        overlay._update(1/60)
    assert not overlay.grab().isNull()
c.toggle_hide(True)
c.rebuild_overlays()
assert all(not overlay.isVisible() for overlay in c.overlays)
c.toggle_hide(False)
for overlay in c.overlays:
    overlay.close()
c.tray.hide()
print('Offscreen startup, settings, rendering and hide: OK')
