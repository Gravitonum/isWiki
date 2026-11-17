import os, re
docs = r'E:\Projects\isWiki\docs'
existing = set()
for r,d,f in os.walk(docs):
    for x in f:
        if x.endswith('.md'):
            existing.add(os.path.relpath(os.path.join(r,x), docs).replace(chr(92),'/'))
print('Files:', len(existing))
broken = []
fc = 0
for r,d,f in os.walk(docs):
    for x in f:
        if x.endswith('.md'):
            fp = os.path.join(r,x)
            rf = os.path.relpath(fp, docs).replace(chr(92),'/')
            fc += 1
            c = open(fp, encoding='utf-8').read()
            def ck(m, rf=rf):
                t = m.group(2)
                if t.startswith('http') or t.startswith('#') or 'mailto' in t: return m.group(0)
                cr = os.path.dirname(rf)
                res = os.path.normpath(os.path.join(cr,t)).replace(chr(92),'/')
                if res not in existing:
                    bn = os.path.basename(res).lower()
                    can = [y for y in existing if os.path.basename(y).lower()==bn]
                    if len(can)>=1:
                        broken.append({'from':rf, 'bad':t, 'good':can[0], 'bn':bn})
                        return m.group(1)+'('+can[0]+')'
                    else:
                        broken.append({'from':rf, 'bad':t, 'good':None, 'bn':bn})
                return m.group(0)
            nc = re.sub(r'\[([^\]]*)\]\(([^)]+\.md)\)', ck, c, flags=re.M|re.S)
            if nc != c:
                open(fp,'w',encoding='utf-8').write(nc)
print('Checked:', fc)
print('Broken:', len(broken))
seen = set()
for b in sorted(broken, key=lambda x:x['bn']):
    k = (b['bn'], b['from'][:30])
    if k not in seen:
        seen.add(k)
        print(f"  '{b['bn']}' missing from {k[1]}... good={b['good']}")
