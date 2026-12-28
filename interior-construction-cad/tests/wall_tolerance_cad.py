"""Exercise the tolerance command in an isolated AutoCAD session on synthetic input."""

import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

import ezdxf

root = Path(__file__).resolve().parents[1]
artifacts = root / 'artifacts'
work = Path(tempfile.mkdtemp(prefix='wall-tolerance-', dir=artifacts))
dll = work / 'InteriorCad.dll'
shutil.copyfile(artifacts / dll.name, dll)
doc = ezdxf.new('R2018', units=4)
for layer, end in [('BEFORE', 4000), ('AFTER', 4000.5)]:
    doc.layers.new(layer)
    doc.modelspace().add_lwpolyline([(0, 0), (end, 0), (end, 200), (0, 200)],
                                    close=True, dxfattribs={'layer': layer})
source = work / 'input.dxf'
doc.saveas(source)
original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
commands = [
    f'(setvar "TRUSTEDPATHS" "{work.as_posix()}")',
    '(setvar "OSMODE" 0)',
    '_.NETLOAD', dll.as_posix(), '_.ZOOM', '_W', '3999,99', '4001,101',
    'ICWALLTOLGEN', '0.5', '_F', '3999.9,100', '4000.1,100', '', '',
    '_F', '4000.4,100', '4000.6,100', '', '', 'Yes',
    '(progn (defun nlayer (n) (if (setq s (ssget "_X" (list (cons 8 n)))) (sslength s) 0)) '
    '(princ (list "SV_TOL_RESULT" (nlayer "IC-保留墙体") (nlayer "IC-拆除墙体") (nlayer "IC-新建墙体"))) '
    '(setq s (ssget "_X" (list (cons 8 "IC-保留墙体"))) i 0 mx 0.0) '
    '(if s (repeat (sslength s) (setq d (entget (ssname s i)) '
    'mx (max mx (car (cdr (assoc 10 d))) (car (cdr (assoc 11 d)))) i (1+ i)))) '
    '(princ (list "SV_TOL_BOUNDARY" (equal mx 4000.0 1e-8))) (princ))',
    '_.QUIT', '_Y', '',
]
script = work / 'probe.scr'
script.write_text('\n'.join(commands), encoding='utf-8-sig')
print(work, flush=True)
result = subprocess.run([r'F:\AutoCAD 2024\accoreconsole.exe', '/isolate', work.name,
                         str(work / 'profile'), '/i', str(source), '/s', str(script)],
                        cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=150)
log = result.stdout.decode('utf-16le', errors='replace')
(work / 'probe.log').write_text(log, encoding='utf-8')
assert result.returncode == 0, log[-1500:]
assert 'SV_TOL_RESULT 4 0 0' in log and 'SV_TOL_BOUNDARY T' in log, log[-1500:]
assert hashlib.sha256(source.read_bytes()).hexdigest() == original_hash
print('Synthetic CAD tolerance generation passed', flush=True)
