"""Render audited Ubuntu summaries only; no raw trial access, fitting or metric selection."""
import sys,json,csv,math,hashlib
from pathlib import Path
try:import matplotlib
except ModuleNotFoundError:
    sys.path.append('C:/Users/Lenovo/Documents/ChatGPT/499/output/architecture-tools');import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

SWEEPS=[('interval_s',['B0','I2','I3','I4'],[1,2,3,4],'Synchronization interval (s)'),
    ('delay_s',['B0','D1','D2','D5'],[0,1,2,5],'Added holding delay (s)'),
    ('loss',['B0','L10','L20','L30'],[0,10,20,30],'Configured update loss (%)')]
COLORS=['#0072B2','#D55E00','#009E73','#CC79A7']

def cdf(delays,end=12):
    hits=sorted(x for x in delays if x is not None);n=len(delays)
    return [0]+hits+[end],[0]+[(i+1)/n for i in range(len(hits))]+[len(hits)/n]

def render(base):
    data=json.loads((base/'consolidated-results.json').read_text());require=lambda ok,msg:None if ok else (_ for _ in ()).throw(ValueError(msg))
    require(data['audit']['status']=='PASS','Audited input required');figs=base/'figures';figs.mkdir(exist_ok=True)
    tables=base/'tables';tables.mkdir(exist_ok=True);trials=data['trial_results'];s=data['conditions'];order=data['condition_order']
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'axes.titlesize':8,'axes.labelsize':8,
        'legend.fontsize':6.5,'xtick.labelsize':7,'ytick.labelsize':7,'pdf.fonttype':42,'svg.fonttype':'none',
        'axes.spines.top':False,'axes.spines.right':False,'savefig.dpi':350})
    index=[];plotdata={}
    def finish(fig,name,caption,essential,metrics,values):
        fig.tight_layout(pad=.8)
        for ax in fig.axes:
            if ax.get_xlabel():ax.grid(axis='y',alpha=.17)
        for ext in ('pdf','png','svg'):fig.savefig(figs/(name+'.'+ext),bbox_inches='tight')
        plt.close(fig);index.append(dict(filename=name,caption=caption,essential=essential,metrics=metrics));plotdata[name]=values
    def panels():
        fig,axes=plt.subplots(1,3,figsize=(7.1,2.65))
        for ax,(_,cs,x,label) in zip(axes,SWEEPS):ax.set(xlabel=label,xticks=x,xlim=(min(x)-.08*(max(x)-min(x)),max(x)+.08*(max(x)-min(x))))
        return fig,axes
    def quartiles(ax,x,ds,color,label):
        med=[d['median'] for d in ds];q1=[d['q1'] for d in ds];q3=[d['q3'] for d in ds]
        ax.errorbar(x,med,yerr=[np.array(med)-q1,np.array(q3)-med],fmt='o-',color=color,capsize=2,ms=3,label=label)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        ds=[s[c]['age_mean_seconds'] for c in cs];quartiles(ax,x,ds,COLORS[0],'Trial mean: median/IQR')
        ax.plot(x,[s[c]['age_p95_seconds']['median'] for c in cs],'s--',color=COLORS[1],ms=3,label='Median trial p95')
        ax.set_ylabel('Service information age (s)');ax.set_ylim(0,8);ax.legend();pv[str(cs)]=dict(conditions=cs,trial_mean_age=ds,median_trial_p95=[s[c]['age_p95_seconds']['median'] for c in cs])
    finish(fig,'01-service-freshness','Service_A decision-completion information age. Points show median and IQR of trial means (20 trials/condition); dashed line is median trial p95. Age uses actual observation endpoints, not configured delay.',True,'Measured service age; trial unit',pv)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        for k,label,color in [('availability','Decision availability',COLORS[0])]:
            ax.plot(x,[s[c][k]['mean'] for c in cs],'o-',color=color,ms=3,label=label)
        ax.plot(x,[s[c]['accepted_per_selected'] for c in cs],'s--',color=COLORS[1],ms=3,label='Accepted / selected updates')
        ax.set(ylabel='Fraction',ylim=(0,1.05));ax.legend();pv[str(cs)]={c:dict(availability=s[c]['availability'],accepted_per_selected=s[c]['accepted_per_selected']) for c in cs}
    finish(fig,'02-availability-delivery','Decision availability is completed decisions per actual in-window service read attempt, averaged across 20 trials. Accepted/selected is pooled service update accounting. Missing updates usually leave a readable stale snapshot; neither ratio is the fraction of measurement time covered.',False,'Decision availability and measured acceptance',pv)
    from statistics import median
    def wilson(k,n):
        z=1.959963984540054;p=k/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d;return max(0,c-h),min(1,c+h)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        active=[s[c]['active']/s[c]['attack_events'] for c in cs];ci=[wilson(s[c]['active'],s[c]['attack_events']) for c in cs]
        ax.errorbar(x,active,yerr=[np.array(active)-[v[0] for v in ci],[v[1] for v in ci]-np.array(active)],fmt='o-',color=COLORS[0],capsize=2,ms=3,label='During active attack')
        ax.plot(x,[s[c]['event_recall'] for c in cs],'s--',color=COLORS[1],ms=3,label='Within 60 s horizon')
        ax.set(ylabel='Detected / all attack events',ylim=(0,1.08));ax.legend();pv[str(cs)]={c:dict(active=s[c]['active'],late=s[c]['late'],missed=s[c]['missed'],n=s[c]['attack_events'],active_wilson=ci[i]) for i,c in enumerate(cs)}
    finish(fig,'03-attack-event-detection','Active and within-horizon detection use all 12 independently executed attacks per condition. Error bars are descriptive Wilson 95% intervals for active detection, not decision-level uncertainty. All 120 attacks were detected within 60 s; late alerts remain distinct.',True,'Event recall and active/late outcomes',pv)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        quartiles(ax,x,[s[c]['delay_seconds'] for c in cs],COLORS[0],'Median / IQR')
        for duration,marker,color in [(6,'o',COLORS[1]),(15,'s',COLORS[2])]:
            for c,v in zip(cs,x):
                ys=[r['live_latency_s'] for r in trials if r['condition']==c and r['mode']=='attack' and r['duration_s']==duration and r['live_latency_s'] is not None]
                ax.scatter([v]*len(ys),ys,marker=marker,s=12,color=color,alpha=.45,label=f'{duration} s attack' if c==cs[0] else None)
        ax.set_ylabel('Live first-alert latency (s)');ax.set_ylim(0,10);ax.legend();pv[str(cs)]={c:s[c]['delay_seconds'] for c in cs}
    finish(fig,'04-live-detection-latency','Live latency from independent onset to first attributable positive decision completion; median/IQR and individual attacks, 12 detected events per condition. Short/long markers distinguish 6/15 s attacks. Misses would be null and excluded from conditional latency, but all 120 were detected here.',True,'Actual NDT attack-to-alert latency',pv)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        for k,color,marker in [('precision',COLORS[0],'o'),('recall',COLORS[1],'s'),('F1',COLORS[2],'^')]:
            ax.plot(x,[s[c]['pooled_decision_metrics'][k] for c in cs],marker+'-',color=color,ms=3,label=k)
        ax.set(ylabel='Current-state decision metric',ylim=(0,1));ax.legend();pv[str(cs)]={c:s[c]['pooled_decision_metrics'] for c in cs}
    finish(fig,'05-current-state-classification','Descriptive pooled decision-level precision, recall and F1, comparing predictions to actual attack status at decision completion. Counts pool 20 trials per condition, including unchanged-snapshot decisions; they are not independent repetitions. Unavailable decisions are omitted from confusion counts but retained in availability/event analysis.',True,'Current-state classification effectiveness',pv)
    for field,groups,name,title in [('duration_s',[6,15],'06-attack-duration','Attack duration'),('category',['low','medium','high'],'07-attack-load','Configured attack load')]:
        fig,axes=plt.subplots(1,2,figsize=(7.1,3.0));rates=[];delays=[];labels=[];pv={}
        for c in order:
            rr=[];dd=[];ll=[]
            for value in groups:
                g=[r for r in trials if r['condition']==c and r['mode']=='attack' and r[field]==value];hits=[r for r in g if r['live_latency_s'] is not None]
                rr.append(sum(r['event_outcome']=='active' for r in g)/len(g));dd.append(median(r['live_latency_s'] for r in hits) if hits else np.nan)
                ll.append(f'{sum(r["event_outcome"]=="active" for r in g)}/{len(g)}');pv[c+'_'+str(value)]=dict(n=len(g),detected=len(hits),active=sum(r['event_outcome']=='active' for r in g),median_live_latency=dd[-1])
            rates.append(rr);delays.append(dd);labels.append(ll)
        for ax,array,label,cmap in zip(axes,[rates,delays],['Active event fraction','Median live latency (s)'],['Blues','YlOrBr']):
            image=ax.pcolormesh(np.arange(len(groups)+1)-.5,np.arange(11)-.5,np.asarray(array),cmap=cmap,
                vmin=0,vmax=1 if 'fraction' in label else 10,shading='flat',rasterized=False)
            ax.set_xlim(-.5,len(groups)-.5);ax.set_ylim(9.5,-.5)
            ax.set(yticks=range(10),yticklabels=order,xticks=range(len(groups)),xticklabels=[str(v) for v in groups],xlabel=title,title=label)
            colorbar=fig.colorbar(image,ax=ax,fraction=.04,pad=.04);colorbar.solids.set_rasterized(False)
            for i in range(10):
                for j in range(len(groups)):ax.text(j,i,labels[i][j] if 'fraction' in label else f'{array[i][j]:.2f}',ha='center',va='center',fontsize=7,color='white' if array[i][j]>(.55 if 'fraction' in label else 5.5) else 'black')
        finish(fig,name,f'{title} sensitivity. Left: active detections/all events (all were eventually detected). Right: median live latency among detected events. '+('Six attacks per duration/condition; descriptive subgroup comparison.' if field=='duration_s' else 'Four attacks per load/condition; load denotes configured connections, not measured service-impact severity.'),False,'Balanced subgroup event/latency comparison',pv)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        for cat,key,label,color,marker in [('normal','FPR','Normal: full trial',COLORS[2],'^'),('slow','FPR','Slow: full trial',COLORS[0],'o'),('slow','slow_active_FPR','Slow: active session',COLORS[1],'s')]:
            values=[]
            for c in cs:
                v=[r[key] for r in trials if r['condition']==c and r['category']==cat];values.append(float(np.median(v)))
            ax.plot(x,values,marker+'-',color=color,ms=3,label=label)
        ax.set(ylabel='Median trial false-positive rate',ylim=(0,1.05));ax.legend();pv[str(cs)]={c:[{k:r.get(k) for k in ('trial_id','category','FPR','slow_active_FPR')} for r in trials if r['condition']==c and r['mode']!='attack'] for c in cs}
    finish(fig,'08-benign-false-alerts','Median trial FPR, four normal and four legitimate-slow trials per condition. Active-session FPR uses independent slow-session timestamps at decision completion. A lower active-session FPR under delay can reflect displaced alerts after closure rather than better specificity; all 40 slow trials produced false alerts.',True,'Benign specificity and temporal displacement',pv)
    attacks=[r for r in trials if r['mode']=='attack'];fig,axes=plt.subplots(1,2,figsize=(7.1,2.8));pv={}
    for cat,color in zip(['low','medium','high'],COLORS):
        for duration,marker in [(6,'o'),(15,'s')]:
            g=[r for r in attacks if r['category']==cat and r['duration_s']==duration];hit=[r for r in g if r['live_latency_s'] is not None]
            axes[0].scatter([r['age_mean_s'] for r in hit],[r['live_latency_s'] for r in hit],s=15,marker=marker,color=color,alpha=.6,label=f'{cat}, {duration}s')
            axes[1].scatter([r['age_mean_s'] for r in g],[{'missed':0,'late':1,'active':2}[r['event_outcome']] for r in g],s=15,marker=marker,color=color,alpha=.4)
    axes[0].set(xlabel='Trial mean service age (s)',ylabel='Live latency, detected events (s)',ylim=(0,10));axes[0].legend(ncol=2)
    axes[1].set(xlabel='Trial mean service age (s)',ylabel='Attack event outcome',yticks=[0,1,2],yticklabels=['Missed','Late','Active'],ylim=(-.3,2.3))
    finish(fig,'09-freshness-detection-association','Trial-level measured service age versus live latency and event outcome (120 attacks). Spearman rho='+f'{data["association"]["rho"]:.3f}'+'. This is an exploratory association across controlled conditions, loads and durations, not an independent causal estimate.',False,'Direct measured-freshness/outcome relationship',[{k:r[k] for k in ('trial_id','condition','category','duration_s','age_mean_s','live_latency_s','event_outcome')} for r in attacks])
    fig,axes=panels();pv={}
    for ax,(_,cs,_,_) in zip(axes,SWEEPS):
        for c,color,style in zip(cs,COLORS,['-','--','-.',':']):
            delays=[r['live_latency_s'] for r in attacks if r['condition']==c];x,y=cdf(delays)
            ax.step(x,y,where='post',color=color,ls=style,label=c+' (n=12)');pv[c]=dict(x=x,y=y,denominator=12)
        ax.set(xlabel='Time after independent onset (s)',ylabel='Cumulative detected / all events',xlim=(0,12),ylim=(0,1.05),xticks=[0,3,6,9,12]);ax.legend()
    finish(fig,'10-cumulative-detection','Early-time cumulative detection probability, denominator all 12 events per condition. The view covers 0–12 s of the predefined 60 s horizon; all observed detections occurred by 9.14 s. Missed events would remain in the denominator and lower the plateau.',False,'Probability of alert by elapsed time',pv)
    fig,axes=panels();pv={}
    for ax,(_,cs,x,_) in zip(axes,SWEEPS):
        for policy,key,color,marker in [('Current state','pooled_decision_metrics',COLORS[0],'o'),('Source window','source_window_pooled_metrics',COLORS[1],'s')]:
            ax.plot(x,[s[c][key]['F1'] for c in cs],marker+'-',color=color,ms=3,label=policy)
        ax.set(ylabel='Pooled decision F1',ylim=(0,1));ax.legend();pv[str(cs)]={c:dict(current=s[c]['pooled_decision_metrics'],source=s[c]['source_window_pooled_metrics']) for c in cs}
    finish(fig,'11-source-window-vs-current-state','Source-window classification labels the snapshot observation window and excludes attack closure-straddling windows. Current-state classification labels actual attack status at decision completion and retains stale post-closure alerts as false positives. These answer different questions and must not be conflated.',False,'Temporal classification semantics',pv)
    (base/'plot-data.json').write_text(json.dumps(plotdata,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    (base/'figure-index.json').write_text(json.dumps(index,indent=2)+'\n',encoding='utf-8')
    text=['# Figure index','','Main paper: figures 01, 03, 04, 05 and 08; remaining figures are supplementary options. All exported as PDF, PNG (350 dpi), and SVG.','']
    for item in index:text += [f'## {item["filename"]} — '+('Main paper' if item['essential'] else 'Supplementary'),'',item['caption'],'','Metric / research link: '+item['metrics']+'. Underlying series: `plot-data.json`; original denominators: summary CSVs and per-trial results.','']
    (base/'FIGURE-INDEX.md').write_text('\n'.join(text),encoding='utf-8')
    # Compact publication tables; full-precision CSVs remain authoritative.
    specs=[('experimental-conditions',['condition','interval_s','added_delay_s','configured_loss','trials']),
        ('freshness-summary',['condition','age_mean_s','mean_trial_p95_s','decision_availability','realized_loss']),
        ('condition-summary',['condition','TP','TN','FP','FN','precision','recall','F1','FPR']),
        ('event-detection-summary',['condition','events','active','late','missed','event_recall']),
        ('latency-summary',['condition','detected_events','median_s','q1_s','q3_s','min_s','max_s']),
        ('attack-load-summary',['condition','group','events','active','late','missed','median_latency_s']),
        ('attack-duration-summary',['condition','group','events','active','late','missed','median_latency_s']),
        ('benign-false-alert-summary',['condition','category','trials','trials_with_false_alert','false_alerts','full_trial_FPR','active_session_FPR']),
        ('baseline-relative-summary',['condition','age_mean_change_s','event_recall_change_pp','median_conditional_latency_change_s','F1_change_pp','FPR_change_pp'])]
    labels={'condition':'Condition','interval_s':'Interval (s)','added_delay_s':'Delay (s)','configured_loss':'Loss','trials':'Trials',
        'age_mean_s':'Mean age (s)','mean_trial_p95_s':'Mean p95 (s)','decision_availability':'Availability','realized_loss':'Realized loss',
        'events':'Events','active':'Active','late':'Late','missed':'Missed','event_recall':'Event recall',
        'detected_events':'Detected','median_s':'Median (s)','q1_s':'Q1 (s)','q3_s':'Q3 (s)','min_s':'Min (s)','max_s':'Max (s)',
        'median_latency_s':'Median latency (s)','group':'Group','trials_with_false_alert':'Alert trials','false_alerts':'FP',
        'full_trial_FPR':'Full FPR','active_session_FPR':'Active FPR','age_mean_change_s':'Age change (s)',
        'event_recall_change_pp':'Recall change (pp)','median_conditional_latency_change_s':'Latency change (s)','F1_change_pp':'F1 change (pp)','FPR_change_pp':'FPR change (pp)'}
    for name,cols in specs:
        rows=list(csv.DictReader((base/(name+'.csv')).open()))
        def escaped(v):return str(v).replace('_',r'\_').replace('%',r'\%')
        def value(v):
            if v=='':return r'\textemdash'
            try:
                x=float(v);return str(int(x)) if x.is_integer() else f'{x:.3f}'
            except ValueError:return escaped(v)
        latex=['% Generated from '+name+'.csv; ratios are fractions, pp columns are percentage points.',
            r'\begin{table*}[t]',r'\centering',r'\scriptsize',r'\caption{'+escaped(name.replace('-',' ').capitalize())+r'. Ratios are fractions; times are seconds.}',
            r'\label{tab:'+name+'}',r'\begin{tabular}{'+'l'+'r'*(len(cols)-1)+'}',r'\hline',
            ' & '.join(escaped(labels.get(k,k)) for k in cols)+r' \\',r'\hline']
        latex += [' & '.join(value(row[k]) for k in cols)+r' \\' for row in rows]
        latex += [r'\hline',r'\end{tabular}',r'\end{table*}']
        (tables/(name+'.tex')).write_text('\n'.join(latex)+'\n',encoding='utf-8')
        with (tables/(name+'.csv')).open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows({k:r[k] for k in cols} for r in rows)
    print('RENDER PASS:',len(index),'figures x PDF/PNG/SVG;',len(specs),'LaTeX tables')

if __name__=='__main__':render(Path(sys.argv[1]))
