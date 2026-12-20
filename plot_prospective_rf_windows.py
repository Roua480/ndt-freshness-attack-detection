#!/usr/bin/env python3
"""Publication PNG/vector PDF plots from verified comparison JSON only; no fitting."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import math
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


def plot(inputs,output):
    if output.exists():raise ValueError('Plot output already exists')
    report=json.loads((inputs/'comparison.json').read_text())
    check=json.loads((inputs/'verification.json').read_text())
    if check['status']!='PASS':raise ValueError('Independent verification PASS required')
    rows=[]
    for window in report['results']:
        candidate=next(c for c in window['candidates'] if c['candidate_id']==window['selection']['candidate_id'])
        rows.append(dict(window_s=window['nominal_window_s'],candidate=candidate['candidate_id'],
            f1=candidate['splits']['validation']['f1'],recall=candidate['splits']['validation']['recall'],
            fpr=candidate['splits']['validation']['false_positive_rate'],
            validation_samples=candidate['splits']['validation']['samples'],**candidate['validation_events']))
    output.mkdir(parents=True,exist_ok=False)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.labelsize':9,'axes.titlesize':10,
                         'legend.fontsize':8,'pdf.fonttype':42,'ps.fonttype':42,'savefig.dpi':300})
    x=[r['window_s'] for r in rows]
    def base(title,ylabel,unit=True):
        fig,ax=plt.subplots(figsize=(6.8,4.0))
        ax.set_title(title);ax.set_xlabel('Nominal observation window W (s; source-count grouping)');ax.set_ylabel(ylabel)
        ax.set_xticks(x);ax.set_xlim(0,26);ax.axvspan(12.5,26,color='#efefef',zorder=0)
        ax.axvline(12.5,color='#888888',linestyle=':',linewidth=.8)
        ax.grid(axis='y',alpha=.25)
        if unit:ax.set_ylim(0,1.05)
        fig.text(.5,.015,'RF configuration selected by validation F1 at each W; final window not selected.',ha='center',fontsize=7)
        fig.tight_layout(rect=(0,.045,1,1));return fig,ax
    def series(ax,key,color,label=None,style='-'):
        y=[float(r[key]) if r[key] is not None else math.nan for r in rows]
        ax.plot(x[:5],y[:5],style,color=color,linewidth=1.5,label=label)
        ax.plot(x[4:],y[4:],'--',color=color,linewidth=1.3)
        ax.scatter(x[:5],y[:5],color=color,s=28,zorder=3)
        ax.scatter(x[5:],y[5:],facecolors='white',edgecolors=color,marker='D',s=32,zorder=3)
    def legend_candidates(ax,extra=None):
        markers=[Line2D([],[],color='#333333',marker='o',linestyle='None',label='Primary: 1–10 s'),
                 Line2D([],[],color='#333333',marker='D',markerfacecolor='white',linestyle='None',label='Exploratory: 15–25 s')]
        if extra:markers=extra+markers
        ax.legend(handles=markers,loc='best',framealpha=.9)
    def save(fig,name):
        for axis in fig.axes:
            lower,upper=axis.get_ylim()
            for line in axis.lines:
                for value in line.get_ydata():
                    if math.isfinite(float(value)) and not lower-1e-12<=float(value)<=upper+1e-12:
                        raise ValueError('Plot axis would clip a data point: '+name)
        for ext in ('png','pdf'):fig.savefig(output/f'{name}.{ext}',bbox_inches='tight')
        plt.close(fig)
    for key,title,label,name in [('f1','Validation source-window F1','F1','validation-f1'),
                               ('recall','Validation source-window recall','Recall / TPR','validation-recall'),
                               ('fpr','Validation source-window false-positive rate','False-positive rate','validation-fpr')]:
        fig,ax=base(title,label);series(ax,key,'#175a8a')
        if key=='fpr':
            for r in rows:ax.annotate(f'{100*r[key]:.2f}%',(r['window_s'],r[key]),xytext=(0,8),textcoords='offset points',ha='center',fontsize=7)
        legend_candidates(ax);save(fig,name)
    fig,ax=base('Validation attack-event coverage and recall','Fraction of events')
    items=[('source_window_coverage','#6b6b6b','Source-window coverage'),
           ('conditional_detector_event_recall','#d17b0f','Conditional detector event recall'),
           ('end_to_end_offline_event_recall','#175a8a','All-event offline recall')]
    for key,color,label in items:series(ax,key,color,label)
    if all(r['source_window_coverage']==r['end_to_end_offline_event_recall'] for r in rows):
        ax.text(.98,.05,'Coverage and all-event recall coincide here.',transform=ax.transAxes,ha='right',fontsize=8)
    legend_candidates(ax,[Line2D([],[],color=color,label=label) for _,color,label in items]);save(fig,'event-recall')
    fig,ax=base('Offline reconstructed detection-opportunity delay','Median delay (s), detected events only',False)
    series(ax,'median_window_end_delay_seconds','#175a8a','Window end')
    series(ax,'median_feature_available_delay_seconds','#d17b0f','Feature available',':')
    delay_values=[r[k] for r in rows for k in ('median_window_end_delay_seconds','median_feature_available_delay_seconds') if r[k] is not None]
    ax.set_ylim(0,max(delay_values)*1.15 if delay_values and max(delay_values)>0 else 1)
    for r in rows:
        if r['median_window_end_delay_seconds'] is not None:
            ax.annotate('n='+str(r['detected_events']),(r['window_s'],r['median_window_end_delay_seconds']),
                        xytext=(0,8),textcoords='offset points',ha='center',fontsize=7)
    legend_candidates(ax,[Line2D([],[],color='#175a8a',label='Window end − attack start'),
                          Line2D([],[],color='#d17b0f',linestyle=':',label='Feature available − attack start')])
    ax.text(.98,.97,'Offline source opportunities; not live NDT latency',transform=ax.transAxes,va='top',ha='right',fontsize=8)
    save(fig,'offline-delay')
    with (output/'plot-data.csv').open('x',newline='',encoding='utf-8') as h:
        w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    manifest=dict(comparison_sha256=hashlib.sha256((inputs/'comparison.json').read_bytes()).hexdigest(),
                  verification_sha256=hashlib.sha256((inputs/'verification.json').read_bytes()).hexdigest(),
                  matplotlib_version=matplotlib.__version__,all_plotted_data_within_axes=True,
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  outputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir()})
    with (output/'plot-manifest.json').open('x') as h:h.write(json.dumps(manifest,indent=2)+'\n')
    print('Saved five PNG and five vector PDF plots:',output)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inputs',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();plot(a.inputs,a.output)
