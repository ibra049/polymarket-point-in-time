"""Independent PROTOCOL_A_v1 recompute. Read only explicitly permitted raw inputs."""
import os
for _k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[_k] = '3'
import argparse, calendar, gc, hashlib, json, math, resource, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.special import ndtr
from scipy.stats import norm
pa.set_cpu_count(3)
pa.set_io_thread_count(3)
ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
OUT = ROOT / 'out' / 'expa'
RAW = Path('data/users_v1.3')
PROTOCOL = HERE.parent / 'PROTOCOL_A_v1.md'
SHA = '9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6'
B = 32
KEY = ['wallet','event']
START = time.time()
CODE_COMMIT = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()

def log(s):
    print(time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),s,flush=True)

def guard():
    # macOS reports bytes, Linux KiB. Fail rather than exceed the specified budget.
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if os.uname().sysname != 'Darwin': rss *= 1024
    if rss > 2 * 1024**3: raise MemoryError(f'2 GiB peak RSS guard: {rss}')
    return rss

def check_disk():
    size=sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file())
    if size > 9_000_000_000: raise RuntimeError(f'compute disk guard 9GB: {size}')
    return size

def read(p, columns=None, filters=None):
    table=(pq.ParquetFile(p).read(columns=columns) if filters is None else
           pq.read_table(p,columns=columns,filters=filters,partitioning=None))
    return table.to_pandas(types_mapper=pd.ArrowDtype)

def write(d,p):
    p.parent.mkdir(parents=True,exist_ok=True)
    pq.write_table(pa.Table.from_pandas(d,preserve_index=False),p,compression='zstd')

def save_json(obj,p):
    def clean(x):
        if isinstance(x,dict): return {str(k):clean(v) for k,v in x.items()}
        if isinstance(x,(list,tuple)): return [clean(v) for v in x]
        if isinstance(x,np.ndarray): return clean(x.tolist())
        if isinstance(x,np.generic): return clean(x.item())
        if isinstance(x,float) and not math.isfinite(x): return None
        return x
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(clean(obj),indent=2,sort_keys=True)+'\n')

def stamp():
    assert hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()==SHA
    return {'protocol_sha256':SHA,'code_commit':CODE_COMMIT,
            'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'engine':'pyarrow/pandas offline; DuckDB unavailable',
            'all_random_subsample':'md5(wallet) first hex in 012','random_seed':20261122,'random_draws':500}

class Dimensions:
    def __init__(self):
        cache=OUT/'dimensions_cache.parquet'; manifest=OUT/'dimensions_cache.json'
        if cache.exists() and manifest.exists():
            meta=json.loads(manifest.read_text())
            assert meta['protocol_sha256']==SHA and meta['source_signature']==self.source_signature()
            d=read(cache)
            self.ids=pd.Index(d.prediction_id)
            for name in ['neg','mid']:
                setattr(self,name,d[name].to_numpy(dtype=np.int64))
            for name in ['resolved','binary']:
                setattr(self,name,d[name].to_numpy(dtype=bool))
            self.win=d.win.to_numpy(dtype=np.int8)
            self.exp=d.exp.to_numpy(dtype='datetime64[ns]')
            self.close=d.close.to_numpy(dtype='datetime64[ns]')
            self.cat=d.cat.to_numpy(dtype=str)
            self.metadata=meta['metadata']
            del d; gc.collect(); guard()
            log('loaded isolated metadata cache')
            return
        p=read(RAW/'predictions.parquet',['prediction_id','market_id','n_outcomes','negative_token','winner'])
        p=p.sort_values('prediction_id').reset_index(drop=True)
        self.ids=pd.Index(p.prediction_id)
        self.neg=self.token_indexer(p.negative_token)
        g=p.groupby('market_id',sort=False).agg(n=('prediction_id','size'),nt=('winner','sum'),nn=('winner','count'))
        resolved=(g.n==2)&(g.nt==1)&(g.nn==2)
        self.resolved=p.market_id.map(resolved).fillna(False).to_numpy(dtype=bool)
        self.binary=((p.n_outcomes==2)&p.negative_token.notna()&(self.neg>=0)).to_numpy(dtype=bool)
        # Resolution requires exactly two metadata tokens; C1 entries do not require resolution.
        mids=p.market_id.to_numpy(dtype=np.int64)
        self.win=p.winner.fillna(False).to_numpy(dtype=bool).astype(np.int8)
        self.mid=mids
        m=read(RAW/'markets.parquet',['market_id','category','expiration_time','close_time']).set_index('market_id')
        aligned=m.reindex(mids)
        self.exp=aligned.expiration_time.to_numpy(dtype='datetime64[ns]')
        self.close=aligned.close_time.to_numpy(dtype='datetime64[ns]')
        self.cat=aligned.category.fillna('NULL').to_numpy(dtype=str)
        self.metadata={'missing_negative_token_lookup':int(((p.n_outcomes==2)&p.negative_token.notna()).to_numpy(dtype=bool).sum()-self.binary.sum()),'markets':len(m),'tokens':len(p),'binary_tokens':int(self.binary.sum()),
                       'unresolved_or_unusable_binary_markets':int(len(np.unique(mids[self.binary&~self.resolved])))}
        del p,g,m,aligned
        gc.collect(); guard()

    @staticmethod
    def source_signature():
        return {name:{'size':(RAW/name).stat().st_size,'mtime_ns':(RAW/name).stat().st_mtime_ns}
                for name in ['predictions.parquet','markets.parquet']}

    def save_cache(self):
        d=pd.DataFrame({'prediction_id':self.ids,'neg':self.neg,'mid':self.mid,
                        'resolved':self.resolved,'binary':self.binary,'win':self.win,
                        'exp':self.exp,'close':self.close,'cat':self.cat})
        write(d,OUT/'dimensions_cache.parquet')
        save_json({'protocol_sha256':SHA,'source_signature':self.source_signature(),
                   'metadata':self.metadata},OUT/'dimensions_cache.json')
        del d; gc.collect(); guard()

    def token_indexer(self,values):
        # Arrow hashes strings without Pandas' retained Python-object index engine.
        ids=pa.array(self.ids,type=pa.large_string())
        query=pa.array(values,type=pa.large_string())
        found=pc.fill_null(pc.index_in(query,value_set=ids),-1)
        return found.to_numpy().astype(np.int64,copy=False)

    def fills(self,path,start=None,end=None):
        # Raw winner/outcome/category columns are never read. Only token metadata supplies W.
        cols=['timestamp','market_id','event_id','prediction_id','price','quantity','maker_address','taker_address','taker_bought']
        d=(read(path,cols) if start is None else read(path,cols,filters=[('timestamp','>=',start),('timestamp','<',end)]))
        ix=self.token_indexer(d.prediction_id)
        safe=np.maximum(ix,0)
        ok=(ix>=0)&self.binary[safe]&d.event_id.notna().to_numpy(dtype=bool)&(d.maker_address!=d.taker_address).fillna(False).to_numpy(dtype=bool)
        price=d.price.to_numpy(dtype=float); quantity=d.quantity.to_numpy(dtype=float)
        ok &= (price>0)&(price<1)&(quantity>0)
        # Market IDs are stored VARCHAR in fills and BIGINT in token metadata.
        ok &= pd.to_numeric(d.market_id,errors='coerce').to_numpy(dtype=float)==self.mid[safe]
        d=d.loc[ok].reset_index(drop=True); ix=ix[ok]
        buy=d.taker_bought.to_numpy(dtype=bool)
        d['token']=np.where(buy,ix,self.neg[ix]); d['c']=np.where(buy,d.price,1-d.price)
        d['ix']=ix
        return d

def daily_fill_chunks(path,dim,max_rows=250000):
    """Bound large-day working sets; half-open time windows never split a tie."""
    if pq.ParquetFile(path).metadata.num_rows<=max_rows:
        yield '',dim.fills(path)
        return
    year=int(path.parents[2].name.split('=')[1])
    month=int(path.parents[1].name.split('=')[1])
    day=int(path.parent.name.split('=')[1])
    start=pd.Timestamp(year=year,month=month,day=day,tz='UTC')
    for hour in range(0,24,3):
        lo=start+pd.Timedelta(hours=hour); hi=lo+pd.Timedelta(hours=3)
        yield f'T{hour:02d}',dim.fills(path,lo,hi)

def execution_prints(path,dim,tokens):
    """Filter inside bounded raw chunks, before retaining a day's price prints."""
    pieces=[]
    for _,d in daily_fill_chunks(path,dim):
        keep=d.token.isin(tokens)&(d.quantity*d.c>=5)
        kept=d.loc[keep,['token','timestamp','c']].copy()
        del d; gc.collect()
        # max is associative; do not retain thousands of fills at one second.
        pieces.append(kept.groupby(['token','timestamp'],sort=False).c.max().reset_index())
        del kept; gc.collect(); guard()
    return pd.concat(pieces,ignore_index=True)

def split_write(d,folder,day):
    if d.empty: return
    part=(pd.util.hash_pandas_object(d.wallet,index=False).to_numpy()%B).astype(np.uint8)
    for b in np.unique(part): write(d.loc[part==b],folder/f'b{b:02d}'/f'{day}.parquet')

def aggregate_anchor(d):
    return d.groupby(KEY,sort=False,observed=True).agg(Y=('Y','sum'),Q=('Q','sum'),n=('n','sum'),maker=('maker','sum'),f=('f','min')).reset_index()

def aggregate_entries(d):
    # Daily candidates already pick a token at the earliest second. Global earliest is enough.
    return d.sort_values(['t','token']).drop_duplicates(KEY,keep='first').reset_index(drop=True)

def daily_entries(d):
    entry=d[['taker_address','event_id','timestamp','token','quantity','c']].rename(columns={'taker_address':'wallet','event_id':'event','timestamp':'t'})
    earliest=entry.groupby(KEY,sort=False,observed=True).t.transform('min')
    entry=entry.loc[entry.t==earliest].copy(); entry['qc']=entry.quantity*entry.c
    entry=entry.groupby(KEY+['t','token'],sort=False,observed=True).agg(q=('quantity','sum'),qc=('qc','sum')).reset_index()
    entry=entry.sort_values(['q','token'],ascending=[False,True]).drop_duplicates(KEY)
    entry['c']=entry.qc/entry.q
    return entry[KEY+['t','token','c']]

def compact_month(month,kind):
    src=OUT/'daily'/kind/month
    dest=OUT/'monthly'/kind/month
    for b in range(B):
        paths=sorted((src/f'b{b:02d}').glob('*.parquet'))
        if not paths: continue
        d=pd.concat([read(p) for p in paths],ignore_index=True)
        d=aggregate_anchor(d) if kind=='anchor' else aggregate_entries(d)
        write(d,dest/f'b{b:02d}.parquet')
        del d; gc.collect(); guard()
    if src.exists(): shutil.rmtree(src)  # Only this run's own disposable daily shards.

def build(stage,dim):
    if stage=='pre': years=['2022','2023','2024','2025']
    else:
        assert (HERE/'development_freeze.json').exists(), 'holdout gate requires committed development output'
        freeze=json.loads((HERE/'development_freeze.json').read_text())
        assert freeze['protocol_sha256']==SHA
        # Verify the development output really exists in the committed tree.
        subprocess.run(['git','cat-file','-e','HEAD:polysignal/research/phase1/codex_expA/development_freeze.json'],cwd=ROOT,check=True)
        years=['2026']
    totals={'files':0,'filtered_fills':0,'resolved_fills':0,'stage':stage}
    for year in years:
        for monthpath in sorted((RAW/'trades'/f'year={year}').glob('month=*')):
            month=year+'-'+monthpath.name[-2:]
            marker=OUT/'markers'/f'{month}.json'
            if marker.exists():
                log(f'skip complete month {month}'); continue
            # An interrupted month is rebuilt, never mixed with old daily shards.
            for level in ['daily','monthly']:
                for kind in ['entries','anchor']:
                    partial=OUT/level/kind/month
                    if partial.exists(): shutil.rmtree(partial)
            counts={'files':0,'filtered_fills':0,'resolved_fills':0}
            pnl=[]
            for path in sorted(monthpath.glob('day=*/*.parquet')):
                day=month+'-'+path.parent.name[-2:]
                if stage=='holdout' and day>='2026-03-16': continue
                counts['files']+=1
                for suffix,d in daily_fill_chunks(path,dim):
                    if stage=='holdout': d=d.loc[d.timestamp<pd.Timestamp('2026-03-16',tz='UTC')].copy()
                    counts['filtered_fills']+=len(d)
                    if d.empty: continue
                    # C1: earliest entries on all filtered binary fills, including unresolved markets.
                    entry=daily_entries(d)
                    split_write(entry,OUT/'daily'/'entries'/month,day+suffix)
                    if stage=='pre' and year!='2022':
                        idx=d.ix.to_numpy(dtype=int); resolved=dim.resolved[idx]
                        z=d.loc[resolved].copy(); idx=idx[resolved]
                        counts['resolved_fills']+=len(z)
                        y=np.where(z.taker_bought.to_numpy(dtype=bool),1.,-1.)*z.quantity.to_numpy(dtype=float)*(dim.win[idx]-z.price.to_numpy(dtype=float))
                        a=pd.DataFrame({'wallet':pd.concat([z.taker_address,z.maker_address],ignore_index=True),
                                        'event':pd.concat([z.event_id,z.event_id],ignore_index=True),
                                        'Y':np.r_[y,-y],'Q':np.r_[y*y,y*y], 'n':1,
                                        'maker':np.r_[np.zeros(len(z),dtype=np.int8),np.ones(len(z),dtype=np.int8)],
                                        'f':pd.concat([z.timestamp,z.timestamp],ignore_index=True)})
                        split_write(aggregate_anchor(a),OUT/'daily'/'anchor'/month,day+suffix)
                        if year>='2024':
                            for fold,cut in [(1,'2025-07-01'),(2,'2026-01-01')]:
                                mask=(z.timestamp<pd.Timestamp(cut,tz='UTC')).to_numpy(dtype=bool)&(dim.close[idx]<np.datetime64(cut))
                                if not mask.any(): continue
                                pp=pd.DataFrame({'wallet':pd.concat([z.taker_address.loc[mask],z.maker_address.loc[mask]],ignore_index=True),'y':np.r_[y[mask],-y[mask]]})
                                pp=pp.groupby('wallet',sort=False).y.sum().reset_index(); pp['fold']=fold; pnl.append(pp)
                        del z,a
                    del d,entry; gc.collect(); guard()
            compact_month(month,'entries')
            if stage=='pre': compact_month(month,'anchor')
            if pnl:
                pp=pd.concat(pnl,ignore_index=True).groupby(['wallet','fold'],sort=False).y.sum().reset_index()
                write(pp,OUT/'monthly'/'pnl'/f'{month}.parquet')
            save_json(counts,marker); log(f'built {month}: {counts}; disk={check_disk()} RSS={guard()}')
            del pnl; gc.collect()
    # Global wallet buckets; overwrite only own derived products, never raw inputs.
    for b in range(B):
        files=sorted((OUT/'monthly'/'entries').glob(f'*/b{b:02d}.parquet'))
        if files:
            e=aggregate_entries(pd.concat([read(p) for p in files],ignore_index=True))
            write(e,OUT/'entries'/f'b{b:02d}.parquet'); del e
        if stage=='pre':
            files=sorted((OUT/'monthly'/'anchor').glob(f'*/b{b:02d}.parquet'))
            if files:
                a=aggregate_anchor(pd.concat([read(p) for p in files],ignore_index=True))
                write(a,OUT/'anchor'/f'b{b:02d}.parquet'); del a
        gc.collect(); guard()
    save_json({'stamp':stamp(),'metadata':dim.metadata,'disk_bytes':check_disk()},OUT/f'build_{stage}.json')

def pb_test(c,k):
    c=np.asarray(c,dtype=float); n=len(c); mu=float(c.sum())
    if not n: return (np.nan,np.nan,np.nan,np.nan)
    if n<=2000:
        pmf=np.array([1.])
        for x in c:
            nxt=np.zeros(len(pmf)+1); nxt[:-1]+=pmf*(1-x); nxt[1:]+=pmf*x; pmf=nxt
        # Tail order starts at the far endpoint (rather than 1-CDF).
        plus=math.fsum(pmf[k:][::-1]); minus=math.fsum(pmf[:k+1])
    else:
        v=np.sum(c*(1-c)); sd=math.sqrt(v); gamma=float(np.sum(c*(1-c)*(1-2*c))/sd**3)
        def G(x): return float(np.clip(ndtr(x)+gamma*(1-x*x)*math.exp(-x*x/2)/math.sqrt(2*math.pi)/6,0,1))
        plus=1-G((k-.5-mu)/sd); minus=G((k+.5-mu)/sd)
    return min(1.,plus),min(1.,minus),min(1.,2*min(plus,minus)),(k-mu)/n

def bh(p,q=.1):
    p=np.asarray(p); order=np.argsort(p,kind='stable'); passed=p[order]<=q*np.arange(1,len(p)+1)/len(p) if len(p) else []
    result=np.zeros(len(p),dtype=bool)
    if np.any(passed): result[order[:np.flatnonzero(passed)[-1]+1]]=True
    return result

def anchor():
    summaries=[]
    for path in sorted((OUT/'anchor').glob('*.parquet')):
        a=read(path)
        hs=np.fromiter((int(hashlib.md5((str(w)+'|'+str(e)).encode()).hexdigest()[0],16)<8 for w,e in zip(a.wallet,a.event)),dtype=bool,count=len(a))
        a['q2']=a.Q*a.Q; a['y2']=a.Y*a.Y
        for split,part in [('R',hs),('C',(a.f<pd.Timestamp('2025-07-01',tz='UTC')).to_numpy(dtype=bool))]:
            for j,mask in [(1,part),(2,~part)]:
                s=a.loc[mask].groupby('wallet',sort=False).agg(Y=('Y','sum'),Q=('Q','sum'),q2=('q2','sum'),y2=('y2','sum'),n=('n','sum'),maker=('maker','sum'),events=('event','size')).reset_index()
                s['split']=split; s['part']=j; summaries.append(s)
        del a; gc.collect(); guard()
    s=pd.concat(summaries,ignore_index=True)
    results={}
    for split in ['R','C']:
        ss=s.loc[s.split==split]
        x=ss.loc[ss.part==1].set_index('wallet'); y=ss.loc[ss.part==2].set_index('wallet')
        joint=x.join(y,lsuffix='1',rsuffix='2',how='inner')
        eligible=(joint.events1>=10)&(joint.events2>=10)&(joint.n1>=30)&(joint.n2>=30)&(joint.Q1**2/joint.q21>=5)&(joint.Q2**2/joint.q22>=5)
        full_maker=(joint.maker1+joint.maker2)/(joint.n1+joint.n2)
        z=joint.loc[eligible]
        cells={}
        for alpha in [.05,.025,.01]:
            cutoff=norm.ppf(1-alpha)
            for sens in ['per_fill','per_event','exclude_maker_majority']:
                zz=z if sens!='exclude_maker_majority' else z.loc[full_maker.loc[z.index]<=.5]
                den='y2' if sens=='per_event' else 'Q'
                sk1=zz.Y1/np.sqrt(zz[den+'1'])>=cutoff; sk2=zz.Y2/np.sqrt(zz[den+'2'])>=cutoff
                cells[f'{sens}_alpha_{alpha}']={'N_eligible':len(zz),'n_skilled1':int(sk1.sum()),'n_skilled_both':int((sk1&sk2).sum()),'persistence':float((sk1&sk2).sum()/sk1.sum()) if sk1.sum() else None,'base_rate':float(sk2.mean()) if len(zz) else None}
        results[split]=cells
    primary=results['R']['per_fill_alpha_0.05']['persistence']
    inband=lambda x:x is not None and .29<=x<=.59
    label='ANCHOR-PASS' if inband(primary) else ('ANCHOR-PARTIAL' if any(inband(v['persistence']) for v in results['R'].values()) else 'ANCHOR-FAIL')
    # Full-sample contextual classifier, including wallets in only one half.
    allsample=s.loc[(s.split=='R')].groupby('wallet').agg(Y=('Y','sum'),Q=('Q','sum'))
    result={'stamp':stamp(),'H1_N_eligible':results['R']['per_fill_alpha_0.05']['N_eligible'],'H1_persistence':primary,'H2_persistence':results['C']['per_fill_alpha_0.05']['persistence'],'anchor_label':label,'anchor':results,'full_sample_skilled_share':float((allsample.Y/np.sqrt(allsample.Q)>=norm.ppf(.95)).mean())}
    save_json(result,HERE/'anchor_results.json'); log(json.dumps({k:v for k,v in result.items() if k!='anchor'}))

# Remaining fold functions follow. All are frozen in the code commit before first output.

def usable_entries(e,dim,cut):
    tok=e.token.to_numpy(dtype=int)
    mask=(e.c>=.05)&(e.c<=.95)&(e.t>=pd.Timestamp('2024-01-01',tz='UTC'))&(e.t<pd.Timestamp(cut,tz='UTC'))
    mask=mask.to_numpy(dtype=bool)&dim.resolved[tok]&(dim.exp[tok]<np.datetime64(cut))&(dim.close[tok]<np.datetime64(cut))
    return e.loc[mask].copy()

def wallet_tests(e,dim=None,min_n=30):
    counts=e.groupby('wallet',sort=False).size(); chosen=counts.index[counts>=min_n]
    e=e.loc[e.wallet.isin(chosen)]
    result=[]
    for wallet,g in e.groupby('wallet',sort=False,observed=True):
        c=g.c.to_numpy(dtype=float)
        if dim is None:
            outcomes=g.W.to_numpy(dtype=float)
            assert np.isin(outcomes,[0.,1.]).all(), 'stored FAIR inputs must be scored binary outcomes'
            k=int(outcomes.sum())
        else: k=int(dim.win[g.token.to_numpy(dtype=int)].sum())
        pp,pm,p2,excess=pb_test(c,k)
        result.append((str(wallet),len(g),k,float(c.sum()),pp,pm,p2,excess))
    return pd.DataFrame(result,columns=['wallet','n','K','mu','pplus','pminus','p2','excess'])

def selection(fold,dim):
    cut='2025-07-01' if fold==1 else '2026-01-01'
    stats=[]; robust=[]; ladder={'valid_entries_2024_to_S':0,'usable_entries':0}
    for path in sorted((OUT/'entries').glob('*.parquet')):
        e=read(path); tok=e.token.to_numpy(dtype=int)
        mask=(e.c>=.05)&(e.c<=.95)&(e.t>=pd.Timestamp('2024-01-01',tz='UTC'))&(e.t<pd.Timestamp(cut,tz='UTC'))
        ladder['valid_entries_2024_to_S']+=int(mask.sum())
        u=usable_entries(e,dim,cut); ladder['usable_entries']+=len(u)
        if len(u):
            stats.append(wallet_tests(u,dim))
            u['category']=dim.cat[u.token.to_numpy(dtype=int)]; u['day']=u.t.dt.floor('D')
            u=u.sort_values(['t','event','token']).drop_duplicates(['wallet','category','day'])
            robust.append(wallet_tests(u,dim))
        del e,u; gc.collect(); guard()
    s=pd.concat(stats,ignore_index=True); s['skill']=bh(s.pplus.to_numpy(dtype=float))
    s['bin']=np.digitize(s.n.to_numpy(dtype=int),[50,100,300,1000])
    s['subsample']=[hashlib.md5(w.encode()).hexdigest()[0] in '012' for w in s.wallet]
    pnlpaths=sorted((OUT/'monthly'/'pnl').glob('*.parquet'))
    pp=pd.concat([read(p) for p in pnlpaths],ignore_index=True)
    pp=pp.loc[pp.fold==fold].groupby('wallet',sort=False).y.sum()
    s['pnl']=s.wallet.map(pp).fillna(0.)
    k=int(s.skill.sum()); ranked=s.sort_values(['pnl','wallet'],ascending=[False,True]).head(k).wallet
    s['PNL']=s.wallet.isin(ranked); s['ALL']=s.subsample
    rs=pd.concat(robust,ignore_index=True); rs['skill']=bh(rs.pplus.to_numpy(dtype=float))
    def bsw(x):
        m=len(x); pi0=min(1.,float((x.p2>.5).sum())/(.5*m)) if m else None
        return {'m':m,'n_skill':int(x.skill.sum()),'pi0':pi0,
                'skilled_share':max(0.,float(((x.p2<=.2)&(x.K>x.mu)).mean())-.1*pi0) if m else None,
                'unskilled_share':max(0.,float(((x.p2<=.2)&(x.K<x.mu)).mean())-.1*pi0) if m else None,
                'estimated_fdr':{str(g):pi0*g*m/int((x.pplus<=g).sum()) if (x.pplus<=g).sum() else None for g in [.01,.05]}}
    description=bsw(s); description['category_day_robustness']=bsw(rs)
    description['overlap_skill_pnl']=float(s.loc[s.PNL,'skill'].mean()) if k else None
    description['ladder']=ladder
    write(s,OUT/f'selection_fold{fold}.parquet')
    save_json(description,OUT/f'selection_fold{fold}.json')
    log(f'fold {fold} selection: {description}')
    return s,description

def evaluation(fold,s,dim):
    start,end,x=('2025-07-01','2026-01-01','2026-01-08') if fold==1 else ('2026-01-01','2026-03-16','2026-03-23')
    # Only arms or potential random replacements need execution queries.
    followed=set(s.loc[s.skill|s.PNL|s.ALL,'wallet'])
    chunks=[]; price_counts=np.zeros(9,dtype=int)
    for path in sorted((OUT/'entries').glob('*.parquet')):
        e=read(path); tok=e.token.to_numpy(dtype=int)
        mask=(e.c>=.05)&(e.c<=.95)&(e.t>=pd.Timestamp(start,tz='UTC'))&(e.t<pd.Timestamp(end,tz='UTC'))&e.wallet.isin(followed)
        mask=mask.to_numpy(dtype=bool)&(dim.exp[tok]<np.datetime64(x))
        z=e.loc[mask].copy(); tok=z.token.to_numpy(dtype=int)
        z['W']=np.where(dim.resolved[tok],dim.win[tok],np.nan); z['category']=dim.cat[tok]
        chunks.append(z)
        del e,z; gc.collect(); guard()
    ev=pd.concat(chunks,ignore_index=True); ev['id']=np.arange(len(ev),dtype=np.int64)
    write(ev,OUT/f'evaluation_fold{fold}.parquet')
    return ev

def execution(fold,ev,dim,output_path=None):
    result=[]
    if fold==1 and not (HERE/'BOUNDARY_PRICE_AUTHORIZATION.json').exists():
        # A Dec 31 entry's one-day target is necessarily in 2026. Detect the
        # known input conflict before spending another pass on 2025 prices.
        blocked=(ev.t+pd.Timedelta(days=1)>=pd.Timestamp('2026-01-01',tz='UTC'))
        if blocked.any():
            raise RuntimeError(f'DATA-BLOCKED: {int(blocked.sum())} Fold 1 entries have one-day targets in 2026-01-01; full frozen lag reporting requires unopened 2026-01-01/02 price partitions. Owner boundary clarification pending; no 2026 file was opened.')
    for lag,seconds in [('0',0),('1min',60),('1h',3600),('1day',86400)]:
        if seconds==0:
            z=ev.copy(); z['px']=z.c; z['execution_time']=z.t
            z['lag']=lag; result.append(z); continue
        req=ev[['id','token','t']].copy()
        req['target']=req.t+pd.Timedelta(seconds=seconds)
        req['deadline']=req.target+pd.Timedelta(minutes=60)
        matches=[]
        # A target window spans at most two UTC days. Both are examined, then earliest kept.
        days=sorted(set(req.target.dt.floor('D'))|set(req.deadline.dt.floor('D')))
        for day in days:
            rr=req.loc[(req.target<day+pd.Timedelta(days=1))&(req.deadline>=day)]
            if rr.empty: continue
            path=RAW/'trades'/f'year={day.year}'/f'month={day.month:02d}'/f'day={day.day:02d}'/'data.parquet'
            if not path.exists(): continue
            if fold==1 and day.year>=2026:
                authorization=HERE/'BOUNDARY_PRICE_AUTHORIZATION.json'
                if not authorization.exists():
                    raise RuntimeError('DATA-BLOCKED: Fold 1 lag windows require 2026-01-01/02 price prints, but protocol keeps every 2026 partition unopened before holdout; owner clarification pending. No 2026 file was opened.')
                auth=json.loads(authorization.read_text())
                if auth.get('allow_price_only_dates')!=['2026-01-01','2026-01-02'] or day.strftime('%Y-%m-%d') not in auth['allow_price_only_dates']:
                    raise RuntimeError('DATA-BLOCKED: boundary date lacks explicit price-only authorization')
            d=execution_prints(path,dim,rr.token.unique())
            if d.empty: continue
            d=d.groupby(['token','timestamp'],sort=False).c.max().reset_index().sort_values(['token','timestamp'])
            grouped={int(k):g for k,g in d.groupby('token',sort=False)}
            for tok,g in rr.groupby('token',sort=False):
                prints=grouped.get(int(tok))
                if prints is None: continue
                times=prints.timestamp.to_numpy(dtype='datetime64[ns]'); prices=prints.c.to_numpy(dtype=float)
                target=g.target.to_numpy(dtype='datetime64[ns]'); deadline=g.deadline.to_numpy(dtype='datetime64[ns]')
                ix=np.searchsorted(times,target); safe=np.minimum(ix,len(times)-1)
                valid=(ix<len(times))&(times[safe]<=deadline)
                if valid.any(): matches.append(pd.DataFrame({'id':g.id.to_numpy(dtype=np.int64)[valid], 'px':prices[safe[valid]],'execution_time':pd.to_datetime(times[safe[valid]],utc=True)}))
            del d,grouped; gc.collect(); guard()
        if matches:
            mm=pd.concat(matches,ignore_index=True).sort_values(['execution_time','px'],ascending=[True,False]).drop_duplicates('id')
            # Select first timestamp BEFORE applying the price band. No searching onward after an out-of-band print.
            mm=mm.loc[(mm.px>=.05)&(mm.px<=.95)]
            z=ev.merge(mm,on='id',how='inner'); z['lag']=lag; result.append(z)
        log(f'fold {fold} execution lag {lag} done')
    ex=pd.concat(result,ignore_index=True)
    write(ex,output_path if output_path is not None else OUT/f'executed_fold{fold}.parquet')
    guard()
    return ex

def cluster_stats(d,value='r',wallet_equal=False):
    if d.empty: return {'N':0,'mean':None,'se':None,'ci':[None,None],'wallets':0,'events':0,'days':0}
    columns=list(dict.fromkeys(['wallet','event','execution_time',value]))
    slim=d.loc[:,columns]
    z=slim.loc[slim[value].notna()].copy()
    if wallet_equal:
        counts=z.groupby('wallet',sort=False).size(); z=z.loc[z.wallet.isin(counts.index[counts>=5])].copy()
        z['weight']=1/z.wallet.map(counts).astype(float)
    else: z['weight']=1.
    if z.empty: return {'N':0,'mean':None,'se':None,'ci':[None,None],'wallets':0,'events':0,'days':0}
    weights=z.weight.to_numpy(dtype=float); r=z[value].to_numpy(dtype=float); total=weights.sum(); avg=float(np.sum(weights*r)/total)
    z['u']=weights*(r-avg)/total; z['day']=z.execution_time.dt.floor('D')
    var=[]; clusters={}
    for col in ['event','day']:
        u=z.groupby(col,sort=False).u.sum(); G=len(u); clusters[col]=G
        var.append(float(G/(G-1)*np.sum(u.to_numpy(dtype=float)**2)) if G>1 else np.nan)
    se=math.sqrt(max(var)) if all(math.isfinite(x) for x in var) else None
    return {'N':len(z),'mean':avg,'se':se,'ci':[avg-1.96*se,avg+1.96*se] if se is not None else [None,None],
            'wallets':int(z.wallet.nunique()),'events':clusters['event'],'days':clusters['day']}

def arm_difference(a,b):
    if a.empty or b.empty: return {'mean':None,'se':None,'ci':[None,None]}
    avg=float(a.r.mean()-b.r.mean()); vv=[]
    for cluster in ['event','day']:
        aa=a.assign(day=a.execution_time.dt.floor('D')) if cluster=='day' else a
        bb=b.assign(day=b.execution_time.dt.floor('D')) if cluster=='day' else b
        ua=aa.assign(u=(aa.r-aa.r.mean())/len(aa)).groupby(cluster).u.sum()
        ub=bb.assign(u=(bb.r-bb.r.mean())/len(bb)).groupby(cluster).u.sum()
        uu=ua.subtract(ub,fill_value=0); G=len(uu)
        vv.append(float(G/(G-1)*np.sum(uu.to_numpy(dtype=float)**2)) if G>1 else np.nan)
    se=math.sqrt(max(vv)) if all(math.isfinite(v) for v in vv) else None
    return {'mean':avg,'se':se,'ci':[avg-1.96*se,avg+1.96*se] if se is not None else [None,None]}

def returns(ex,schedule='PRIMARY',slippage=0.):
    z=ex.copy(); cat=z.category.to_numpy(dtype=str)
    phi=np.where(np.isin(cat,['Culture','Weather']),.01,.05)
    if schedule=='SENS-1111': phi=np.where(cat=='Politics',.04,np.where(cat=='Crypto',.07,phi))
    if schedule=='LOW': phi=np.where(np.isin(cat,['Politics','Crypto']),.01,phi)
    if schedule=='NONE': phi=np.zeros(len(z))
    lag0=(z.lag=='0').to_numpy(dtype=bool); phi=np.where(lag0,0.,phi)
    p=z.px.to_numpy(dtype=float)+np.where(lag0,0.,slippage)
    z['r']=z.W.to_numpy(dtype=float)/p-1-phi*(1-p)
    z['cents_per_share']=100*((z.W-p)-phi*p*(1-p))
    return z

def diagnostic_execution(fold,s):
    wallets=s.loc[s.skill|s.PNL,'wallet'].tolist()
    ex=read(OUT/f'executed_fold{fold}.parquet',filters=[('lag','=','1h'),('wallet','in',wallets)])
    return returns(ex)

def random_draws(s,ex,ev,dim,tests=None,n_draws=500):
    rng=np.random.default_rng(20261122)
    skill=s.loc[s.skill]; pools={i:s.loc[(~s.skill)&s.subsample&(s.bin==i),'wallet'].to_numpy(dtype=str) for i in range(5)}
    need=skill.groupby('bin').size().to_dict()
    # Wallet sufficient statistics preserve pooled weighting and multiplicities on replacement.
    primary=ex.loc[(ex.lag=='1h')&ex.W.notna()]
    agg=primary.groupby('wallet').r.agg(['sum','count'])
    lag_aggs={lag:ex.loc[(ex.lag==lag)&ex.W.notna()].groupby('wallet').r.agg(['sum','count']) for lag in ['0','1min','1h','1day']}
    lag_returns={lag:[] for lag in lag_aggs}
    lag_coverage={lag:[] for lag in lag_aggs}
    lag_N={lag:[] for lag in lag_aggs}
    ev_counts=ev.loc[ev.W.notna()].groupby('wallet').size()
    scored=ev.loc[ev.W.notna()]
    test=wallet_tests(scored,dim,min_n=20).set_index('wallet') if tests is None else tests
    draws=[]; rhodraws=[]
    missing=[int(i) for i,n in need.items() if n and not len(pools[i])]
    if missing: return {'draws':n_draws,'blocker':f'no RANDOM pool wallets in bins {missing}','return':None,'rho':None}
    for _ in range(n_draws):
        chosen=np.concatenate([rng.choice(pools[i],int(n),replace=len(pools[i])<n) for i,n in need.items()]) if need else np.array([],dtype=str)
        aa=agg.reindex(chosen); count=float(aa['count'].fillna(0).sum())
        total=float(ev_counts.reindex(chosen).fillna(0).sum())
        draws.append(float(aa['sum'].fillna(0).sum())/count if count else np.nan)
        for lag,la in lag_aggs.items():
            zz=la.reindex(chosen); nn=float(zz['count'].fillna(0).sum())
            lag_returns[lag].append(float(zz['sum'].fillna(0).sum())/nn if nn else np.nan)
            lag_coverage[lag].append(nn/total if total else np.nan); lag_N[lag].append(nn)
        tt=test.reindex(chosen); good=tt.n.notna()
        rhodraws.append(float((tt.loc[good,'pplus']<=.05).mean()) if good.any() else np.nan)
    def describe(x):
        v=np.asarray(x,dtype=float); v=v[np.isfinite(v)]
        return {'mean':float(v.mean()),'p025':float(np.quantile(v,.025)),'p975':float(np.quantile(v,.975)),'nonempty_draws':len(v)} if len(v) else None
    return {'draws':n_draws,'return':describe(draws),'rho':describe(rhodraws),'return_draws':draws,'rho_draws':rhodraws,'returns_by_lag':{lag:describe(v) for lag,v in lag_returns.items()},'coverage_by_lag':{lag:describe(v) for lag,v in lag_coverage.items()},'executed_N_by_lag':{lag:describe(v) for lag,v in lag_N.items()}}

def verdict(primary,fold1_mean,we,slip,random975,allcell):
    E=primary['wallets']>=30 and primary['N']>=2000 and primary['events']>=300 and primary['days']>=30
    lower,upper=primary['ci']; f=allcell['ci'][0] is not None and allcell['ci'][0]<=0
    conditions={'a':lower is not None and lower>0,'b':fold1_mean is not None and fold1_mean>0,
                'c':we['mean'] is not None and we['mean']>0,'d':slip['mean'] is not None and slip['mean']>0,
                'e':primary['mean'] is not None and random975 is not None and primary['mean']>random975,'f':f}
    label='COPYABLE' if E and all(conditions.values()) else ('NOT COPYABLE' if E and f and upper is not None and upper<0 else 'INCONCLUSIVE')
    return label+' historical simulation',conditions,E

def counterparty_diagnostic(fold,s,ex,dim):
    """Top counterparty in the selection date window; never changes the verdict."""
    wallets=set(s.loc[s.skill|s.PNL,'wallet'])
    if not wallets: return {'flagged_SKILL':0,'flagged_PNL':0,'primary_without_flags':cluster_stats(ex.iloc[:0])}
    cut='2025-07-01' if fold==1 else '2026-01-01'
    monthpaths=[]
    for year in ['2024','2025']:
        for month in sorted((RAW/'trades'/f'year={year}').glob('month=*')):
            if f'{year}-{month.name[-2:]}-01'>=cut: continue
            pieces=[]
            for path in sorted(month.glob('day=*/*.parquet')):
                for _,d in daily_fill_chunks(path,dim):
                    d=d.loc[d.taker_address.isin(wallets)&(d.timestamp<pd.Timestamp(cut,tz='UTC'))]
                    if len(d):
                        d=d.assign(notional=d.quantity*d.c).groupby(['taker_address','maker_address'],sort=False).notional.sum().reset_index()
                        pieces.append(d)
                    del d; gc.collect(); guard()
            if pieces:
                z=pd.concat(pieces,ignore_index=True).groupby(['taker_address','maker_address'],sort=False).notional.sum().reset_index()
                target=OUT/'counterparty'/f'fold{fold}'/f'{year}-{month.name[-2:]}.parquet'
                write(z,target); monthpaths.append(target)
            del pieces; gc.collect(); guard()
    if not monthpaths: return {'flagged_SKILL':0,'flagged_PNL':0,'primary_without_flags':cluster_stats(ex.loc[(ex.lag=='1h')&ex.wallet.isin(wallets)&ex.W.notna()])}
    # Read and reduce one wallet hash bucket at a time to bound peak memory.
    flagsets=[]; maxshares=[]
    for b in range(B):
        pieces=[]
        for path in monthpaths:
            z=read(path)
            mask=(pd.util.hash_pandas_object(z.taker_address,index=False).to_numpy()%B)==b
            pieces.append(z.loc[mask])
        z=pd.concat(pieces,ignore_index=True).groupby(['taker_address','maker_address'],sort=False).notional.sum().reset_index()
        gg=z.groupby('taker_address').notional.agg(['max','sum']); share=gg['max']/gg['sum']
        flagsets.extend(share.index[share>.5].tolist()); maxshares.append(share)
        del pieces,z; gc.collect(); guard()
    flagged=set(flagsets); skill=set(s.loc[s.skill,'wallet']); pnl=set(s.loc[s.PNL,'wallet'])
    primary=ex.loc[(ex.lag=='1h')&ex.wallet.isin(skill-flagged)&ex.W.notna()]
    return {'definition':'filtered binary taker notional quantity * normalized purchase price, all selection-window fills',
            'flagged_SKILL':len(flagged&skill),'flagged_PNL':len(flagged&pnl),
            'primary_without_flags':cluster_stats(primary),'flagged_wallets':sorted(flagged)}

def save_blocked_development(s,desc,ev,dim,blocker):
    skill=set(s.loc[s.skill,'wallet'])
    own=ev.loc[ev.wallet.isin(skill)&ev.W.notna()].copy()
    own['r']=own.W-own.c; own['execution_time']=own.t
    excess=cluster_stats(own); tests=wallet_tests(own,dim,min_n=20)
    partial={'status':'DATA-BLOCKED','stamp':stamp(),'m':len(s),'n_skill':int(s.skill.sum()),
             'N_exec_1h':None,'rbar_1h':None,'se_1h':None,'ebar_oos':excess['mean'],
             'rho':float((tests.pplus<=.05).mean()) if len(tests) else None,
             'copy_label':None,'persistence_label':None,
             'conditions_a_to_f':{k:None for k in 'abcdef'},'selection':desc,
             'oos_excess':excess,'rho_wallets':len(tests),'blocker':blocker}
    save_json(partial,HERE/'fold1_partial_results.json')
    result=json.loads((HERE/'anchor_results.json').read_text())
    result['status']='DATA-BLOCKED'; result['fold1']=partial
    result['holdout']={key:None for key in ['m','n_skill','N_exec_1h','rbar_1h','se_1h','ebar_oos','rho','copy_label','persistence_label','conditions_a_to_f']}
    result['holdout']['status']='DATA-BLOCKED'
    result['holdout']['blocker']='Not opened: complete Fold 1 freeze depends on boundary-price clarification.'
    result['comparison_status']='INCONCLUSIVE'
    result['comparison_gap']='Author files/results are forbidden and were not opened; no H1-H5 agreement claim.'
    save_json(result,HERE/'results.json')
    log('Preserved partial development results: '+json.dumps({k:partial[k] for k in ['status','m','n_skill','ebar_oos','rho','blocker']}))

def fold_run(fold,dim=None):
    # Each expensive stage runs in a separate process; no retained native heaps
    # from selection/evaluation coexist with the execution-price working set.
    s=read(OUT/f'selection_fold{fold}.parquet')
    desc=json.loads((OUT/f'selection_fold{fold}.json').read_text())
    ev=read(OUT/f'evaluation_fold{fold}.parquet',columns=['wallet','event','t','c','W'])
    ex=read(OUT/f'executed_fold{fold}.parquet',columns=['wallet','event','W','category','px','execution_time','lag'])
    ex=returns(ex); arms={'SKILL':set(s.loc[s.skill,'wallet']),'PNL':set(s.loc[s.PNL,'wallet']),'ALL':set(s.loc[s.ALL,'wallet'])}
    cells={}; sensitivities={}
    for arm,wallets in arms.items():
        aa=ex.loc[ex.wallet.isin(wallets)&ex.W.notna()]
        cells[arm]={lag:cluster_stats(aa.loc[aa.lag==lag]) for lag in ['0','1min','1h','1day']}
        prim=aa.loc[aa.lag=='1h']; sensitivities[arm]={'wallet_equal':cluster_stats(prim,wallet_equal=True),
            'slippage_001':cluster_stats(returns(prim,slippage=.01)),'fee_schedules':{fee:cluster_stats(returns(prim,schedule=fee)) for fee in ['SENS-1111','LOW','NONE']},
            'crypto':cluster_stats(prim.loc[prim.category=='Crypto']),'non_crypto':cluster_stats(prim.loc[prim.category!='Crypto']),
            'cents_per_share':cluster_stats(prim,value='cents_per_share')}
        totals=ev.loc[ev.wallet.isin(wallets)]
        for lag,cell in cells[arm].items():
            cell['total_scored_entries']=int(totals.W.notna().sum()); cell['total_unresolved_entries']=int(totals.W.isna().sum())
            cell['coverage']=cell['N']/cell['total_scored_entries'] if cell['total_scored_entries'] else None
        worst=ex.loc[ex.wallet.isin(wallets)&(ex.lag=='1h')].copy(); worst.loc[worst.W.isna(),'r']=-1.
        sensitivities[arm]['unresolved_worst_case']=cluster_stats(worst)
        del aa,prim,totals,worst; gc.collect()
    oos_tests=wallet_tests(ev.loc[ev.W.notna()],dim,min_n=20).set_index('wallet')
    placebo=random_draws(s,ex,ev,dim,tests=oos_tests)
    own=ev.loc[ev.wallet.isin(arms['SKILL'])&ev.W.notna()].copy(); own['r']=own.W-own.c; own['execution_time']=own.t
    excess=cluster_stats(own); tests=wallet_tests(own,dim,min_n=20)
    rho=float((tests.pplus<=.05).mean()) if len(tests) else None
    selected=s.set_index('wallet').reindex(tests.wallet)
    insample=float((selected.K-selected.mu).sum()/selected.n.sum()) if len(tests) else None
    r975=placebo['return']['p975'] if placebo.get('return') else None
    rho975=placebo['rho']['p975'] if placebo.get('rho') else None
    initial_500=None
    near_boundary=bool((r975 is not None and cells['SKILL']['1h']['mean'] is not None and abs(cells['SKILL']['1h']['mean']-r975)<=.001) or (rho975 is not None and rho is not None and abs(rho-rho975)<=.001))
    if near_boundary:
        initial_500=placebo
        log('Frozen 0.1 pp boundary rule triggered: extending RANDOM to 5,000 draws; preserving initial 500')
        placebo=random_draws(s,ex,ev,dim,tests=oos_tests,n_draws=5000)
        r975=placebo['return']['p975'] if placebo.get('return') else None
        rho975=placebo['rho']['p975'] if placebo.get('rho') else None
    prior=json.loads((HERE/'development_results.json').read_text()) if fold==2 else None
    arm_labels={}
    for arm in ['SKILL','PNL']:
        f1=prior['cells'][arm]['1h']['mean'] if prior else cells[arm]['1h']['mean']
        primary=cells[arm]['1h']; sens=sensitivities[arm]
        label,conditions,E=verdict(primary,f1,sens['wallet_equal'],sens['slippage_001'],r975,cells['ALL']['1h'])
        alt={}
        for fee in ['SENS-1111','LOW']:
            # Fee variants have their corresponding wallet-equal / slippage / controls / placebo.
            # Full recomputation below uses the same frozen selections and matching draws.
            fee_ex=returns(ex,schedule=fee)
            fee_prim=fee_ex.loc[fee_ex.wallet.isin(arms[arm])&(fee_ex.lag=='1h')&fee_ex.W.notna()]
            fee_all=cluster_stats(fee_ex.loc[fee_ex.wallet.isin(arms['ALL'])&(fee_ex.lag=='1h')&fee_ex.W.notna()])
            fee_random=random_draws(s,fee_ex,ev,dim,tests=oos_tests,n_draws=placebo['draws'])
            fee975=fee_random['return']['p975'] if fee_random.get('return') else None
            fee_f1=prior['sensitivities'][arm]['fee_schedules'][fee]['mean'] if prior else sens['fee_schedules'][fee]['mean']
            alt[fee]=verdict(sens['fee_schedules'][fee],fee_f1,cluster_stats(fee_prim,wallet_equal=True),cluster_stats(returns(fee_prim,schedule=fee,slippage=.01)),fee975,fee_all)[0]
            del fee_ex,fee_prim; gc.collect()
        if any(v!=label for v in alt.values()): label+=' fee-schedule-sensitive'
        arm_labels[arm]={'label':label,'conditions_a_to_f':conditions,'evidence_floor':E,'fee_labels':alt}
    if len(tests)<30: persistence='INCONCLUSIVE'
    elif excess['ci'][0] is not None and excess['ci'][0]>0 and rho975 is not None and rho>rho975: persistence='PERSISTENT'
    elif excess['ci'][1] is not None and excess['ci'][1]<.01: persistence='NOT PERSISTENT'
    else: persistence='INCONCLUSIVE'
    zskill=ex.loc[ex.wallet.isin(arms['SKILL'])&(ex.lag=='1h')&ex.W.notna()]
    zpnl=ex.loc[ex.wallet.isin(arms['PNL'])&(ex.lag=='1h')&ex.W.notna()]
    result={'stamp':stamp(),'m':len(s),'n_skill':int(s.skill.sum()),'N_exec_1h':cells['SKILL']['1h']['N'],
            'rbar_1h':cells['SKILL']['1h']['mean'],'se_1h':cells['SKILL']['1h']['se'], 'ebar_oos':excess['mean'],'rho':rho,
            'copy_label':arm_labels['SKILL']['label'],'persistence_label':persistence,'conditions_a_to_f':arm_labels['SKILL']['conditions_a_to_f'],
            'cells':cells,'sensitivities':sensitivities,'arm_labels':arm_labels,'selection':desc,'placebo':placebo,
            'oos_excess':excess,'rho_wallets':len(tests),'rho_in_sample_excess_same_wallets':insample,
            'skill_vs_pnl':arm_difference(zskill,zpnl),
            'skill_entry_price_mix':np.histogram(own.c.to_numpy(dtype=float),bins=[.05,.15,.25,.35,.45,.55,.65,.75,.85,.95000001])[0].tolist(),
            'runtime_seconds':time.time()-START,'peak_rss_bytes':guard(),'gaps':['counterparty-share diagnostic not implemented yet']}
    result['counterparty_diagnostic']=json.loads((OUT/f'counterparty_fold{fold}.json').read_text())
    result['gaps']=[]
    # Near-boundary stochastic steps require a separate logged 5,000-draw run, not a hidden rerun.
    result['random_5000_required']=near_boundary
    result['random_5000_completed']=near_boundary and placebo['draws']==5000
    if initial_500 is not None: result['placebo_initial_500']=initial_500
    dest=HERE/('development_results.json' if fold==1 else 'holdout_results.json')
    save_json(result,dest); log(f'fold {fold} headline '+json.dumps({k:result[k] for k in ['m','n_skill','N_exec_1h','rbar_1h','se_1h','ebar_oos','rho','copy_label','persistence_label']}))
    if fold==1:
        save_json({'protocol_sha256':SHA,'code_commit':stamp()['code_commit'],'development_sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'utc':stamp()['utc']},HERE/'development_freeze.json')
    else:
        anchor_result=json.loads((HERE/'anchor_results.json').read_text())
        anchor_result['fold1']=prior; anchor_result['holdout']=result
        anchor_result['comparison_status']='INCONCLUSIVE'; anchor_result['comparison_gap']='Author results not supplied and access forbidden; H1-H5 tolerances and exact labels cannot be compared.'
        save_json(anchor_result,HERE/'results.json')

def run_isolated_fold(fold):
    if fold==2:
        freeze=HERE/'development_freeze.json'
        recorded=json.loads(freeze.read_text())
        assert recorded['protocol_sha256']==SHA
        assert recorded['development_sha256']==hashlib.sha256((HERE/'development_results.json').read_bytes()).hexdigest()
        committed=subprocess.check_output(['git','show','HEAD:polysignal/research/phase1/codex_expA/development_freeze.json'],cwd=ROOT)
        assert committed==freeze.read_bytes(), 'holdout requires exact committed development freeze'
        marker=OUT/'holdout_started.json'
        if marker.exists(): raise RuntimeError('Holdout already started: logged bug required before any recovery')
        save_json({'stamp':stamp(),'development_freeze':recorded},marker)
    for phase in ['selection','evaluation','execution','counterparty','summary']:
        log(f'fold {fold} isolated stage {phase} start')
        subprocess.run([sys.executable,str(Path(__file__).resolve()),f'fold{fold}-{phase}'],cwd=ROOT,check=True)
        log(f'fold {fold} isolated stage {phase} complete')

def execution_windows(fold):
    start,end=('2025-07-01','2026-01-01') if fold==1 else ('2026-01-01','2026-03-16')
    lo=pd.Timestamp(start,tz='UTC'); end=pd.Timestamp(end,tz='UTC')
    windows=[]
    while lo<end:
        hi=min(lo+pd.Timedelta(days=7),end)
        windows.append((lo,hi)); lo=hi
    return windows

def batch_signature(fold,batch):
    lo,hi=execution_windows(fold)[batch]
    return {'fold':fold,'batch':batch,'entry_start':lo.isoformat(),'entry_end':hi.isoformat(),
            'protocol_sha256':SHA,'evaluation_sha256':hashlib.sha256((OUT/f'evaluation_fold{fold}.parquet').read_bytes()).hexdigest()}

def save_batch_manifest(fold,batch,peak,code_commit=None):
    assert peak<=2*1024**3
    path=OUT/f'executed_fold{fold}_parts'/f'{batch:03d}.parquet'
    manifest=batch_signature(fold,batch)
    manifest.update(output_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    peak_rss_bytes=peak,code_commit=code_commit or CODE_COMMIT)
    save_json(manifest,path.with_suffix('.json'))

def verify_batch_manifest(fold,batch):
    path=OUT/f'executed_fold{fold}_parts'/f'{batch:03d}.parquet'
    manifest=json.loads(path.with_suffix('.json').read_text())
    assert all(manifest[k]==v for k,v in batch_signature(fold,batch).items()), 'batch input/scope mismatch'
    assert manifest['output_sha256']==hashlib.sha256(path.read_bytes()).hexdigest(), 'batch output changed'
    assert manifest['peak_rss_bytes']<=2*1024**3, 'batch exceeded RSS budget'

def run_execution_batches(fold):
    # This coordinator deliberately does not initialize metadata or load all bets.
    paths=[]
    for batch,_ in enumerate(execution_windows(fold)):
        path=OUT/f'executed_fold{fold}_parts'/f'{batch:03d}.parquet'
        if path.exists():
            verify_batch_manifest(fold,batch)
            log(f'fold {fold} reuse verified execution batch {batch+1}')
        else:
            subprocess.run([sys.executable,str(Path(__file__).resolve()),f'fold{fold}-execution-batch','--batch',str(batch)],cwd=ROOT,check=True)
            verify_batch_manifest(fold,batch)
        paths.append(path); log(f'fold {fold} execution batch {batch+1}/{len(execution_windows(fold))} complete')
    ex=pd.concat([read(path) for path in paths],ignore_index=True)
    expected=pq.ParquetFile(OUT/f'evaluation_fold{fold}.parquet').metadata.num_rows
    ids=ex.loc[ex.lag=='0','id'].to_numpy(dtype=np.int64)
    assert np.array_equal(np.sort(ids),np.arange(expected)), 'execution batches must cover every global bet ID once'
    assert not ex.duplicated(['id','lag']).any(), 'execution batches overlap'
    write(ex,OUT/f'executed_fold{fold}.parquet')
    log(f'fold {fold} batched execution peak RSS={guard()}; disk={check_disk()}')

def main():
    stages=[f'fold{fold}-{phase}' for fold in [1,2] for phase in ['selection','evaluation','execution','counterparty','summary']]
    stages += ['fold1-execution-batch','fold2-execution-batch']
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['dimensions','cache-dimensions','build-pre','anchor','fold1','build-holdout','holdout']+stages)
    p.add_argument('--batch',type=int); args=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True); stamp()
    output={'anchor':'anchor_results.json','fold1':'development_results.json','holdout':'holdout_results.json'}.get(args.command)
    if output and (HERE/output).exists():
        raise RuntimeError('Result already exists: preserve original, log bug and commit correction before rerunning')
    if args.command=='anchor': anchor(); return
    if args.command in ['fold1','holdout']:
        run_isolated_fold(1 if args.command=='fold1' else 2); return
    if args.command.startswith('fold2-'):
        phase=args.command.split('-',1)[1]
        assert (OUT/'holdout_started.json').exists(), 'holdout stages require the gated run'
        phases=['selection','evaluation','execution','counterparty','summary']
        gate_phase='execution' if phase=='execution-batch' else phase
        assert not (OUT/f'holdout_{gate_phase}_complete.json').exists(), 'holdout stage already completed'
        assert all((OUT/f'holdout_{prior}_complete.json').exists() for prior in phases[:phases.index(gate_phase)]), 'holdout stage order'
        if phase=='execution-batch':
            assert args.batch is not None and 0<=args.batch<len(execution_windows(2))
            assert not (OUT/'executed_fold2_parts'/f'{args.batch:03d}.parquet').exists(), 'holdout price batch already written'
    if args.command in ['fold1-execution','fold2-execution']:
        fold=int(args.command[4]); run_execution_batches(fold)
        if fold==2: save_json({'stamp':stamp()},OUT/'holdout_execution_complete.json')
        return
    if args.command in ['fold1-summary','fold2-summary']:
        fold=int(args.command[4]); fold_run(fold)
        log(f'fold {fold} stage summary peak RSS={guard()}')
        if fold==2: save_json({'stamp':stamp()},OUT/'holdout_summary_complete.json')
        return
    dim=Dimensions(); log(f'dimensions {dim.metadata}; RSS={guard()}')
    if args.command=='dimensions': save_json(dim.metadata,OUT/'dimensions.json')
    elif args.command=='cache-dimensions': dim.save_cache()
    elif args.command=='build-pre': build('pre',dim)
    elif args.command=='build-holdout': build('holdout',dim)
    elif args.command in stages:
        fold=int(args.command[4]); phase=args.command.split('-',1)[1]
        if phase=='selection': selection(fold,dim)
        elif phase=='evaluation': evaluation(fold,read(OUT/f'selection_fold{fold}.parquet'),dim)
        elif phase=='execution-batch':
            assert args.batch is not None and 0<=args.batch<len(execution_windows(fold))
            lo,hi=execution_windows(fold)[args.batch]
            ev=read(OUT/f'evaluation_fold{fold}.parquet',filters=[('t','>=',lo),('t','<',hi)])
            execution(fold,ev,dim,OUT/f'executed_fold{fold}_parts'/f'{args.batch:03d}.parquet')
            save_batch_manifest(fold,args.batch,guard())
        elif phase=='counterparty':
            s=read(OUT/f'selection_fold{fold}.parquet'); ex=diagnostic_execution(fold,s)
            save_json(counterparty_diagnostic(fold,s,ex,dim),OUT/f'counterparty_fold{fold}.json')
        log(f'fold {fold} stage {phase} peak RSS={guard()}')
        if fold==2 and phase!='execution-batch': save_json({'stamp':stamp()},OUT/f'holdout_{phase}_complete.json')

if __name__=='__main__': main()
