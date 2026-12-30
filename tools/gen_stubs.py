#!/usr/bin/env python3
"""Generate stubs for Samsung-framework classes missing on AOSP.

Scans a decoded APK tree, finds referenced Samsung-ish classes that are
not defined in the APK, and emits a stub .smali for each with the exact
method/field signatures seen at call sites and contract-safe defaults
(empty collections/strings, 0/false, receiver for builder-style calls,
new instance for static own-type returns, default-arg pass-through for
getX(key, default) shapes). Listener/AIDL types become interfaces with
concrete default methods; $Stub types extend Binder; enum-annotation
types become real enums.

Usage: gen_stubs.py <decoded-dir> <stub-output-dir>
"""
import collections
import os
import re
import shutil
import sys

ROOT, OUT = sys.argv[1], sys.argv[2]

defined = {}
methods = collections.defaultdict(set)   # cls -> {(kind,name,params,ret)}
fields = collections.defaultdict(set)    # cls -> {(op,name,type)}
refs = collections.defaultdict(set)
impl_by = collections.defaultdict(set)
extends_by = collections.defaultdict(set)
instantiated = set()
annotation_classes = set()
annotation_elements = collections.defaultdict(dict)
enum_constants = collections.defaultdict(set)

INVOKE = re.compile(
    r'invoke-(static|virtual|direct|super|interface)(?:/range)? '
    r'\{[^}]*\}, (L[\w/$]+;)->([\w$<>]+)\(([^)]*)\)([\w/\[;$]+)')
FIELD = re.compile(
    r'\b([is](?:get|put)(?:-\w+)?) [vp]\d+(?:, [vp]\d+)?, '
    r'(L[\w/$]+;)->([\w$]+):([\w/\[;$]+)')
TYPE = re.compile(r'\bL[\w/$]+;')

for d in sorted(os.listdir(ROOT)):
    if not d.startswith('smali'):
        continue
    for dp, _, fs in os.walk(os.path.join(ROOT, d)):
        for f in fs:
            if not f.endswith('.smali'):
                continue
            t = open(os.path.join(dp, f), errors='ignore').read()
            m = re.search(r'^\.class .*?(L[\w/$]+;)', t, re.M)
            if not m:
                continue
            cur = m.group(1)
            defined[cur] = os.path.join(dp, f)
            sm = re.search(r'^\.super (L[\w/$]+;)', t, re.M)
            if sm:
                refs[sm.group(1)].add(cur)
                extends_by[sm.group(1)].add(cur)
            for im in re.findall(r'^\.implements (L[\w/$]+;)', t, re.M):
                impl_by[im].add(cur)
                refs[im].add(cur)
            for kind, cls, name, params, ret in INVOKE.findall(t):
                methods[cls].add((kind, name, params, ret))
                refs[cls].add(cur)
            for op, cls, name, typ in FIELD.findall(t):
                fields[cls].add((op, name, typ))
                refs[cls].add(cur)
            for cls in TYPE.findall(t):
                refs[cls].add(cur)
            instantiated.update(re.findall(r'new-instance [vp]\d+, (L[\w/$]+;)', t))
            for cls, name in re.findall(r'\.enum (L[\w/$]+;)->([\w$]+):', t):
                enum_constants[cls].add(name)
            # annotation element shapes
            stack = []
            for line in t.splitlines():
                stripped = line.strip()
                indent = len(line) - len(line.lstrip())
                ma = re.match(r'\.(?:annotation \w+|subannotation) (L[\w/$]+;)',
                              stripped)
                me = re.match(r'([\w$]+) = (.*)$', stripped)
                if ma and not me:
                    annotation_classes.add(ma.group(1))
                    stack.append((indent, ma.group(1)))
                    continue
                if stripped in ('.end annotation', '.end subannotation'):
                    if stack:
                        stack.pop()
                    continue
                if me and stack:
                    name, val = me.group(1), me.group(2)
                    owner = stack[-1][1]
                    msub = re.search(r'\.subannotation (L[\w/$]+;)', val)
                    menum = re.search(r'\.enum (L[\w/$]+;)->', val)
                    if msub:
                        annotation_classes.add(msub.group(1))
                        typ = msub.group(1)
                        stack.append((indent, msub.group(1)))
                    elif menum:
                        typ = menum.group(1)
                    elif val.startswith('"'):
                        typ = 'Ljava/lang/String;'
                    elif val in ('true', 'false'):
                        typ = 'Z'
                    elif re.fullmatch(r'-?\d+', val):
                        typ = 'I'
                    elif re.fullmatch(r'-?\d+L', val):
                        typ = 'J'
                    elif val.startswith('{'):
                        typ = '[Ljava/lang/String;'
                    else:
                        typ = 'Ljava/lang/String;'
                    annotation_elements[owner].setdefault(name, typ)


def samsungish(c):
    return (c.startswith(('Lcom/samsung/', 'Lcom/sec/',
                          'Lcom/android/extensions/'))
            or (c.startswith('Landroid/') and ('/Sem' in c or '$Sem' in c)))


missing = sorted(c for c in refs if c not in defined and samsungish(c))
# $Stub stubs implement their parent AIDL interface, which may itself be
# unreferenced in the original APK; generate it too.
for c in list(missing):
    if c.endswith('$Stub;'):
        parent = c[:-len('$Stub;')] + ';'
        if parent not in defined and parent not in missing:
            missing.append(parent)
missing.sort()
print(f'defined={len(defined)} missing-samsung={len(missing)}')
for c in missing:
    print(' stub', c, 'refs', len(refs[c]),
          'methods', len(methods[c]), 'fields', len(fields[c]))


def parse_params(params):
    out, i = [], 0
    while i < len(params):
        if params[i] == '[':
            j = i
            while params[j] == '[':
                j += 1
            j = params.index(';', j) + 1 if params[j] == 'L' else j + 1
            out.append(params[i:j]); i = j
        elif params[i] == 'L':
            j = params.index(';', i) + 1
            out.append(params[i:j]); i = j
        else:
            out.append(params[i]); i += 1
    return out


def param_reg(types, is_static, idx):
    r = 0 if is_static else 1
    for t in types[:idx]:
        r += 2 if t in 'JD' else 1
    return f'p{r}'


COLLECTIONS = {
    'Ljava/util/List;': 'Ljava/util/ArrayList;',
    'Ljava/util/ArrayList;': 'Ljava/util/ArrayList;',
    'Ljava/util/Collection;': 'Ljava/util/ArrayList;',
    'Ljava/util/Set;': 'Ljava/util/HashSet;',
    'Ljava/util/HashSet;': 'Ljava/util/HashSet;',
    'Ljava/util/Map;': 'Ljava/util/HashMap;',
    'Ljava/util/HashMap;': 'Ljava/util/HashMap;',
    'Ljava/util/concurrent/ConcurrentMap;':
        'Ljava/util/concurrent/ConcurrentHashMap;',
}


def default_body(cls, name, params, ret, is_static, is_interface=False):
    """Smali body (without .method/.locals) returning a safe default."""
    types = parse_params(params)
    if ret == 'V':
        return '    return-void\n'
    if ret in 'JD':
        return '    const-wide/16 v0, 0x0\n    return-wide v0\n'
    if ret in 'ZBC SIF'.replace(' ', ''):
        return '    const/4 v0, 0x0\n    return v0\n'
    # object / array returns
    # getX(key, default) pass-through: last param type == return type and
    # there is an earlier key-ish param
    if (len(types) >= 2 and types[-1] == ret
            and ret in ('Ljava/lang/String;', 'Ljava/lang/CharSequence;')
            and name.startswith(('get', 'opt'))):
        return f'    return-object {param_reg(types, is_static, len(types)-1)}\n'
    if ret in ('Ljava/lang/String;', 'Ljava/lang/CharSequence;'):
        return '    const-string v0, ""\n    return-object v0\n'
    if ret.startswith('['):
        return (f'    const/4 v0, 0x0\n    new-array v0, v0, {ret}\n'
                '    return-object v0\n')
    if ret == 'Ljava/util/Optional;':
        return ('    invoke-static {}, Ljava/util/Optional;->empty()'
                'Ljava/util/Optional;\n    move-result-object v0\n'
                '    return-object v0\n')
    if ret in COLLECTIONS:
        impl = COLLECTIONS[ret]
        return (f'    new-instance v0, {impl}\n'
                f'    invoke-direct {{v0}}, {impl}-><init>()V\n'
                '    return-object v0\n')
    if ret == cls:
        if not is_static and not is_interface:
            return '    return-object p0\n'
        if cls not in annotation_classes:
            return (f'    new-instance v0, {cls}\n'
                    f'    invoke-direct {{v0}}, {cls}-><init>()V\n'
                    '    return-object v0\n')
    if ret == 'Landroid/os/IBinder;' and not is_static and not is_interface:
        return '    return-object p0\n'
    return '    const/4 v0, 0x0\n    return-object v0\n'


def super_for(cls):
    name = cls.rsplit('/', 1)[-1].rstrip(';')
    if name.endswith('$Stub'):
        return 'Landroid/os/Binder;'
    if cls.endswith('AppFunctionService;'):
        return 'Landroid/app/Service;'
    if name.endswith('Exception'):
        return 'Ljava/lang/Exception;'
    if name.endswith('Error'):
        return 'Ljava/lang/Error;'
    if name.endswith('PopupWindow'):
        return 'Landroid/widget/PopupWindow;'
    if name.endswith('Activity'):
        return 'Landroid/app/Activity;'
    if name.endswith('Service') and extends_by.get(cls):
        return 'Landroid/app/Service;'
    if name.endswith(('View', 'Layout', 'TextView', 'Button', 'ImageView',
                      'EditText')) and extends_by.get(cls):
        return 'Landroid/view/View;'
    return 'Ljava/lang/Object;'


def super_ctor(cls, sup, params):
    types = parse_params(params)
    if sup == 'Landroid/view/View;':
        if 'Landroid/content/Context;' in types and \
                'Landroid/util/AttributeSet;' in types:
            i, j = types.index('Landroid/content/Context;'), \
                types.index('Landroid/util/AttributeSet;')
            return (f'    invoke-direct {{p0, {param_reg(types, False, i)}, '
                    f'{param_reg(types, False, j)}}}, {sup}-><init>'
                    '(Landroid/content/Context;Landroid/util/AttributeSet;)V\n')
        if 'Landroid/content/Context;' in types:
            i = types.index('Landroid/content/Context;')
            return (f'    invoke-direct {{p0, {param_reg(types, False, i)}}}, '
                    f'{sup}-><init>(Landroid/content/Context;)V\n')
        return ('    const/4 v0, 0x0\n'
                f'    invoke-direct {{p0, v0}}, {sup}-><init>'
                '(Landroid/content/Context;)V\n')
    if sup in ('Ljava/lang/Exception;', 'Ljava/lang/Error;') and \
            'Ljava/lang/String;' in types:
        i = types.index('Ljava/lang/String;')
        return (f'    invoke-direct {{p0, {param_reg(types, False, i)}}}, '
                f'{sup}-><init>(Ljava/lang/String;)V\n')
    if sup == 'Landroid/widget/PopupWindow;' and \
            'Landroid/content/Context;' in types:
        i = types.index('Landroid/content/Context;')
        return (f'    invoke-direct {{p0, {param_reg(types, False, i)}}}, '
                f'{sup}-><init>(Landroid/content/Context;)V\n')
    return f'    invoke-direct {{p0}}, {sup}-><init>()V\n'


if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

for cls in missing:
    path = os.path.join(OUT, cls[1:-1] + '.smali')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ms = methods[cls]
    fs = fields[cls]
    is_annotation = cls in annotation_classes
    is_enum = bool(enum_constants.get(cls)) and not is_annotation
    has_ctor = any(n == '<init>' for _, n, _, _ in ms)
    is_interface = (not is_annotation and not is_enum and not has_ctor
                    and cls not in instantiated
                    and bool(impl_by.get(cls)))
    # AIDL interfaces: no impl in app but $Stub sibling / asInterface shape
    if (not is_interface and not has_ctor and cls not in instantiated
            and not extends_by.get(cls)
            and any(k == 'interface' for k, *_ in ms)):
        is_interface = True
    # AIDL parent interface of a $Stub stub
    if (not has_ctor and cls not in instantiated
            and cls[:-1] + '$Stub;' in missing):
        is_interface = True

    out = []
    if is_annotation:
        out.append(f'.class public interface abstract annotation {cls}\n'
                   '.super Ljava/lang/Object;\n'
                   '.implements Ljava/lang/annotation/Annotation;\n')
        for ename, etyp in sorted(annotation_elements[cls].items()):
            out.append(f'\n.method public abstract {ename}(){etyp}\n'
                       '.end method\n')
        open(path, 'w').write(''.join(out))
        continue

    if is_enum:
        consts = sorted(enum_constants[cls] |
                        {n for op, n, t in fs if t == cls and op == 'sget-object'})
        out.append(f'.class public final enum {cls}\n'
                   f'.super Ljava/lang/Enum;\n'
                   '.annotation system Ldalvik/annotation/Signature;\n'
                   f'    value = {{\n        "Ljava/lang/Enum<",\n'
                   f'        "{cls}",\n        ">;"\n    }}\n'
                   '.end annotation\n')
        for c in consts:
            out.append(f'\n.field public static final enum {c}:{cls}\n')
        out.append(f'\n.field private static final synthetic $VALUES:[{cls}\n')
        out.append('\n.method static constructor <clinit>()V\n    .locals 3\n')
        for i, c in enumerate(consts):
            out.append(f'    new-instance v0, {cls}\n'
                       f'    const-string v1, "{c}"\n'
                       f'    const/4 v2, {hex(i)}\n'
                       f'    invoke-direct {{v0, v1, v2}}, {cls}-><init>'
                       '(Ljava/lang/String;I)V\n'
                       f'    sput-object v0, {cls}->{c}:{cls}\n')
        out.append(f'    const/4 v0, {hex(len(consts))}\n'
                   f'    new-array v0, v0, [{cls}\n')
        for i, c in enumerate(consts):
            out.append(f'    const/4 v1, {hex(i)}\n'
                       f'    sget-object v2, {cls}->{c}:{cls}\n'
                       '    aput-object v2, v0, v1\n')
        out.append(f'    sput-object v0, {cls}->$VALUES:[{cls}\n'
                   '    return-void\n.end method\n')
        out.append(f'\n.method private constructor <init>'
                   '(Ljava/lang/String;I)V\n    .locals 0\n'
                   '    invoke-direct {p0, p1, p2}, Ljava/lang/Enum;'
                   '-><init>(Ljava/lang/String;I)V\n'
                   '    return-void\n.end method\n')
        out.append(f'\n.method public static values()[{cls}\n    .locals 1\n'
                   f'    sget-object v0, {cls}->$VALUES:[{cls}\n'
                   f'    invoke-virtual {{v0}}, [Ljava/lang/Object;'
                   '->clone()Ljava/lang/Object;\n'
                   '    move-result-object v0\n'
                   f'    check-cast v0, [{cls}\n'
                   '    return-object v0\n.end method\n')
        out.append(f'\n.method public static valueOf(Ljava/lang/String;){cls}\n'
                   '    .locals 1\n'
                   f'    const-class v0, {cls}\n'
                   '    invoke-static {v0, p0}, Ljava/lang/Enum;->valueOf'
                   '(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;\n'
                   '    move-result-object v0\n'
                   f'    check-cast v0, {cls}\n'
                   '    return-object v0\n.end method\n')
        # any other collected methods/fields
        seen = {('<init>', 'Ljava/lang/String;I', 'V'),
                ('values', '', f'[{cls}'),
                ('valueOf', 'Ljava/lang/String;', cls)}
        for kind, name, params, ret in sorted(ms):
            if (name, params, ret) in seen or name == '<clinit>':
                continue
            seen.add((name, params, ret))
            is_static = kind == 'static'
            mod = 'public static' if is_static else 'public'
            out.append(f'\n.method {mod} {name}({params}){ret}\n'
                       '    .locals 2\n'
                       + default_body(cls, name, params, ret, is_static)
                       + '.end method\n')
        open(path, 'w').write(''.join(out))
        continue

    sup = super_for(cls)
    if is_interface:
        out.append(f'.class public interface abstract {cls}\n'
                   '.super Ljava/lang/Object;\n')
    else:
        out.append(f'.class public {cls}\n.super {sup}\n')
        if cls.endswith('$Stub;'):
            parent = cls[:-len('$Stub;')] + ';'
            if parent in missing or parent in defined:
                out.append(f'.implements {parent}\n')
                out.append('.implements Landroid/os/IInterface;\n')

    # fields (dedupe by name; keep first type seen, prefer non-final if put)
    field_types = {}
    field_put = set()
    for op, name, typ in fs:
        field_types.setdefault(name, typ)
        if 'put' in op:
            field_put.add(name)
    static_fields = {n for op, n, t in fs if op.startswith('s')}
    clinit_lines = []
    for name, typ in sorted(field_types.items()):
        is_static = name in static_fields
        mod = 'public static' if is_static else 'public'
        if is_interface:
            mod = 'public static final'
            is_static = True
        out.append(f'\n.field {mod} {name}:{typ}\n')
        if is_static:
            if typ == cls and not is_interface:
                clinit_lines.append(
                    f'    new-instance v0, {cls}\n'
                    f'    invoke-direct {{v0}}, {cls}-><init>()V\n'
                    f'    sput-object v0, {cls}->{name}:{typ}\n')
            elif typ.startswith('['):
                clinit_lines.append(
                    '    const/4 v0, 0x0\n'
                    f'    new-array v0, v0, {typ}\n'
                    f'    sput-object v0, {cls}->{name}:{typ}\n')
            elif typ in COLLECTIONS:
                impl = COLLECTIONS[typ]
                clinit_lines.append(
                    f'    new-instance v0, {impl}\n'
                    f'    invoke-direct {{v0}}, {impl}-><init>()V\n'
                    f'    sput-object v0, {cls}->{name}:{typ}\n')
            elif typ == 'Ljava/lang/String;':
                clinit_lines.append(
                    '    const-string v0, ""\n'
                    f'    sput-object v0, {cls}->{name}:{typ}\n')
    if clinit_lines:
        out.append('\n.method static constructor <clinit>()V\n'
                   '    .locals 1\n' + ''.join(clinit_lines) +
                   '    return-void\n.end method\n')

    seen = set()
    ctors = sorted({p for _, n, p, _ in ms if n == '<init>'})
    if not is_interface and '' not in ctors:
        ctors.append('')
    for params in ctors:
        if is_interface:
            break
        out.append(f'\n.method public constructor <init>({params})V\n'
                   '    .locals 1\n'
                   + super_ctor(cls, sup, params)
                   + '    return-void\n.end method\n')
        seen.add(('<init>', params, 'V'))

    # Service stubs must implement onBind
    extra = []
    if sup == 'Landroid/app/Service;' and not any(
            n == 'onBind' for _, n, _, _ in ms):
        extra.append(('virtual', 'onBind', 'Landroid/content/Intent;',
                      'Landroid/os/IBinder;'))
    if cls.endswith('$Stub;'):
        parent = cls[:-len('$Stub;')] + ';'
        if not any(n == 'asInterface' for _, n, _, _ in ms):
            extra.append(('static', 'asInterface', 'Landroid/os/IBinder;',
                          parent))
        if not any(n == 'asBinder' for _, n, _, _ in ms):
            extra.append(('virtual', 'asBinder', '', 'Landroid/os/IBinder;'))

    for kind, name, params, ret in sorted(ms) + extra:
        if (name, params, ret) in seen or name in ('<init>', '<clinit>'):
            continue
        seen.add((name, params, ret))
        is_static = kind == 'static'
        if is_interface:
            if is_static:
                mod = 'public static'
                body = default_body(cls, name, params, ret, True, True)
                out.append(f'\n.method {mod} {name}({params}){ret}\n'
                           '    .locals 2\n' + body + '.end method\n')
            else:
                out.append(f'\n.method public {name}({params}){ret}\n'
                           '    .locals 2\n'
                           + default_body(cls, name, params, ret, False, True)
                           + '.end method\n')
        else:
            mod = 'public static' if is_static else 'public'
            out.append(f'\n.method {mod} {name}({params}){ret}\n'
                       '    .locals 2\n'
                       + default_body(cls, name, params, ret, is_static)
                       + '.end method\n')
    open(path, 'w').write(''.join(out))

print('stubs written to', OUT)
