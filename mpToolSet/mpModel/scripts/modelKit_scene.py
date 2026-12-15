"""modelKit_scene -- keeps a procedural tool's work in the Maya scene.

One SceneTool per tool. It makes the group, remembers the settings and source
on it, gives parts their materials, hides the original and handles undo, so
each tool only has to supply geometry.
"""
import json
import re

import maya.cmds as cmds

import panelGen_api as panels
from panelGen_surface import PanelGenError


class SceneTool(object):

    def __init__(self, name, clean, materials, look, group_name, max_separate=1500):
        """look(part, params) gives a key of materials; group_name(params) names new groups."""
        self.name, self.clean, self.materials, self.look, self.group_name = name, clean, materials, look, group_name
        self.SETTINGS, self.SOURCE, self.HIDDEN, self.PART = (name + x for x in ('Settings', 'Source', 'Hidden', 'Part'))
        self.max_separate = max_separate

    # finding

    def find_group(self, node):
        """The group made by this tool that a node is, or sits inside."""
        path = (cmds.ls(node, long=True) or [''])[0].partition('.')[0]
        while path:
            if cmds.objExists('%s.%s' % (path, self.SETTINGS)):
                return path
            path = path.rpartition('|')[0]
        return None

    def selected_groups(self):
        out = []
        for node in cmds.ls(selection=True, long=True, objectsOnly=True) or []:
            grp = self.find_group(node)
            if grp and grp not in out:
                out.append(grp)
        return out

    def all_groups(self):
        return sorted(cmds.ls('*.' + self.SETTINGS, recursive=True, objectsOnly=True, long=True) or [],
                      key=lambda g: g.rpartition('|')[2].lower())

    def settings(self, grp):
        return self.clean(json.loads(cmds.getAttr('%s.%s' % (grp, self.SETTINGS))))

    def source(self, grp):
        return json.loads(cmds.getAttr('%s.%s' % (grp, self.SOURCE)))

    def children(self, grp):
        """Our own children by part, tagged so renaming them is safe."""
        out = {}
        for node in cmds.listRelatives(grp, children=True, fullPath=True, type='transform') or []:
            if cmds.objExists('%s.%s' % (node, self.PART)):
                out[cmds.getAttr('%s.%s' % (node, self.PART))] = node
        return out

    # making

    def _put(self, node, attr, value):
        if not cmds.objExists('%s.%s' % (node, attr)):
            cmds.addAttr(node, longName=attr, dataType='string')
        cmds.setAttr('%s.%s' % (node, attr), value, type='string')

    def _material(self, look):
        name = '%s_%s_MAT' % (self.name, look)
        sg = name.replace('_MAT', '_SG')
        colour, metal, rough = self.materials[look]
        if not cmds.objExists(name):
            cmds.shadingNode('standardSurface', asShader=True, name=name)
            cmds.setAttr(name + '.baseColor', *colour, type='double3')
            cmds.setAttr(name + '.base', 1.0)
            cmds.setAttr(name + '.metalness', metal)
            cmds.setAttr(name + '.specularRoughness', rough)
            if look == 'glass':
                cmds.setAttr(name + '.transmission', 0.85)
                cmds.setAttr(name + '.thinWalled', True)
            if look == 'lights':
                cmds.setAttr(name + '.emission', 1.5)
                cmds.setAttr(name + '.emissionColor', *colour, type='double3')
        if not cmds.objExists(sg):
            cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=sg)
            cmds.connectAttr(name + '.outColor', sg + '.surfaceShader', force=True)
        return sg

    def _separate(self, mesh, part, grp):
        top = cmds.ls(cmds.createNode('transform', name=part + '_GRP', parent=grp), long=True)[0]
        for k, piece in enumerate(panels._pieces(mesh)):
            node = panels._make_mesh(piece, '%s_%04d_GEO' % (part, k + 1), top)
            cmds.xform(node, pivots=cmds.objectCenter(node, gl=True), worldSpace=True)
        return top

    def _fill(self, grp, params, parts, whole):
        old = self.children(grp)
        ours = ['%s_%s_SG' % (self.name, k) for k in self.materials]
        by_hand = {}                         # materials put on by hand stay
        for part, node in old.items():
            sg = panels._shading_group(node)
            if sg and sg not in ours:
                by_hand[part] = sg
        split = [k for k in parts if params.get('separate') and k not in whole]
        count = sum(int(parts[k].piece.max()) + 1 for k in split)
        if count > self.max_separate:
            raise PanelGenError('That would be %d separate objects. Use fewer pieces, or leave them joined.' % count)
        for node in old.values():            # gone first, so the new ones get their names
            cmds.delete(node)
        for part, mesh in parts.items():
            node = self._separate(mesh, part, grp) if part in split else panels._make_mesh(mesh, part + '_GEO', grp)
            self._put(node, self.PART, part)
            cmds.sets(node, edit=True, forceElement=by_hand.get(part) or self._material(self.look(part, params)))

    def _hide(self, grp, uids, hide):
        """Hide the original, or show it again if it was us that hid it."""
        attr = '%s.%s' % (grp, self.HIDDEN)
        hidden = json.loads(cmds.getAttr(attr) or '[]') if cmds.objExists(attr) else []
        now = []
        for uid in uids if hide else []:
            for node in cmds.ls(uid, long=True) or []:
                if uid in hidden or cmds.getAttr(node + '.visibility'):
                    now.append(uid)
        for uid in set(hidden) | set(now):
            for node in cmds.ls(uid, long=True) or []:
                if cmds.getAttr(node + '.visibility', settable=True):
                    cmds.setAttr(node + '.visibility', uid not in now)
        self._put(grp, self.HIDDEN, json.dumps(now))

    def create(self, params, source, parts, hide=(), whole=('fixings', 'plates')):
        with panels._undo(self.name + ' create'):
            grp = cmds.ls(cmds.createNode('transform', name=self.group_name(params)), long=True)[0]
            try:
                self._fill(grp, params, parts, whole)
                self._hide(grp, hide, bool(hide))
            except Exception:
                cmds.delete(grp)
                raise
            self._put(grp, self.SETTINGS, json.dumps(params, sort_keys=True))
            self._put(grp, self.SOURCE, json.dumps(source, sort_keys=True))
            cmds.select(grp)
        return grp

    def rebuild(self, grp, params, source, parts, hide=(), whole=('fixings', 'plates')):
        was = self.settings(grp)
        picked, start = cmds.ls(selection=True, long=True) or [], grp
        with panels._undo(self.name + ' rebuild'):
            self._fill(grp, params, parts, whole)
            self._hide(grp, hide, bool(hide))
            self._put(grp, self.SETTINGS, json.dumps(params, sort_keys=True))
            self._put(grp, self.SOURCE, json.dumps(source, sort_keys=True))
            # follow the style in the name, unless it has been renamed by hand
            if self.group_name(params) != self.group_name(was) and \
                    re.match(self.group_name(was) + r'\d*$', grp.rpartition('|')[2]):
                uid = cmds.ls(grp, uuid=True)[0]
                cmds.rename(grp, self.group_name(params))
                grp = cmds.ls(uid, long=True)[0]
            panels._reselect(picked, start, grp)
        return grp
