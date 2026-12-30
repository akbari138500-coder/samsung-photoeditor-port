#!/usr/bin/env python3
"""Closure check on a patched decoded tree: fail if any Samsung-framework
class reference, sem* method/field access on android.* classes, or SEM_*
field read remains unresolved."""
import collections
import os
import re
import sys

root = sys.argv[1]
defined = {}
refs = collections.defaultdict(set)
problems = []

for d in sorted(os.listdir(root)):
    if not d.startswith('smali'):
        continue
    for dp, _, fs in os.walk(os.path.join(root, d)):
        for f in fs:
            if not f.endswith('.smali'):
                continue
            p = os.path.join(dp, f)
            t = open(p, errors='ignore').read()
            m = re.search(r'^\.class .*?(L[\w/$]+;)', t, re.M)
            if not m:
                continue
            cur = m.group(1)
            defined[cur] = p
            for cls in re.findall(r'\bL[\w/$]+;', t):
                refs[cls].add(cur)
            for cls, name in re.findall(
                    r'invoke-\w+(?:/range)? \{[^}]*\}, '
                    r'(Landroid/[\w/$]+;)->(sem\w+)\(', t):
                problems.append(f'sem method remains: {cur} -> {cls}->{name}')
            for cls, name in re.findall(
                    r'\b[is](?:get|put)(?:-\w+)? [vp]\d+(?:, [vp]\d+)?, '
                    r'(Landroid/[\w/$]+;)->(sem[A-Z]\w*|SEM\w*):', t):
                problems.append(f'sem field remains: {cur} -> {cls}->{name}')


def samsungish(c):
    return (c.startswith(('Lcom/samsung/', 'Lcom/sec/',
                          'Lcom/android/extensions/'))
            or (c.startswith('Landroid/') and ('/Sem' in c or '$Sem' in c)))


missing = sorted(c for c in refs if c not in defined and samsungish(c))
for c in missing:
    problems.append(f'missing Samsung class: {c} '
                    f'(referenced by {len(refs[c])} classes)')

print(f'defined={len(defined)} referenced={len(refs)} '
      f'missing-samsung={len(missing)} problems={len(problems)}')
for p in problems[:100]:
    print('FAIL', p)
sys.exit(1 if problems else 0)
