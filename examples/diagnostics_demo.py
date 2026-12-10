"""Executable synthetic examples for supplementary research APIs.

Run from the repository root after installing requirements-experiments.txt:
    python examples/diagnostics_demo.py

Every quote and return is generated. These checks do not reproduce empirical
estimates. The compact clustering example demonstrates the API, not the full
session study or its chronological training sample.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from src.diagnostics import statistics as stats, pressure as pr, clustering as cl


def run():
    checks = {}
    def record(name, passed):
        if not passed:
            raise AssertionError(name)
        checks[name] = True
    x=np.linspace(-.1,.1,80); y=.002+1.04*x+.001*np.sin(np.arange(80))
    a=stats.fit_ols(x,y)
    record('statistics_t_quantile_scipy',abs(stats.student_t_ppf(.975,196)-t.ppf(.975,196))<1e-10)
    record('statistics_holdout_identity',abs(stats.holdout_metrics(y,x,a['beta'])['identity_residual'])<1e-16)
    try: stats.coefficients([1,1,1],[1,2,3])
    except ValueError: checks['statistics_constant_regressor_rejected']=True
    else: raise AssertionError('constant regressor accepted')

    # Every price, quote size and observation below is generated, not market data.
    zone='Australia/Sydney'; date='2026-10-09'; delta=pd.Timedelta(seconds=5)
    labels=pd.date_range(f'{date} 09:59:55',f'{date} 16:00:00',freq=delta,tz=zone).tz_convert('UTC')
    i=np.arange(len(labels)); mid=100+np.cumsum(.01*np.sin(i*.23)+.007*np.cos(i*.17))
    canonical=pd.DataFrame({'ric':'NQc1','label_time_utc':labels,'source_row':i+1,'assumed_available_time':labels+delta,'quote_valid':True,'depth_valid':True,'bid':mid-.125,'ask':mid+.125,'mid':mid,'bid_size':100+20*np.sin(i*.09),'ask_size':100+20*np.cos(i*.11)})
    tc={'target_date_sydney':date,'display_and_log_timezone':zone}
    d=pr.build_dataset(canonical,tc)
    p,co=pr.fit_predictions(d)
    met,cmp,gate=pr.evaluate(p)
    record('pressure_clock',bool((p.prior_assumed_available_time<p.decision_time_utc).all() and (p.future_assumed_available_time>p.decision_time_utc).all()))

    # Compact feature example with sufficient pre-session hedge history.
    config=json.loads((root/'config/research_parameters.json').read_text())
    config['time']['session_end_exclusive']='10:05:00'
    start=pd.Timestamp(f'{date} 10:00:00',tz=zone).tz_convert('UTC')
    feature_labels=pd.date_range(start,start+pd.Timedelta(minutes=5),freq=delta,inclusive='left')
    hedge_labels=pd.date_range(start-pd.Timedelta(minutes=6),feature_labels[-1],freq=delta)
    rows=[]
    for ric, asset, labs, base in [('NDQ.AX','ETF',feature_labels,64),('NDQ.CHA','ETF',feature_labels,64),('NQc1','FUT',hedge_labels,31000),('AUD=','FX',hedge_labels,.7)]:
     for j,label in enumerate(labs):
      if asset=='ETF':
       bid=64+j//20*.02; ask=bid+.01*(1+j%3); bs=100+j%7; ass=120+j%11
      else:
       bid=base*(1+1e-5*np.sin(j*.13)); ask=bid+(1 if ric=='NQc1' else .00004); bs=100; ass=120
      raw={'Close Bid':str(bid),'Close Ask':str(ask),'Close Bid Size':str(bs),'Close Ask Size':str(ass)}
      if asset=='ETF':
       raw['Close Bid']=format(bid,'.2f'); raw['Close Ask']=format(ask,'.2f')
      rows.append({'ric':ric,'asset_class':asset,'label_time_utc':label,'source_row':j+1,'assumed_available_time':label+delta,'quote_valid':True,'depth_valid':True,'in_research_session':asset=='ETF','raw_fields':json.dumps(raw),'session_segment':'open'})
    feature_canonical=pd.DataFrame(rows)
    f,windows,missing=cl.build_features(feature_canonical,config)
    record('clustering_feature_builder',len(f)==60 and f.feature_valid.all() and len(windows)==120 and not missing)
    f['fit_phase']=np.where(np.arange(len(f))<40,'train','transfer')
    f['block']=np.where(np.arange(len(f))<20,'10_12',np.where(np.arange(len(f))<40,'12_14','14_16'))
    f['session_segment']=np.where(np.arange(len(f))<20,'open',np.where(np.arange(len(f))<50,'middle','close'))
    labels,meta,centers=cl.fit_variant(f,'main_k3',cl.FEATURES)
    record('clustering_seed_preserved',meta['seed']==3666)
    rules,cuts=cl.build_rules(f)
    assign=pd.DataFrame({'main_k3':labels,'repeat':labels.copy()})
    ag,cross=cl.agreement_tables(f,assign,rules)
    record('clustering_agreement',bool(ag.loc[ag.comparator.eq('repeat'),'adjusted_rand_index'].eq(1).all()) and not cross.empty)
    profiles=cl.state_profiles(f,assign)
    record('clustering_profiles',not profiles.empty)
    errors={'ax':{'bps':np.sin(np.arange(len(f)))+.1},'cha':{'bps':np.cos(np.arange(len(f)))+.2}}
    groups=pd.DataFrame({'main_k3':labels})
    gm=cl.group_metrics(f,groups,errors)
    record('clustering_group_metrics',not gm.empty and np.isfinite(gm.rmse).all())
    record('clustering_default_fit_params',cl.KWARGS=={'n_init':20,'algorithm':'lloyd','max_iter':300,'tol':1e-4})

    return {'synthetic': True, 'checks': checks, 'pressure_rows': len(d),
            'pressure_eligible': int(d.eligible.sum()), 'clustering_rows': len(f)}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
