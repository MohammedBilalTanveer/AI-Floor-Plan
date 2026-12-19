import json,sys,statistics as st,collections
def load(p):
    d={}
    for l in open(p):
        l=l.strip()
        if not l.startswith('{'): continue
        try: r=json.loads(l)
        except: continue
        d[r['case_id']]=r
    return d
b=load(sys.argv[1]); a=load(sys.argv[2])
def grp(cid):
    if cid.startswith('A1'):
        return 'A1-'+cid.split('-')[4]
    if 'TWN' in cid: return 'twin'
    return 'multi'
def pct(xs,p):
    xs=sorted(xs); 
    return xs[min(len(xs)-1,int(round(p/100*(len(xs)-1))))] if xs else None
rows=collections.defaultdict(lambda: collections.defaultdict(list))
for cid in b:
    if cid not in a: continue
    g=grp(cid)
    for tag,r in (('b',b[cid]),('a',a[cid])):
        R=rows[g]
        R[tag+'n'].append(1)
        ok=r.get('candidates',0)>0
        R[tag+'ok'].append(ok)
        R[tag+'t'].append(r['seconds'])
        if ok:
            s=r.get('selected') or {}
            R[tag+'valid'].append(bool(r.get('valid')))
            if r.get('score') is not None: R[tag+'score'].append(r['score'])
            if 'exact' in s: R[tag+'exact'].append(s['exact'])
            for k in ('main_entrance','kitchen','master_bedroom'):
                if k in s: R[tag+k].append(s[k]=='exact')
print('group n | plans b/a | valid b/a | score b/a | exact-anchors b/a | entr/kit/mst exact% b | a | P50 b/a | P95 b/a')
for g in sorted(rows):
    R=rows[g]; f=lambda k: (sum(R[k])/len(R[k])*100 if R[k] else float('nan'))
    m=lambda k: (st.mean(R[k]) if R[k] else float('nan'))
    print(f"{g:7} {len(R['bn']):3} | {sum(R['bok'])}/{sum(R['aok'])} | {sum(R['bvalid'])}/{sum(R['avalid'])} | {m('bscore'):.1f}/{m('ascore'):.1f} | {m('bexact'):.2f}/{m('aexact'):.2f} | {f('bmain_entrance'):.0f}/{f('bkitchen'):.0f}/{f('bmaster_bedroom'):.0f} | {f('amain_entrance'):.0f}/{f('akitchen'):.0f}/{f('amaster_bedroom'):.0f} | {pct(R['bt'],50):.1f}/{pct(R['at'],50):.1f} | {pct(R['bt'],95):.1f}/{pct(R['at'],95):.1f}")
# per-case regressions
reg=[];imp=[]
for cid in b:
    if cid not in a: continue
    x,y=b[cid],a[cid]
    if (x.get('candidates',0)>0)!=(y.get('candidates',0)>0): print('PLAN CHANGE',cid,x.get('candidates'),y.get('candidates'),y.get('infeasible'))
    ex=(x.get('selected') or {}).get('exact'); ey=(y.get('selected') or {}).get('exact')
    if ex is not None and ey is not None:
        if ey<ex: reg.append((cid,ex,ey,x.get('score'),y.get('score')))
        if ey>ex: imp.append(cid)
print('exact improved',len(imp),'regressed',len(reg))
for r in reg: print(' REG',r)
