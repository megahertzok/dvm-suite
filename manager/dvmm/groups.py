"""Groups for radios, talkgroups and voice keys.

A group is a name in a tree: a group can sit inside another. An item can carry any
number of groups. DVM's own files have no room for this, so it lives in manager.json,
keyed by the item's identity: a radio ID, "tgid:slot", or "TEK:keyid".
"""
import re, secrets
from .base import UserError

KINDS = ('radios', 'talkgroups', 'keys')


class Groups:
    def __init__(self, app):
        self.app = app

    def _g(self, kind):
        return self.app.settings.setdefault('groups', {}).setdefault(kind, [])

    def _m(self, kind):
        return self.app.settings.setdefault('members', {}).setdefault(kind, {})

    @staticmethod
    def check(kind):
        if kind not in KINDS:
            raise UserError('Unknown kind of group.')
        return kind

    def all(self):
        return dict(groups={k: self.tree(k) for k in KINDS}, members={k: dict(self._m(k)) for k in KINDS})

    def tree(self, kind):
        """The groups in display order, parents before children, each with its depth."""
        by_parent = {}
        for g in self._g(kind):
            by_parent.setdefault(g.get('parent') or '', []).append(g)
        out = []

        def walk(parent, depth):
            for g in sorted(by_parent.get(parent, []), key=lambda x: x['name'].lower()):
                out.append(dict(g, depth=depth, count=sum(1 for v in self._m(kind).values() if g['id'] in v)))
                walk(g['id'], depth + 1)
        walk('', 0)
        return out

    def descendants(self, kind, gid):
        """The group and everything inside it."""
        out, todo = set(), [gid]
        while todo:
            x = todo.pop()
            if x in out:
                continue
            out.add(x)
            todo += [g['id'] for g in self._g(kind) if g.get('parent') == x]
        return out

    def save(self, d):
        kind = self.check(d.get('kind'))
        name = str(d.get('name') or '').strip()
        if not re.fullmatch(r'[^\x00-\x1f]{1,32}', name):
            raise UserError('A group name is 1 to 32 characters.')
        gs = self._g(kind)
        gid, parent = str(d.get('id') or ''), str(d.get('parent') or '')
        if parent and not any(g['id'] == parent for g in gs):
            raise UserError('That parent group does not exist.')
        if gid and parent in self.descendants(kind, gid):
            raise UserError('A group cannot sit inside itself.')
        if any(g['name'].lower() == name.lower() and g['id'] != gid and (g.get('parent') or '') == parent for g in gs):
            raise UserError('There is already a group called %s there.' % name)
        with self.app.lock:
            g = next((g for g in gs if g['id'] == gid), None)
            if g:
                g.update(name=name, parent=parent)
            else:
                gid = secrets.token_hex(3)
                gs.append(dict(id=gid, name=name, parent=parent))
            self.app.save_settings()
        return dict(id=gid)

    def delete(self, kind, gid):
        kind = self.check(kind)
        gone = self.descendants(kind, gid)
        with self.app.lock:
            self.app.settings['groups'][kind] = [g for g in self._g(kind) if g['id'] not in gone]
            m = self._m(kind)
            for k in list(m):
                m[k] = [x for x in m[k] if x not in gone]
                if not m[k]:
                    del m[k]
            self.app.save_settings()

    def assign(self, kind, items, add=(), remove=()):
        kind = self.check(kind)
        known = {g['id'] for g in self._g(kind)}
        add, remove = [x for x in add if x in known], [x for x in remove if x in known]
        with self.app.lock:
            m = self._m(kind)
            for item in items:
                item = str(item)
                cur = [x for x in m.get(item, []) if x in known and x not in remove]
                cur += [x for x in add if x not in cur]
                if cur:
                    m[item] = cur
                else:
                    m.pop(item, None)
            self.app.save_settings()

    def of(self, kind, item):
        return list(self._m(kind).get(str(item), []))

    def drop(self, kind, item):
        """An item was deleted."""
        m = self._m(kind)
        if str(item) in m:
            del m[str(item)]
            self.app.save_settings()
