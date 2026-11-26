import math
import numpy as np
import pandas as pd
from recompute import pb_test,bh,aggregate_entries,cluster_stats,returns,verdict

def test_pb_exact_known_tails():
    pp,pm,p2,e=pb_test([.5]*3,3)
    assert pp==.125 and pm==1 and p2==.25 and e==.5
    assert math.isclose(pb_test([.1,.8],1)[0],.82)
    assert math.isclose(pb_test([.1,.8],1)[1],.92)

def test_pb_extreme_tail_not_cancelled():
    assert math.isclose(pb_test([.5]*100,100)[0],2**-100,rel_tol=1e-14)

def test_bh_last_passing_step_and_empty():
    assert bh([.001,.04,.08,.9]).tolist()==[True,True,False,False]
    assert bh([]).tolist()==[]

def test_first_entry_before_valid_band_filter():
    d=pd.DataFrame({'wallet':['a','a'],'event':['x','x'],'t':pd.to_datetime(['2023-01-01','2024-01-01'],utc=True),'token':[2,1],'c':[.99,.5]})
    result=aggregate_entries(d)
    assert len(result)==1 and result.iloc[0].c==.99

def test_cluster_variance_uses_larger_dimension():
    d=pd.DataFrame({'wallet':['a','b','c','d'],'event':['x','y','z','q'],'execution_time':pd.to_datetime(['2025-01-01']*2+['2025-01-02']*2,utc=True),'r':[1.,1.,-1.,-1.]})
    s=cluster_stats(d)
    assert s['mean']==0 and s['se']==1

def test_fee_and_zero_lag():
    d=pd.DataFrame({'category':['Crypto','Crypto'],'lag':['1h','0'],'px':[.5,.5],'W':[1.,1.]})
    np.testing.assert_allclose(returns(d).r,[.975,1.])
    np.testing.assert_allclose(returns(d,schedule='LOW').r,[.995,1.])

def test_evidence_and_negative_control_gate():
    primary={'wallets':30,'N':2000,'events':300,'days':30,'mean':.1,'ci':[.05,.15]}
    pos={'mean':.1}; ctrl={'ci':[-.01,.01]}
    label,conditions,E=verdict(primary,.01,pos,pos,.02,ctrl)
    assert label=='COPYABLE historical simulation' and E and all(conditions.values())
    assert verdict(primary,.01,pos,pos,.02,{'ci':[.01,.02]})[0]=='INCONCLUSIVE historical simulation'

def test_taker_normalization_and_global_filters(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from recompute import Dimensions
    dim=object.__new__(Dimensions)
    dim.ids=pd.Index(['a','b']); dim.neg=np.array([1,0]); dim.binary=np.array([True,True]); dim.mid=np.array([1,1])
    d=pd.DataFrame({'timestamp':pd.to_datetime(['2024-01-01']*4,utc=True),'market_id':['1']*4,'event_id':['e']*4,'prediction_id':['a']*4,'price':[.2,.2,0.,.3],'quantity':[2.,2.,2.,2.],'maker_address':['m','m','m','x'],'taker_address':['t','t','t','x'],'taker_bought':[True,False,True,True]})
    file=tmp_path/'fixture.parquet'; pq.write_table(pa.Table.from_pandas(d),file)
    fills=dim.fills(file)
    assert fills.token.tolist()==[0,1]
    np.testing.assert_allclose(fills.c,[.2,.8])

def test_entry_timestamp_then_quantity_then_token_and_vwap():
    from recompute import daily_entries
    d=pd.DataFrame({'taker_address':['a']*5,'event_id':['x']*5,'timestamp':pd.to_datetime(['2024-01-01']*4+['2024-01-02'],utc=True),'token':[0,0,1,1,0],'quantity':[2.,3.,4.,1.,1000.],'c':[.2,.4,.7,.9,.5]})
    bet=daily_entries(d)
    assert len(bet)==1 and bet.iloc[0].token==0
    assert math.isclose(bet.iloc[0].c,.32)

def test_edgeworth_branch_at_symmetric_center():
    pp,pm,p2,e=pb_test([.5]*2001,1001)
    assert pp==.5 and pm>.5 and p2==1
    assert math.isclose(e,.5/2001)

def test_execution_cross_midnight_first_timestamp_band_and_max_price(tmp_path,monkeypatch):
    import recompute as module
    monkeypatch.setattr(module,'daily_fill_chunks',lambda path,dim: [('',dim.fills(path))])
    raw=tmp_path/'raw'; out=tmp_path/'out'
    monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',out)
    t=pd.Timestamp('2025-07-01T23:30:00Z')
    ev=pd.DataFrame({'id':[0,1,2],'token':[0,1,2],'t':[t]*3,'c':[.5]*3})
    day=raw/'trades/year=2025/month=07/day=02/data.parquet'; day.parent.mkdir(parents=True); day.touch()
    prints=pd.DataFrame({'token':[0,0,1,1,2],'timestamp':pd.to_datetime(['2025-07-02T00:30:00Z','2025-07-02T00:31:00Z','2025-07-02T00:30:00Z','2025-07-02T00:30:00Z','2025-07-02T01:30:00Z']),'quantity':[200.]*5,'c':[.04,.5,.6,.7,.8]})
    class FixtureDim:
        def fills(self,path): return prints.copy()
    result=module.execution(1,ev,FixtureDim())
    cell=result.loc[result.lag=='1h'].set_index('id')
    assert sorted(cell.index)==[1,2]
    np.testing.assert_allclose(cell.loc[[1,2],'px'],[.7,.8])

def test_random_seed_and_configured_draw_count():
    from recompute import random_draws
    s=pd.DataFrame({'wallet':['s','a','b'],'skill':[True,False,False],'subsample':[False,True,True],'bin':[0,0,0]})
    ev=pd.DataFrame({'wallet':['s','a','b'],'W':[1.,1.,0.]})
    ex=ev.assign(lag='1h',r=[.5,1.,-1.])
    tests=pd.DataFrame({'n':[20,20,20],'pplus':[.01,.01,.5]},index=['s','a','b'])
    a=random_draws(s,ex,ev,None,tests=tests,n_draws=5)
    b=random_draws(s,ex,ev,None,tests=tests,n_draws=5)
    assert a['return_draws']==b['return_draws'] and a['draws']==5
    assert len(a['return_draws'])==5 and a['coverage_by_lag']['1h']['mean']==1

def test_fold1_2026_boundary_is_blocked_before_any_read(tmp_path,monkeypatch):
    import pytest
    import recompute as module
    raw=tmp_path/'raw'; monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',tmp_path/'out'); monkeypatch.setattr(module,'HERE',tmp_path/'code')
    path=raw/'trades/year=2026/month=01/day=01/data.parquet'; path.parent.mkdir(parents=True); path.touch()
    ev=pd.DataFrame({'id':[0],'token':[0],'t':[pd.Timestamp('2025-12-31T23:30:00Z')],'c':[.5]})
    class NeverRead:
        def fills(self,path): raise AssertionError('2026 raw partition must remain unopened')
    with pytest.raises(RuntimeError,match='DATA-BLOCKED'):
        module.execution(1,ev,NeverRead())

def test_c4_authorized_boundary_dates_preserve_execution_window(tmp_path,monkeypatch):
    import json
    import recompute as module
    monkeypatch.setattr(module,'daily_fill_chunks',lambda path,dim: [('',dim.fills(path))])
    raw=tmp_path/'raw'; here=tmp_path/'code'; here.mkdir()
    monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',tmp_path/'out'); monkeypatch.setattr(module,'HERE',here)
    (here/'BOUNDARY_PRICE_AUTHORIZATION.json').write_text(json.dumps({'allow_price_only_dates':['2026-01-01','2026-01-02']}))
    for day in [1,2]:
        p=raw/f'trades/year=2026/month=01/day={day:02d}/data.parquet'
        p.parent.mkdir(parents=True); p.touch()
    ev=pd.DataFrame({'id':[0],'token':[0],'t':[pd.Timestamp('2025-12-31T23:30:00Z')],'c':[.5]})
    reads=[]
    class PriceOnly:
        def fills(self,path):
            reads.append(path.parent.name)
            day=int(path.parent.name[-2:])
            return pd.DataFrame({'token':[0],'timestamp':[pd.Timestamp(f'2026-01-{day:02d}T00:00:00Z')],'quantity':[20.],'c':[.6]})
    result=module.execution(1,ev,PriceOnly())
    day_lag=result.loc[result.lag=='1day']
    assert len(day_lag)==1
    assert day_lag.iloc[0].execution_time==pd.Timestamp('2026-01-02T00:00:00Z')
    assert set(reads)=={'day=01','day=02'}

def test_raw_fill_projection_never_requests_outcomes(tmp_path,monkeypatch):
    import recompute as module
    requested=[]
    def fixture_read(path,columns=None):
        requested.extend(columns)
        return pd.DataFrame({'timestamp':pd.to_datetime(['2026-01-01'],utc=True),'market_id':['1'],'event_id':['e'],'prediction_id':['a'],'price':[.5],'quantity':[20.],'maker_address':['m'],'taker_address':['t'],'taker_bought':[True]})
    monkeypatch.setattr(module,'read',fixture_read)
    dim=object.__new__(module.Dimensions)
    dim.ids=pd.Index(['a','b']); dim.neg=np.array([1,0]); dim.binary=np.array([True,True]); dim.mid=np.array([1,1])
    result=dim.fills(tmp_path/'boundary.parquet')
    assert len(result)==1
    assert set(requested)=={'timestamp','market_id','event_id','prediction_id','price','quantity','maker_address','taker_address','taker_bought'}

def test_large_day_time_slices_preserve_all_fills_and_first_entry_ties(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from recompute import Dimensions,daily_fill_chunks,daily_entries
    path=tmp_path/'year=2025/month=12/day=24/data.parquet'; path.parent.mkdir(parents=True)
    times=pd.to_datetime(['2025-12-24T02:59:59Z','2025-12-24T03:00:00Z','2025-12-24T03:00:00Z','2025-12-24T23:59:59Z'])
    frame=pd.DataFrame({'timestamp':times,'market_id':['1']*4,'event_id':['e','f','f','e'],'prediction_id':['a','a','b','b'],'price':[.3,.4,.7,.8],'quantity':[2.,3.,3.,100.],'maker_address':['m']*4,'taker_address':['t']*4,'taker_bought':[True]*4})
    pq.write_table(pa.Table.from_pandas(frame),path)
    dim=object.__new__(Dimensions)
    dim.ids=pd.Index(['a','b']); dim.neg=np.array([1,0]); dim.binary=np.array([True,True]); dim.mid=np.array([1,1])
    chunks=list(daily_fill_chunks(path,dim,max_rows=1))
    assert len(chunks)==8 and sum(len(d) for _,d in chunks)==4
    assert max(len(d) for _,d in chunks)==2
    assert len(chunks[1][1])==2  # Both fills tied at 03:00 stay together.
    full=daily_entries(dim.fills(path)).sort_values('event').reset_index(drop=True)
    split=aggregate_entries(pd.concat([daily_entries(d) for _,d in chunks if len(d)],ignore_index=True)).sort_values('event').reset_index(drop=True)
    pd.testing.assert_frame_equal(full,split)

def test_execution_filters_bounded_chunks_without_whole_day_read(tmp_path,monkeypatch):
    import recompute as module
    raw=tmp_path/'raw'
    monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',tmp_path/'out')
    path=raw/'trades/year=2025/month=07/day=01/data.parquet'; path.parent.mkdir(parents=True); path.touch()
    t=pd.Timestamp('2025-07-01T02:00:00Z')
    ev=pd.DataFrame({'id':[0],'token':[0],'t':[t],'c':[.5]})
    one=pd.DataFrame({'token':[0,0,1],'timestamp':pd.to_datetime(['2025-07-01T03:00:00Z']*3),'quantity':[20.,20.,20.],'c':[.6,.7,.9]})
    two=pd.DataFrame({'token':[0],'timestamp':pd.to_datetime(['2025-07-01T03:01:00Z']),'quantity':[20.],'c':[.5]})
    class NeverWholeDay:
        def fills(self,path): raise AssertionError('unbounded full-day price read')
    calls=[]
    def chunks(path,dim):
        calls.append(path)
        yield 'T00',one.copy()
        yield 'T03',two.copy()
    monkeypatch.setattr(module,'daily_fill_chunks',chunks)
    result=module.execution(1,ev,NeverWholeDay())
    primary=result.loc[result.lag=='1h']
    assert len(primary)==1 and primary.iloc[0].px==.7
    assert primary.iloc[0].execution_time==pd.Timestamp('2025-07-01T03:00:00Z')
    assert calls and set(calls)=={path}

def test_token_lookup_matches_strings_without_python_object_index_engine():
    from recompute import Dimensions
    dim=object.__new__(Dimensions)
    dim.ids=pd.Index(pd.array(['10','2','300'],dtype='large_string[pyarrow]'))
    found=dim.token_indexer(pd.Series(['2','missing','10','300',None]))
    assert found.tolist()==[1,-1,0,2,-1]
    assert '_engine' not in dim.ids._cache

def test_isolated_dimension_cache_roundtrip_and_source_guard(tmp_path,monkeypatch):
    import pytest
    import recompute as module
    raw=tmp_path/'raw'; raw.mkdir()
    for name in ['predictions.parquet','markets.parquet']: (raw/name).touch()
    monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',tmp_path/'out')
    dim=object.__new__(module.Dimensions)
    dim.ids=pd.Index(pd.array(['a','b'],dtype='large_string[pyarrow]'))
    dim.neg=np.array([1,0]); dim.mid=np.array([1,1]); dim.resolved=np.array([True,True]); dim.binary=np.array([True,True]); dim.win=np.array([1,0],dtype=np.int8)
    dim.exp=np.array(['2025-06-01','2025-06-01'],dtype='datetime64[ns]'); dim.close=dim.exp.copy(); dim.cat=np.array(['Crypto','Crypto']); dim.metadata={'tokens':2}
    dim.save_cache()
    loaded=module.Dimensions()
    assert loaded.ids.tolist()==dim.ids.tolist() and loaded.metadata==dim.metadata
    for name in ['neg','mid','resolved','binary','win','exp','close','cat']:
        np.testing.assert_array_equal(getattr(loaded,name),getattr(dim,name))
    assert loaded.token_indexer(['b','a']).tolist()==[1,0]
    (raw/'markets.parquet').write_text('changed metadata')
    with pytest.raises(AssertionError): module.Dimensions()

def test_fold_stages_run_in_sequential_checked_processes(monkeypatch):
    import recompute as module
    calls=[]
    monkeypatch.setattr(module.subprocess,'run',lambda argv,**kwargs: calls.append((argv,kwargs)))
    module.run_isolated_fold(1)
    assert [args[-1] for args,_ in calls]==['fold1-selection','fold1-evaluation','fold1-execution','fold1-counterparty','fold1-summary']
    assert all(args[0]==module.sys.executable and kwargs['check'] for args,kwargs in calls)

def test_failed_fold_stage_prevents_later_processes(monkeypatch):
    import pytest
    import recompute as module
    calls=[]
    def failure(argv,**kwargs):
        calls.append(argv[-1])
        raise module.subprocess.CalledProcessError(1,argv)
    monkeypatch.setattr(module.subprocess,'run',failure)
    with pytest.raises(module.subprocess.CalledProcessError): module.run_isolated_fold(1)
    assert calls==['fold1-selection']

def test_execution_windows_cover_frozen_dates_without_overlap():
    from recompute import execution_windows
    for fold,start,end in [(1,'2025-07-01','2026-01-01'),(2,'2026-01-01','2026-03-16')]:
        windows=execution_windows(fold)
        assert windows[0][0]==pd.Timestamp(start,tz='UTC')
        assert windows[-1][1]==pd.Timestamp(end,tz='UTC')
        assert all(hi-lo<=pd.Timedelta(days=7) for lo,hi in windows)
        assert all(a[1]==b[0] for a,b in zip(windows,windows[1:]))

def test_partitioned_execution_preserves_prices_and_global_ids(tmp_path,monkeypatch):
    import recompute as module
    raw=tmp_path/'raw'; monkeypatch.setattr(module,'RAW',raw); monkeypatch.setattr(module,'OUT',tmp_path/'out')
    ev=pd.DataFrame({'id':[40,90],'token':[0,0],'t':pd.to_datetime(['2025-07-07T23:30:00Z','2025-07-08T00:00:00Z']),'c':[.5,.6]})
    prints=pd.DataFrame({'token':[0,0,0],'timestamp':pd.to_datetime(['2025-07-08T00:30:00Z','2025-07-08T00:30:00Z','2025-07-09T00:30:00Z']),'quantity':[20.]*3,'c':[.6,.7,.8]})
    for day in [7,8,9,10]:
        p=raw/f'trades/year=2025/month=07/day={day:02d}/data.parquet'; p.parent.mkdir(parents=True); p.touch()
    def chunks(path,dim):
        day=int(path.parent.name[-2:])
        yield '',prints.loc[prints.timestamp.dt.day==day].copy()
    monkeypatch.setattr(module,'daily_fill_chunks',chunks)
    whole=module.execution(1,ev,None,tmp_path/'whole.parquet')
    parts=[module.execution(1,ev.iloc[[i]].copy(),None,tmp_path/f'part{i}.parquet') for i in range(2)]
    split=pd.concat(parts,ignore_index=True)
    sort=lambda d:d.sort_values(['id','lag']).reset_index(drop=True)
    pd.testing.assert_frame_equal(sort(whole),sort(split))

def test_price_prints_reduce_same_second_before_retaining_chunks(monkeypatch):
    import recompute as module
    d=pd.DataFrame({'token':[0]*100+[1],'timestamp':pd.to_datetime(['2026-02-22T00:00:00Z']*101),'quantity':[20.]*101,'c':np.r_[np.linspace(.5,.7,100),.9]})
    monkeypatch.setattr(module,'daily_fill_chunks',lambda path,dim: [('',d)])
    result=module.execution_prints(None,None,[0])
    assert len(result)==1 and result.iloc[0].c==.7

def test_batch_reuse_rejects_modified_inputs_or_outputs(tmp_path,monkeypatch):
    import pytest
    import recompute as module
    monkeypatch.setattr(module,'OUT',tmp_path)
    evaluation=tmp_path/'evaluation_fold2.parquet'; evaluation.write_bytes(b'original frozen bets')
    part=tmp_path/'executed_fold2_parts/000.parquet'; part.parent.mkdir(); part.write_bytes(b'completed prices')
    module.save_batch_manifest(2,0,100,code_commit='original-code')
    module.verify_batch_manifest(2,0)
    part.write_bytes(b'tampered prices')
    with pytest.raises(AssertionError,match='output changed'): module.verify_batch_manifest(2,0)
    part.write_bytes(b'completed prices'); evaluation.write_bytes(b'changed scored bets')
    with pytest.raises(AssertionError,match='input/scope'): module.verify_batch_manifest(2,0)

def test_diagnostic_projection_preserves_required_arm_returns(tmp_path,monkeypatch):
    import recompute as module
    monkeypatch.setattr(module,'OUT',tmp_path)
    s=pd.DataFrame({'wallet':['skill','pnl','other'],'skill':[True,False,False],'PNL':[False,True,False]})
    ex=pd.DataFrame({'id':[0,1,2,3],'wallet':['skill','skill','pnl','other'],'lag':['0','1h','1h','1h'],'category':['Crypto']*4,'px':[.5]*4,'W':[1.,1.,0.,1.]})
    module.write(ex,tmp_path/'executed_fold2.parquet')
    actual=module.diagnostic_execution(2,s).sort_values('id')
    expected=module.returns(ex).set_index('id').loc[[1,2]]
    assert actual.id.tolist()==[1,2]
    np.testing.assert_allclose(actual[['r','cents_per_share']].to_numpy(dtype=float),expected[['r','cents_per_share']].to_numpy())

def test_stored_outcomes_produce_identical_fair_statistics_and_reject_unknowns():
    import pytest
    from recompute import wallet_tests
    e=pd.DataFrame({'wallet':['a','a','a','b','b','b'],'token':[0,1,2,2,1,0],'W':[1.,0.,1.,1.,0.,1.],'c':[.2,.6,.5,.8,.3,.5]})
    class OriginalMetadata:
        win=np.array([1,0,1],dtype=np.int8)
    original=wallet_tests(e,OriginalMetadata(),min_n=1)
    stored=wallet_tests(e,min_n=1)
    pd.testing.assert_frame_equal(original,stored)
    e.loc[0,'W']=np.nan
    with pytest.raises(AssertionError,match='scored binary'): wallet_tests(e,min_n=1)

def test_cluster_statistics_copy_only_required_fields():
    class RejectWideCopy(pd.DataFrame):
        @property
        def _constructor(self): return RejectWideCopy
        def copy(self,deep=True):
            assert 'unused_payload' not in self.columns, 'unneeded payload copied into statistical working set'
            return super().copy(deep=deep)
    d=RejectWideCopy({'wallet':['a','b','c','d'],'event':['x','y','z','q'],'execution_time':pd.to_datetime(['2025-01-01']*2+['2025-01-02']*2,utc=True),'r':[1.,1.,-1.,-1.],'unused_payload':['x'*10000]*4})
    actual=cluster_stats(d)
    assert actual['N']==4 and actual['mean']==0 and actual['se']==1
