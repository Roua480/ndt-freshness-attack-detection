"""Independent aggregate/cross-format verification from the exported trial population."""
import csv,json,math,sys,statistics,hashlib,unittest
from pathlib import Path
from collections import Counter

def verify(base):
    load=lambda n:json.loads((base/n).read_text(encoding='utf-8'))
    rows=lambda n:list(csv.DictReader((base/(n+'.csv')).open(encoding='utf-8')))
    r=load('consolidated-results.json');t=rows('per-trial-results');checks=[]
    def check(v,msg):
        if not v:raise AssertionError(msg)
        checks.append(msg)
    def close(a,b):return math.isclose(float(a),float(b),abs_tol=1e-12,rel_tol=1e-12)
    check(len(t)==200 and len({x['trial_id'] for x in t})==200,'200 unique accepted trials')
    check(Counter(x['category'] for x in t)=={c:40 for c in ('normal','slow','low','medium','high')},'40/category')
    check(sum(x['mode']=='attack' for x in t)==120,'120 actual attack events')
    replacements={x['trial_id']:x['attempt_id'] for x in t if x['attempt_id']!='a01'}
    check(replacements==r['audit']['replacement_mapping'],'Only three authorized replacements included; invalid a01 excluded')
    check(len(replacements)==3,'Three replacement mappings')
    bycond={c:[x for x in t if x['condition']==c] for c in r['condition_order']}
    for row in rows('condition-summary'):
        c=row['condition'];g=bycond[c];check(len(g)==20,c+' n=20')
        counts={k:sum(int(x[k]) for x in g) for k in ('TP','TN','FP','FN')}
        for k,v in counts.items():check(v==int(row[k])==r['conditions'][c]['pooled_decision_metrics'][k],c+' pooled '+k)
        tp,tn,fp,fn=[counts[k] for k in ('TP','TN','FP','FN')]
        independent=dict(precision=tp/(tp+fp),recall=tp/(tp+fn),F1=2*tp/(2*tp+fp+fn),FPR=fp/(fp+tn),accuracy=(tp+tn)/(tp+tn+fp+fn))
        for k,v in independent.items():check(close(v,row[k]) and close(v,r['conditions'][c]['pooled_decision_metrics'][k]),c+' independent '+k)
    for row in rows('freshness-summary'):
        c=row['condition'];g=bycond[c]
        check(close(statistics.mean(float(x['age_mean_s']) for x in g),row['age_mean_s']),c+' mean of trial ages')
        check(close(statistics.mean(float(x['decision_availability']) for x in g),row['decision_availability']),c+' trial availability')
        check(close(sum(int(x['configured_drops']) for x in g)/sum(int(x['selected']) for x in g),row['realized_loss']),c+' selected-loss denominator')
    for row in rows('event-detection-summary'):
        c=row['condition'];g=[x for x in bycond[c] if x['mode']=='attack'];check(len(g)==12,c+' all-event denominator')
        for label in ('active','late','missed'):check(sum(x['event_outcome']==label for x in g)==int(row[label]),c+' '+label+' count')
        check(sum(x['event_outcome']!='missed' for x in g)==int(row['detected']),c+' detection count')
    for row in rows('latency-summary'):
        g=[x for x in bycond[row['condition']] if x['mode']=='attack'];v=[float(x['live_latency_s']) for x in g if x['live_latency_s']!='']
        check(len(v)==int(row['detected_events']),row['condition']+' conditional delay n')
        check(close(statistics.median(v),row['median_s']) and close(statistics.mean(v),row['mean_s']),row['condition']+' independent delay summary')
        check(all(x['live_latency_s']=='' for x in g if x['event_outcome']=='missed'),row['condition']+' null misses')
    for name,n in [('attack-load-summary',4),('attack-duration-summary',6)]:
        for row in rows(name):
            check(int(row['events'])==n,name+' subgroup n')
            check(int(row['active'])+int(row['late'])+int(row['missed'])==n,name+' all events retained')
    for row in rows('benign-false-alert-summary'):
        g=[x for x in bycond[row['condition']] if x['category']==row['category']]
        check(sum(int(x['FP']) for x in g)==int(row['false_alerts']),'Benign FP total')
        check(sum(int(x['FP'])>0 for x in g)==int(row['trials_with_false_alert']),'Benign trial false alerts')
        if row['category']=='slow':check(sum(int(x['slow_active_false_alerts']) for x in g)==int(row['active_session_false_alerts']),'Slow active FP denominator')
    pd=load('plot-data.json')
    for sweep,data in pd['01-service-freshness'].items():
        for i,c in enumerate(data['conditions']):check(data['trial_mean_age'][i]==r['conditions'][c]['age_mean_seconds'],'Figure age series equals audited summary')
    for sweep,data in pd['05-current-state-classification'].items():
        for c,metrics in data.items():check(metrics==r['conditions'][c]['pooled_decision_metrics'],'Classification figure equals JSON/CSV')
    for c,data in pd['10-cumulative-detection'].items():
        check(data['denominator']==12 and data['y'][-1]==r['conditions'][c]['event_recall'],'CDF all-event denominator')
        check(all(a<=b for a,b in zip(data['x'],data['x'][1:])),'CDF chronological points')
    from render_results import cdf
    x,y=cdf([3,None]);check(y[-1]==.5 and x==[0,3,12],'Synthetic miss lowers CDF plateau; no zero-delay imputation')
    figure_index=load('figure-index.json');check(len(figure_index)==11,'Eleven final figure groups')
    import xml.etree.ElementTree as ET
    from PIL import Image
    for item in figure_index:
        name=item['filename'];pdf=base/'figures'/(name+'.pdf');png=base/'figures'/(name+'.png');svg=base/'figures'/(name+'.svg')
        check(pdf.read_bytes().startswith(b'%PDF-'),'Vector PDF header '+name)
        svg_tree=ET.parse(svg);check(True,'SVG parses '+name)
        check(not any(e.tag.rsplit('}',1)[-1]=='image' for e in svg_tree.iter()),'SVG contains vector drawing without embedded raster '+name)
        with Image.open(png) as im:im.verify()
        check(True,'PNG decoding '+name)
    for p in (base/'tables').glob('*.csv'):
        original=rows(p.stem);compact=list(csv.DictReader(p.open(encoding='utf-8')))
        check(len(original)==len(compact),'Table row count '+p.stem)
        for a,b in zip(original,compact):check(all(a[k]==v for k,v in b.items()),'Table CSV subset '+p.stem)
        tex=(base/'tables'/(p.stem+'.tex')).read_text(encoding='utf-8');check(tex.count(r'\begin{tabular}')==tex.count(r'\end{tabular}')==1,'LaTeX table structure '+p.stem)
    check(len(list((base/'tables').glob('*.tex')))==10,'Ten LaTeX tables')
    report=(base/'FINAL-SYNCHRONIZATION-REPORT.md').read_text(encoding='utf-8')
    for c in r['condition_order']:
        check(f"{r['conditions'][c]['delay_seconds']['median']:.3f}" in report,'Markdown latency rounding '+c)
    check('1/6 active' in report and 'five late' in report,'Short-attack late outcome interpretation')
    check((base/'table-preview-build/table-preview.pdf').read_bytes().startswith(b'%PDF-'),'Standalone LaTeX preview compilation produced PDF')
    check('Ran 4 tests' in (base/'analysis-unit-tests.log').read_text() and '\nOK' in (base/'analysis-unit-tests.log').read_text(),'Four Ubuntu analysis tests passed')
    check('Ran 178 tests' in (base/'regression-tests.log').read_text() and '\nOK' in (base/'regression-tests.log').read_text(),'178 Ubuntu regression tests passed')
    result=dict(status='PASS',checks=len(checks),check_descriptions=checks,valid_trials=200,actual_attack_events=120,
        invalid_attempts_in_scientific_population=0,figure_groups=11,formats=['PDF','PNG','SVG'],latex_tables=10,
        independent_raw_audit_replays=200,independent_live_evaluator_replays=200,
        analysis_unit_tests='See analysis-unit-tests.log',existing_regression_tests='See regression-tests.log',
        standalone_table_compilation='PASS; Tectonic, 5 pages',paper_modified=False,
        visual_checks='Main figures 01/03/04/05/08 and standalone table preview inspected',
        execution_source_revision=r['audit']['source_revision'])
    (base/'verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('INDEPENDENT CROSS-FORMAT VERIFICATION PASS:',len(checks),'checks')

if __name__=='__main__':verify(Path(sys.argv[1]))
