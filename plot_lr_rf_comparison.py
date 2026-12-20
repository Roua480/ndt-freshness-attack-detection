#!/usr/bin/env python3
"""Verified comparative plots only; no model fitting or input data access."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D


def plot(inputs,output):
    if output.exists():raise ValueError('Plot directory already exists')
    report=json.loads((inputs/'comparison.json').read_text());verify=json.loads((inputs/'verification.json').read_text())
    if verify['status']!='PASS':raise ValueError('Independent verification required')
    output.mkdir(parents=True,exist_ok=False)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.labelsize':9,'axes.titlesize':10,
                         'legend.fontsize':8,'pdf.fonttype':42,'savefig.dpi':300})
    colors={'RF':'#175a8a','LR':'#c56b0b'};x=[w['window_s'] for w in report['windows']]
    def base(title,ylabel,rates=True):
        fig,ax=plt.subplots(figsize=(6.8,4.2));ax.set_title(title);ax.set_xlabel('Nominal observation window W (s)');ax.set_ylabel(ylabel)
        ax.set_xticks(x);ax.set_xlim(0,26);ax.axvspan(12.5,26,color='#eeeeee',zorder=0);ax.axvline(12.5,color='#888888',linestyle=':',linewidth=.8)
        ax.grid(axis='y',alpha=.25)
        if rates:ax.set_ylim(0,1.05)
        fig.text(.5,.012,'Filled circles: primary 1/3/6/8/10 s. Open diamonds/shading: exploratory 15/20/25 s.',ha='center',fontsize=7)
        fig.tight_layout(rect=(0,.045,1,1));return fig,ax
    def series(ax,y,name,policy=None):
        values=[float(z) if z is not None else math.nan for z in y]
        ax.plot(x,values,'--' if policy=='B' else '-',color=colors[name],linewidth=1.5,
                label=name if policy is None else name+' — '+('A eligible' if policy=='A' else 'B operational'))
        ax.scatter(x[:5],values[:5],color=colors[name],s=25,zorder=3)
        ax.scatter(x[5:],values[5:],facecolors='white',edgecolors=colors[name],marker='D',s=32,zorder=3)
    def save(fig,name):
        for ax in fig.axes:
            low,high=ax.get_ylim()
            for line in ax.lines:
                for value in line.get_ydata():
                    if math.isfinite(float(value)) and not low-1e-12<=float(value)<=high+1e-12:
                        raise ValueError('Axis clips a data point')
        for ext in ('png','pdf'):fig.savefig(output/f'{name}.{ext}',bbox_inches='tight')
        plt.close(fig)
    for metric,title,label,filename in [('f1','Validation F1: classification-eligible windows','F1','comparative-f1'),
                                     ('false_positive_rate','Validation FPR: classification-eligible windows','False-positive rate','comparative-fpr')]:
        fig,ax=base(title,label)
        for model in ('RF','LR'):
            values=[w['detectors'][model]['classification_eligible_sample_metrics'][metric] for w in report['windows']]
            series(ax,values,model)
        ax.legend(loc='best');save(fig,filename)
    fig,ax=base('Validation event recall: two attribution policies','Detected events / all 9 actual attacks')
    for model in ('RF','LR'):
        for policy in ('A','B'):
            series(ax,[w['detectors'][model]['policy_'+policy]['end_to_end_offline_event_recall'] for w in report['windows']],model,policy)
    ax.legend(loc='best');save(fig,'comparative-event-recall')
    fig,ax=base('Offline feature-ready detection-opportunity delay','Median delay (s); detected events only',False)
    values=[]
    for model in ('RF','LR'):
        for policy in ('A','B'):
            y=[w['detectors'][model]['policy_'+policy]['median_feature_available_delay_seconds'] for w in report['windows']]
            series(ax,y,model,policy);values.extend(z for z in y if z is not None)
    ax.set_ylim(0,1.18*max(values) if values and max(values)>0 else 1)
    ax.text(.98,.97,'Offline opportunities; not live NDT latency',transform=ax.transAxes,ha='right',va='top',fontsize=8)
    ax.legend(loc='best');save(fig,'comparative-offline-delay')
    data=[]
    for w in report['windows']:
        for model in ('RF','LR'):
            for policy in ('A','B'):
                d=w['detectors'][model];e=d['policy_'+policy]
                data.append(dict(window_s=w['window_s'],detector=model,policy=policy,
                    classification_samples=d['classification_eligible_validation_windows'],
                    sample_f1=d['classification_eligible_sample_metrics']['f1'],sample_fpr=d['classification_eligible_sample_metrics']['false_positive_rate'],
                    event_recall=e['end_to_end_offline_event_recall'],detected_events=e['detected_events'],active=e['active_events'],late=e['late_events'],missed=e['missed_events'],
                    median_feature_available_delay_seconds=e['median_feature_available_delay_seconds']))
    with (output/'plot-data.csv').open('x',newline='') as h:
        writer=csv.DictWriter(h,fieldnames=list(data[0]));writer.writeheader();writer.writerows(data)
    manifest=dict(comparison_sha256=hashlib.sha256((inputs/'comparison.json').read_bytes()).hexdigest(),
                  verification_sha256=hashlib.sha256((inputs/'verification.json').read_bytes()).hexdigest(),
                  matplotlib_version=matplotlib.__version__,all_data_within_axes=True,
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  outputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir()})
    with (output/'plot-manifest.json').open('x') as h:h.write(json.dumps(manifest,indent=2)+'\n')
    print('Created four PNG and four vector PDF comparative figures:',output)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inputs',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();plot(a.inputs,a.output)
