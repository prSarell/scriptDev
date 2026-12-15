"""Headless checks of the Rope and Panels windows: making several things and
switching between them. Run with: mayapy test_windows_mayapy.py"""
import os
import sys
import time
import traceback

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'ropeGen')]

# Maya only sends these events with its own window open, so send them ourselves
jobs = {}


def script_job(**k):
    if 'event' in k:
        jobs[len(jobs) + 1] = k['event']
        return len(jobs)
    if 'exists' in k:
        return k['exists'] in jobs
    jobs.pop(k['kill'], None)


cmds.scriptJob = script_job
import panelGen_api
import panelGen_ui
import ropeGen_api
import ropeGen_ui

results = []


def check(name, ok, note=''):
    results.append(bool(ok))
    print('%s  %s  %s' % ('PASS' if ok else 'FAIL', name, note))


def fire(event):
    for name, job in list(jobs.values()):
        if name == event:
            job()


def select(*nodes):
    cmds.select(*nodes) if nodes else cmds.select(clear=True)
    fire('SelectionChanged')


def wait(seconds=1.2):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def entries(win):
    return [win.target_box.itemText(k) for k in range(win.target_box.count())]


def test_rope():
    cmds.file(new=True, force=True)
    win = ropeGen_ui.show()
    win._create()
    a = win._target
    win.w['thickness'].setValue(3)
    wait()
    win._create()
    b = win._target
    win.w['type'].setValue('chain_short')
    wait()
    A, B = (lambda: cmds.ls(a, long=True)[0]), (lambda: cmds.ls(b, long=True)[0])
    get = lambda g, k: ropeGen_api.settings(g)[k]
    check('rope: second one leaves the first alone', get(A(), 'type') == 'rope_twisted' and get(B(), 'type') == 'chain_short')
    check('rope: both listed', len(entries(win)) == 3, str(entries(win)))
    select(cmds.listRelatives(A(), children=True, fullPath=True)[0])
    check('rope: clicking the first loads it', win._target == a and win.w['type'].value() == 'rope_twisted')
    win.w['thickness'].setValue(4)
    select(B())                                  # before the slider change has gone through
    check('rope: a change still waiting goes to the right one', get(A(), 'thickness') == 4 and get(B(), 'thickness') == 3)
    cube = cmds.polyCube()[0]
    select(cube)
    win.w['thickness'].setValue(2)
    wait()
    check('rope: other selections are left alone', cmds.ls(selection=True) == [cube] and get(B(), 'thickness') == 2)
    cmds.undo()
    fire('Undo')
    check('rope: sliders follow undo', abs(win.w['thickness'].value() - get(win._target_group(), 'thickness')) < 1e-6,
          str(win.w['thickness'].value()))
    win.target_box.setCurrentIndex(win.target_box.findData(a))
    win._target_chosen()
    check('rope: pick one from the list', win._target == a and win.w['thickness'].value() == 4)
    cmds.file(new=True, force=True)
    fire('NewSceneOpened')
    check('rope: new scene starts clean', win._target is None and len(entries(win)) == 1)
    win.close()
    check('rope: closing stops watching', not jobs)


def test_panels():
    cmds.file(new=True, force=True)
    one, two, three = (cmds.polyCube(w=600, h=300, d=400, name=n)[0] for n in ('one', 'two', 'three'))
    cmds.move(1000, 0, 0, two)
    cmds.move(2000, 0, 0, three)
    win = panelGen_ui.show()
    select(one)
    win._create()
    a = win._target
    win.w['style'].setValue('iron')
    wait()
    first = cmds.exactWorldBoundingBox(cmds.ls(a)[0])
    select(two)
    check('panels: a new object lets go of the last', win._target is None and win.target_box.currentIndex() == 0, win.status.text())
    win.w['style'].setValue('plates')
    wait()
    get = lambda u: panelGen_api.settings(cmds.ls(u, long=True)[0])
    check('panels: so sliders leave the first alone', get(a)['style'] == 'iron')
    win._create()
    b = win._target
    check('panels: both there', a != b and len(entries(win)) == 3 and get(b)['style'] == 'plates' and
          cmds.exactWorldBoundingBox(cmds.ls(a)[0]) == first, str(entries(win)))
    select(cmds.ls(a)[0])
    check('panels: clicking the first loads it', win._target == a and win.w['style'].value() == 'iron')
    select(two)
    check('panels: clicking the second original finds its panels', win._target == b)
    select(two)
    win.w['wear'].setValue(0.5)
    wait()
    check('panels: its original stays selected', cmds.ls(selection=True) == [two] and get(b)['wear'] == 0.5)
    select()
    check('panels: clicking empty space changes nothing', win._target == b)
    select(three)
    win._pick()
    check('panels: Move to selection moves the last one', win._target == b and get(b)['style'] == 'plates' and
          cmds.exactWorldBoundingBox(cmds.ls(b)[0])[0] > 1600 and get(a)['style'] == 'iron', win.status.text())
    cmds.delete(cmds.ls(b)[0])
    win.target_box.opening.emit()
    check('panels: deleted ones leave the list', len(entries(win)) == 2, str(entries(win)))
    select(one + '.f[0]')
    check('panels: picking faces starts something new', win._target is None, win.status.text())
    toy = cmds.polyCube(w=12, h=6, d=8)[0]
    select(toy)
    win._create()
    check('panels: each new object gets its own scale', win.w['scale'].value() < 0.2, win.status.text())
    select(cmds.ls(a)[0])
    select(three)
    win._create()
    check('panels: and back to full size', win.w['scale'].value() == 1.0, win.status.text())
    win.close()
    check('panels: closing stops watching', not jobs)


for test in (test_rope, test_panels):
    try:
        test()
    except Exception:
        check(test.__name__ + ' ran', False, traceback.format_exc())
print('%d/%d passed' % (sum(results), len(results)))
sys.stdout.flush()
os._exit(0 if all(results) else 1)
