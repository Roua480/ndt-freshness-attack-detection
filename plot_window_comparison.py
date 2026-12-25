"""Plot saved results only; no fitting or result selection. Requires matplotlib."""
import argparse
import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    report=json.loads(args.input.read_text())
    args.output.mkdir(parents=True,exist_ok=False)
    widths=sorted(map(int,report['models']))
    colors={'train':'#426b96','validation':'#c47a28','test':'#177d72'}
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold'})
    fig,axes=plt.subplots(2,3,figsize=(13,7.4))
    panels=[('precision','Precision (%)'),('recall','Recall (%)'),('f1','F1 (%)'),
            ('false_positive_rate','False-positive rate (%)'),('samples','Total windows'),('malicious','Malicious windows')]
    for ax,(key,title) in zip(axes.flat,panels):
        for split,color in colors.items():
            values=[report['models'][str(w)]['splits'][split][key] for w in widths]
            if key not in ('samples','malicious'):values=[v*100 if v is not None else float('nan') for v in values]
            ax.plot(widths,values,marker='o',color=color,label=split.capitalize(),linewidth=1.8)
        ax.set_title(title);ax.set_xticks(widths);ax.set_xlabel('Nominal observation window (s)')
        ax.grid(alpha=.18)
        if key in ('precision','recall','f1'):ax.set_ylim(0,105)
        else:ax.set_ylim(bottom=0)
    axes[0,0].legend(frameon=False)
    fig.suptitle('Exploratory offline five-feature Random Forest comparison',fontsize=16,fontweight='bold',y=.99)
    fig.text(.5,.025,'Same trials and fixed RF settings • Only 2 independent attack trials in each validation/test split\n'
             'Test positive windows: 19, 4, 2, 2 • No live detection-delay inference or final window selection',ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.075,1,.95))
    for suffix in ('png','pdf'):fig.savefig(args.output/('comparison-curves.'+suffix),dpi=180)
    plt.close(fig)
    fig,axes=plt.subplots(3,4,figsize=(12,8))
    for row,split in enumerate(colors):
        for column,w in enumerate(widths):
            ax=axes[row,column];m=report['models'][str(w)]['splits'][split]
            values=[[m['TN'],m['FP']],[m['FN'],m['TP']]]
            ax.imshow([[0,0],[0,0]],cmap='Blues',vmin=0,vmax=1)
            for i in range(2):
                for j in range(2):ax.text(j,i,str(values[i][j]),ha='center',va='center',fontsize=13,fontweight='bold',color='#173f59')
            ax.set_xticks([0,1],['Normal','Attack']);ax.set_yticks([0,1],['Normal','Attack'])
            ax.set_xlabel('Predicted');ax.set_ylabel('Actual')
            ax.set_title(f'{split.capitalize()} · {w} s\nn={m["samples"]}, positive={m["malicious"]}',fontsize=10)
            ax.set_xticks([-.5,.5,1.5],minor=True);ax.set_yticks([-.5,.5,1.5],minor=True)
            ax.grid(which='minor',color='#cad5df');ax.tick_params(which='minor',bottom=False,left=False)
    fig.suptitle('Exploratory confusion matrices — absolute counts',fontsize=16,fontweight='bold')
    fig.tight_layout(rect=(0,0,1,.95))
    for suffix in ('png','pdf'):fig.savefig(args.output/('confusion-matrices.'+suffix),dpi=180)
    plt.close(fig)
    allrows=[];scenarios=[]
    for w in widths:
        model=report['models'][str(w)]
        for split,m in model['splits'].items():allrows.append(dict(nominal_window_s=w,split=split,**m))
        for split,groups in model['by_scenario'].items():
            for mode,m in groups.items():scenarios.append(dict(nominal_window_s=w,split=split,scenario=mode,**m))
    for name,rows in [('split-metrics.csv',allrows),('scenario-metrics.csv',scenarios)]:
        with (args.output/name).open('x',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


if __name__=='__main__':main()
