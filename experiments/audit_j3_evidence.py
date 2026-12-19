"""Read-only offline audit of the J3 evidence archive. No Docker or SQL operations.
Run from a checkout containing the recorded Git revisions. Outputs require a new directory.
"""
import argparse
import csv
import hashlib
import json
import random
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from src.parser.heap import parse_file


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, context):
    if not condition:
        raise ValueError(context)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def pairs(path):
    return [(int(r['id']), r['secret']) for r in rows(path)]


def dt(s):
    return datetime.fromisoformat(s)


def write_csv(path, records):
    require(bool(records), f'No records for {path}')
    fields = list(dict.fromkeys(k for r in records for k in r))
    with path.open('x', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(records)


def regenerate(c):
    # Match the documented generator independently rather than trusting stored CSVs.
    def stream(label):
        return random.Random(int.from_bytes(hashlib.sha256(f"{label}:{c['seed']}".encode()).digest(), 'big'))
    v, d, u = (stream(k) for k in ('values','deletions','updates'))
    used = set()
    def value(prefix):
        while True:
            s = prefix + f'{v.getrandbits(96):024x}'
            if s not in used:
                used.add(s); return s
    n = c['original_rows']
    data = [(i, value('LAB_')) for i in range(1,n+1)]
    deleted = set(d.sample(range(1,n+1),c['selected_deletions']))
    truth = [(i,s) for i,s in data if i in deleted]
    inserts = [(n+i,value('INS_')) for i in range(1,c['inserts']+1)]
    updates = [(i,value('UPD_')) for i in sorted(u.sample([i for i in range(1,n+1) if i not in deleted],c['updates']))]
    return dict(dataset=data,ground_truth=truth,inserts=inserts,updates=updates)


def candidate(r):
    if r['error'] or not r['secret']:
        return None
    try: return int(r['id']),r['secret']
    except (ValueError,TypeError): return None


def independent_score(records, truth):
    # Separate implementation of the recorded explicit-claim policy, using sets.
    P, R, U = set(), set(), set()
    diag = Counter({k:0 for k in ('partial_entries','incomplete_entries','duplicate_entries','metadata_entries','live_entries','unsupported_entries')})
    for r in records:
        m,s,f = r['method'],r['status'],r['lp_flags']
        if m not in ('pointer','residual'):
            diag['unsupported_entries']+=1; continue
        if m=='pointer' and f in ('unused','redirect','dead') and not any(r[k] for k in ('id','secret','error')):
            diag['metadata_entries']+=1; continue
        if f != {'pointer':'normal','residual':'none'}[m]:
            diag['unsupported_entries']+=1; continue
        if m=='residual' and s in ('partial','duplicate'):
            diag[s+'_entries']+=1; continue
        if s not in {'pointer':('live','deleted'),'residual':('deleted','unknown')}[m]:
            diag['incomplete_entries' if r['error'] else 'unsupported_entries']+=1; continue
        pair = candidate(r)
        if pair is None:
            diag['incomplete_entries']+=1; continue
        if s=='live': diag['live_entries']+=1
        elif s=='unknown': U.add(pair)
        elif m=='pointer': P.add(pair)
        else: R.add(pair)
    p=P&truth; a=(R&truth)-p; both=(P|R)&truth; fp=(P|R)-truth
    n=len(truth)
    result=dict(deleted_rows=n,pointer_recovered=len(p),residual_additional_recovered=len(a),combined_recovered=len(both),
        pointer_recovery_rate=100*len(p)/n,residual_additional_recovery_rate=100*len(a)/n,combined_recovery_rate=100*len(both)/n,
        false_positives=len(fp),pointer_false_positives=len(P-truth),residual_false_positives=len(R-truth),
        unknown_candidates=len(U),unknown_exact_matches=len(U&truth),unknown_additional_exact_matches=len((U&truth)-both),**diag)
    return result,fp


def check_snapshot(directory, stem):
    raw = (directory/(stem+'.heap')).read_bytes()
    meta = read_json(directory/(stem+'.json'))
    require(meta['sha256']==sha(raw) and meta['bytes']==len(raw) and len(raw)==8192*meta['pages'] and meta['checkpoint_then_copy'] is True, f'Integrity mismatch: {directory}/{stem}')
    pages,recs = parse_file(directory/(stem+'.heap')) # unchanged repository parser; not independently implemented
    require(len(pages)==meta['pages'] and not any(p.get('error') for p in pages), f'Page error: {directory}/{stem}')
    fresh = [{k:'' if v is None else str(v) for k,v in r.items()} for r in recs]
    stored = rows(directory/(stem+'_parser.csv'))
    require(fresh==stored, f'Reparse disagreement: {directory}/{stem}')
    return meta,stored


def version_status(c):
    result={}
    for file,digest in c['versions_sha256'].items():
        blob=subprocess.check_output(['git','show',c['git_head']+':'+file],cwd=REPO)
        if sha(blob)==digest: mode='exact'
        elif sha(blob.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))==digest: mode='CRLF-equivalent'
        else: mode='mismatch'
        result[file]=mode
    require('mismatch' not in result.values(), f'Unmatched code hash: {c["trial_id"]}')
    for file in ('src/parser/heap.py','src/parser/__main__.py'):
        blob=subprocess.check_output(['git','show',c['git_head']+':'+file],cwd=REPO)
        require(blob.replace(b'\r\n',b'\n')==(REPO/file).read_bytes().replace(b'\r\n',b'\n'), 'Current parser differs from recorded version')
    return result


def count_expected(c):
    scope=c['condition']; rep=c['repetition']; seed=c['seed']; idle=c['idle_minutes']; work=c['workload']
    require(1<=rep<=5 and seed==41+rep and c['original_rows']==1000 and c['selected_deletions']==(0 if scope=='E1' else 100) and not c['paired_vacuum'] and c['image']=='postgres:16',f'Unexpected config {c}')
    workloads={'none':(0,0),'insert-100':(100,0),'insert-500':(500,0),'update-100':(0,100),'update-500':(0,500)}
    require((c['inserts'],c['updates'])==workloads[work] and (scope=='E5')==(work!='none') and (idle in (0,1,5,10) if scope=='E4' else idle==0),f'Bad workload {c}')
    tag=f'e4-idle{idle}' if scope=='E4' else f'e5-{work}' if scope=='E5' else scope.lower()
    require(c['trial_id']==f'{tag}-r{rep:02d}-s{seed}', f'Bad identity {c}')
    return f'{scope}: {idle} min' if scope=='E4' else f'{scope}: {work}' if scope=='E5' else scope


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--evidence',type=Path,required=True)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args(); root=args.evidence.resolve(); out=args.out.resolve()
    require(not out.is_relative_to(root),'Output must not be within evidence')
    require(not out.exists(), f'Output directory exists: {out}')
    configs=sorted(root.rglob('config.json')); require(configs,'No trial configs')
    formal=[]; attempts=[]; manifest=[]; pilot=[]; versions=[]
    fixture_by_seed={}; envs=set(); expected_groups={'E2',*(f'E4: {m} min' for m in (0,1,5,10)),*(f'E5: {w}' for w in ('insert-100','insert-500','update-100','update-500'))}
    for cfg in configs:
        d=cfg.parent; rel=d.relative_to(root).as_posix(); scope=rel.split('/')[0]; c=read_json(cfg); group=count_expected(c)
        attempt=c.get('attempt','original'); require(d.name==c['trial_id']+('' if attempt=='original' else '--'+attempt),f'Unexpected directory {rel}')
        expected_scope={'E1':'pilot-e1','E2':'formal-e2','E4':'formal-e4','E5':'formal-e5'}[c['condition']]
        require(scope==expected_scope or (scope=='pilot-e2' and c['condition']=='E2' and c['repetition']==1),f'Unexpected scope {rel}')
        if c['condition']=='E4': require(d.parent.name==f"idle-{c['idle_minutes']}m", f'Incorrect directory condition {rel}')
        if c['condition']=='E5': require(d.parent.name==c['workload'], f'Incorrect directory workload {rel}')
        v=version_status(c)
        versions.extend(dict(attempt_path=rel,trial_id=c['trial_id'],git_head=c['git_head'],file=k,recorded_sha256=c['versions_sha256'][k],match=m) for k,m in v.items())
        fixtures=regenerate(c)
        for k,expected in fixtures.items(): require(pairs(d/(k+'.csv'))==expected,f'Fixture differs from seed: {rel}/{k}')
        dataset=dict(fixtures['dataset']); truth=set(fixtures['ground_truth']); prior=fixture_by_seed.setdefault(c['seed'],(fixtures['dataset'],None))
        require(prior[0]==fixtures['dataset'], f'Dataset misaligned {rel}')
        if truth:
            if prior[1] is None: fixture_by_seed[c['seed']]=(prior[0],truth)
            else: require(prior[1]==truth,f'Deletion selection differs across conditions: {rel}')
        exe=read_json(d/'execution.json'); events=exe['events']; labels=[x['event'] for x in events]; emap={x['event']:x for x in events}
        rec=dict(scope=scope,group=group,trial_id=c['trial_id'],attempt=attempt,attempt_path=rel,seed=c['seed'],repetition=c['repetition'],condition=c['condition'],idle_minutes=c['idle_minutes'],workload=c['workload'],git_head=c['git_head'],runner_hash=c['versions_sha256']['experiments/run_j3_trials.py'],code_hash_matches=True,fixture_regenerated=True,events=';'.join(labels),duration_seconds=exe['duration_seconds'],started_utc=c['started_utc'])
        if 'failed' in labels:
            require('completed' not in labels and not (d/'evaluation.csv').exists(),f'Unexpected failed evidence {rel}')
            rec.update(status='failed',failure=emap['failed']['error'],delete_recorded='delete_committed' in labels); attempts.append(rec); continue
        require(labels.count('completed')==1 and labels[-1]=='completed',f'Incomplete or cleanup failed: {rel}')
        env=read_json(d/'environment.json'); envs.add(json.dumps(env,sort_keys=True))
        require(env['version'].startswith('PostgreSQL 16.16 ') and env['block_size']=='8192' and env['segment_size']=='1GB' and env['autovacuum']=='off' and env['checksums']=='off' and env['network']=='none' and env['data_storage']=='tmpfs' and env['encoding']=='UTF8',f'Unexpected environment {rel}')
        before,br=check_snapshot(d,'before_delete'); base=read_json(d/'e1_validation.json')
        ptr=[r for r in br if r['method']=='pointer']; require(all(r['status']=='live' and r['lp_flags']=='normal' and candidate(r) is not None for r in ptr),f'Baseline pointer error {rel}')
        require(Counter(candidate(r) for r in ptr)==Counter(fixtures['dataset']) and base=={'expected_rows':1000,'decoded_rows':1000,'exact_match':True},f'E1 mismatch {rel}')
        require(not [r for r in br if r['method']=='residual'],f'Unexpected baseline residuals {rel}')
        wall_total=(dt(emap['completed']['time_utc'])-dt(c['started_utc'])).total_seconds()
        rec.update(status='completed',baseline_exact=True,before_pages=before['pages'],before_bytes=before['bytes'],before_sha256=before['sha256'],postgres_version=env['version'],image_id=env['image_id'],block_size=env['block_size'],autovacuum=env['autovacuum'],checksums=env['checksums'],network=env['network'],data_storage=env['data_storage'],wall_total_seconds=wall_total,wall_total_minus_monotonic_seconds=wall_total-exe['duration_seconds'],total_clock_flag=abs(wall_total-exe['duration_seconds'])>2)
        if c['condition']=='E1':
            require('delete_committed' not in labels and not (d/'evaluation.csv').exists(),f'E1 contains deletion: {rel}')
            rec.update(snapshot_hash_ok=True,reparse_exact=True); attempts.append(rec); pilot.append(rec); continue
        keys=['delete_committed','snapshot_started','verified_after_snapshot','completed']; require(all(labels.count(k)==1 for k in keys) and [labels.index(k) for k in keys]==sorted(labels.index(k) for k in keys),f'Bad event order {rel}')
        require(emap['delete_committed']['count']==100,'Incorrect deleted count')
        snap=emap['snapshot_started']; mono=snap['seconds_since_delete_commit']; wall=(dt(snap['time_utc'])-dt(emap['delete_committed']['time_utc'])).total_seconds()
        if c['condition']=='E4': require(mono>=c['idle_minutes']*60-0.001 and mono<=c['idle_minutes']*60+1,f'Unexpected monotonic wait {rel}')
        expected_live=900+c['inserts']; require(emap['verified_after_snapshot']['value']==f'{expected_live}|0',f'SQL count differs {rel}')
        after,ar=check_snapshot(d,'after_condition')
        require(before['relfilenode']==after['relfilenode'] and before['source']==after['source'],f'Relation changed {rel}')
        wall_order=dt(before['time_utc'])<=dt(emap['delete_committed']['time_utc'])<=dt(snap['time_utc'])<=dt(after['time_utc'])<=dt(emap['verified_after_snapshot']['time_utc'])<=dt(emap['completed']['time_utc'])
        require(wall_order, f'Wall order violated {rel}')
        live={i:s for i,s in dataset.items() if (i,s) not in truth}; live.update(fixtures['inserts']); live.update(fixtures['updates'])
        live_parsed=[candidate(r) for r in ar if r['method']=='pointer' and r['status']=='live']; require(Counter(live_parsed)==Counter(live.items()),f'Current live tuples mismatch {rel}')
        scores,fp=independent_score(ar,truth); actual=rows(d/'evaluation.csv'); require(len(actual)==1,f'Unexpected evaluation rows {rel}')
        actual=actual[0]; require(actual['trial']==c['trial_id'] and actual['condition']==c['condition'] and actual['mode']=='parser' and int(actual['total_rows'])==1000,f'Wrong evaluation ID {rel}')
        require(all(float(actual[k])==float(value) for k,value in scores.items()),f'Recomputed evaluation differs: {rel}')
        update_old={(i,dataset[i]) for i,_ in fixtures['updates']}; fp_old=fp&update_old
        rec.update(snapshot_hash_ok=True,reparse_exact=True,independent_scores_exact=True,live_pairs_exact=True,sql_verified=emap['verified_after_snapshot']['value'],event_order_ok=True,wall_order_ok=wall_order,after_pages=after['pages'],after_bytes=after['bytes'],after_sha256=after['sha256'],idle_monotonic_seconds=mono,idle_wall_seconds=wall,idle_wall_minus_monotonic_seconds=wall-mono,idle_clock_flag=abs(wall-mono)>1,fp_updated_old_exact=len(fp_old),fp_other=len(fp-fp_old),all_expected_updated_old_claimed=fp_old==update_old,**scores)
        attempts.append(rec)
        if scope.startswith('formal-'): formal.append(rec)
        else: pilot.append(rec)
    require(len(envs)==1,f'Heterogeneous database settings ({len(envs)})')
    require(len(formal)==45 and len({r['trial_id'] for r in formal})==45 and len(pilot)==2 and len(attempts)==48,'Unexpected number of formal trials, pilots or attempts')
    grouped=defaultdict(list)
    for r in formal: grouped[r['group']].append(r)
    require(set(grouped)==expected_groups,'Missing or unexpected conditions')
    summaries=[]
    for key,items in sorted(grouped.items()):
        require(sorted(r['seed'] for r in items)==list(range(42,47)), f'Invalid seeds {key}')
        s=dict(group=key,condition=items[0]['condition'],idle_minutes=items[0]['idle_minutes'],workload=items[0]['workload'],trials=len(items),target_deleted_total=sum(r['deleted_rows'] for r in items))
        for field in ('pointer_recovered','residual_additional_recovered','combined_recovered','false_positives','fp_updated_old_exact','fp_other','unknown_additional_exact_matches','duplicate_entries'):
            s[field+'_sum']=sum(r[field] for r in items)
        for field in ('pointer_recovery_rate','residual_additional_recovery_rate','combined_recovery_rate','false_positives','idle_monotonic_seconds','after_pages'):
            v=[r[field] for r in items]; s.update({field+'_median':median(v),field+'_min':min(v),field+'_max':max(v)})
        summaries.append(s)
    for p in sorted(root.rglob('*')):
        if p.is_file(): manifest.append(dict(path=p.relative_to(root).as_posix(),size_bytes=p.stat().st_size,sha256=sha(p.read_bytes())))
    out.mkdir(parents=True)
    write_csv(out/'per_trial.csv',formal); write_csv(out/'summary.csv',summaries); write_csv(out/'attempts.csv',attempts); write_csv(out/'pilots.csv',pilot); write_csv(out/'evidence_manifest.csv',manifest); write_csv(out/'code_versions.csv',versions)
    anomalies=[r for r in attempts if r.get('idle_clock_flag') or r.get('total_clock_flag') or r['status']=='failed']
    write_csv(out/'anomalies.csv',anomalies)
    report=dict(formal_trials=len(formal),pilot_trials=len(pilot),attempts=len(attempts),failed_attempts=sum(r['status']=='failed' for r in attempts),verified_snapshots=sum(1+(r['condition']!='E1') for r in attempts if r['status']=='completed'),manifest_files=len(manifest),git_heads=dict(Counter(r['git_head'] for r in formal)),version_hash_matches=dict(Counter(r['match'] for r in versions)),environment=json.loads(next(iter(envs))),clock_flag_trials=[r['attempt_path'] for r in anomalies if r['status']=='completed'],formal_fp_total=sum(r['false_positives'] for r in formal),formal_fp_updated_old=sum(r['fp_updated_old_exact'] for r in formal))
    (out/'audit_summary.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__': main()
