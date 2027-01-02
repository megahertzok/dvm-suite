"""Comment-preserving access to DVM's YAML files.

DVM configs are nested maps of scalars with a comment above each setting. That
is enough to draw a form for every setting, with the comment as its help text,
and to change one value without touching the rest of the file. Settings inside
YAML lists are left to the raw editor.
"""
import re

LINE = re.compile(r'^(\s*)([A-Za-z_][\w]*):(?:\s+(.*?))?\s*$')
SECRET = re.compile(r'password|presharedkey|token', re.I)


def _split_comment(v):
    """Split 'value # comment' without breaking quoted strings."""
    q = None
    for i, c in enumerate(v):
        if q:
            if c == q:
                q = None
        elif c in '"\'':
            q = c
        elif c == '#' and (i == 0 or v[i - 1] in ' \t'):
            return v[:i].rstrip(), v[i:]
    return v.rstrip(), ''


def _typed(raw):
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in '"\'':
        return raw[1:-1], 'text'
    if raw in ('true', 'false'):
        return raw == 'true', 'bool'
    if re.fullmatch(r'-?\d+', raw) and not re.fullmatch(r'0\d+', raw):
        return int(raw), 'int'
    if re.fullmatch(r'-?\d+\.\d+', raw):
        return float(raw), 'float'
    return raw, 'text'


def parse(text):
    """Return an ordered list of settings found in the file."""
    out, stack, help_, list_indent = [], [], [], None
    for n, line in enumerate(text.split('\n')):
        s = line.strip()
        if not s:
            help_ = []
            continue
        indent = len(line) - len(line.lstrip(' '))
        if s.startswith('#'):
            t = s.lstrip('#').strip()
            if t:
                help_.append(t)
            continue
        if s.startswith('- ') or s == '-':
            if list_indent is None or indent < list_indent:
                list_indent = indent
            help_ = []
            continue
        if list_indent is not None:
            if indent > list_indent:
                help_ = []
                continue
            list_indent = None
        m = LINE.match(line)
        if not m:
            help_ = []
            continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        path = [k for _, k in stack] + [m.group(2)]
        raw, trail = _split_comment(m.group(3) or '')
        hint = ' '.join(help_)
        if trail:
            hint = (hint + ' ' + trail.lstrip('# ')).strip()
        help_ = []
        if raw == '' or raw.startswith(('&', '*', '[', '{', '|', '>')):
            stack.append((indent, m.group(2)))
            out.append(dict(path='.'.join(path), line=n, kind='section', help=hint, indent=indent))
            continue
        value, kind = _typed(raw)
        out.append(dict(path='.'.join(path), line=n, kind=kind, value=value, help=hint,
                        secret=bool(SECRET.search(m.group(2))) and kind == 'text', indent=indent))
    return out


def get(text, path, default=None):
    for s in parse(text):
        if s['path'] == path and s['kind'] != 'section':
            return s['value']
    return default


def _render(value, old):
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    value = str(value)
    if any(ord(c) < 32 for c in value) or '"' in value or '\\' in value:
        raise ValueError('Text settings cannot contain quotes, backslashes or line breaks.')
    if re.fullmatch(r'[A-Za-z0-9_./:-]+', value) and not old.startswith('"') and ': ' not in value:
        return value
    return '"%s"' % value


def set_many(text, changes, create=False):
    """Apply {path: value}. Unknown paths raise, or are added if create is set."""
    for path, value in changes.items():
        items = parse(text)
        hit = next((s for s in items if s['path'] == path), None)
        lines = text.split('\n')
        if hit is None:
            parent, _, key = path.rpartition('.')
            p = next((s for s in items if s['path'] == parent and s['kind'] == 'section'), None)
            if not create or p is None or not re.fullmatch(r'\w+', key):
                raise KeyError('No such setting: ' + path)
            kid = next((s for s in items if s['path'].startswith(parent + '.')), None)
            pad = ' ' * (kid['indent'] if kid else p['indent'] + 4)
            lines.insert(p['line'] + 1, '%s%s: %s' % (pad, key, _render(value, '')))
        else:
            if hit['kind'] == 'section':
                raise KeyError(path + ' is a section, not a setting')
            want = hit['kind']
            if want == 'bool' and not isinstance(value, bool):
                raise ValueError(path + ' must be on or off')
            if want == 'int' and (isinstance(value, bool) or not isinstance(value, int)):
                if not (isinstance(value, str) and re.fullmatch(r'[0-9A-Fa-f]+', value)) and not isinstance(value, float):
                    raise ValueError(path + ' must be a whole number')
            if want == 'float' and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ValueError(path + ' must be a number')
            m = re.match(r'^(\s*\w+:\s+)(.*)$', lines[hit['line']])
            old, trail = _split_comment(m.group(2))
            lines[hit['line']] = m.group(1) + _render(value, old) + (' ' + trail if trail else '')
        text = '\n'.join(lines)
    return text


def ensure_section(text, path):
    """Add an empty section (a mapping with nothing in it yet) under its parent, if it is not there."""
    items = parse(text)
    if any(s['path'] == path and s['kind'] == 'section' for s in items):
        return text
    parent, _, key = path.rpartition('.')
    p = next((s for s in items if s['path'] == parent and s['kind'] == 'section'), None)
    if p is None or not re.fullmatch(r'\w+', key):
        raise KeyError('No such section: ' + parent)
    kid = next((s for s in items if s['path'].startswith(parent + '.')), None)
    pad = ' ' * (kid['indent'] if kid else p['indent'] + 4)
    lines = text.split('\n')
    lines.insert(p['line'] + 1, pad + key + ':')
    return '\n'.join(lines)


def check(text):
    """Cheap sanity check for the raw editor. Returns an error string or None."""
    for n, line in enumerate(text.split('\n'), 1):
        if re.match(r'^ *\t', line):
            return 'Line %d is indented with a tab. YAML needs spaces.' % n
        if line.strip() and not line.lstrip().startswith(('#', '-')) and ':' not in line:
            return 'Line %d has no "name: value" on it.' % n
    return None
