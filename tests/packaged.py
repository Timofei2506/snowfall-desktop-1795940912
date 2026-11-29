import os
import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
if sys.platform == 'win32':
    binary = root / 'dist' / 'Snowfall.exe'
elif sys.platform == 'darwin':
    binary = root / 'dist' / 'Snowfall.app' / 'Contents' / 'MacOS' / 'Snowfall'
else:
    raise SystemExit('Unsupported platform')
env = os.environ.copy()
env['QT_QPA_PLATFORM'] = 'offscreen'
result = subprocess.run([str(binary), '--self-test'], env=env, timeout=90)
if result.returncode:
    raise SystemExit(f'Packaged self-test failed: {result.returncode}')
print('Packaged application self-test passed')
