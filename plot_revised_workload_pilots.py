"""Plot actual corrected pilot evidence only; no model fit or synthetic values."""
import argparse,csv,json,sys
from pathlib import Path
sys.path.append('C:/Users/Lenovo/Documents/ChatGPT/499/output/architecture-tools')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
LABELS=['Active HTTP connections','Incomplete HTTP requests','Maximum incomplete age (s)',
        'Accepted connections (count/window)','Completed requests (count/window)']
CATS=['normal','slow','low','medium','high']
TICKS=['Normal','Legit. slow','Attack: 2','Attack: 6','Attack: 10']
COLORS=['#426a9c','#36836a','#bc9143','#cb6546','#954466']


def draw(directory):
    path=directory/'pilot-analysis-v1'
    data=list(csv.DictReader((path/'feature-evidence.csv').open()))
    report=json.loads((path/'pilot-report.json').read_text())
    require=lambda ok,msg:None if ok else (_ for _ in ()).throw(ValueError(msg))
    require(report['status']=='PASS' and len(report['trials'])==15,'Only complete independently audited pilot evidence may be plotted')
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,
        'axes.spines.right':False,'pdf.fonttype':42,'savefig.dpi':300})
    for width,eligible_only in ((1,True),(6,True),(6,False)):
        selected=[r for r in data if int(r['window'])==width and
                  (not eligible_only or r['eligible']=='True') and r['foreground']=='True']
        fig,axes=plt.subplots(2,3,figsize=(10,5.8))
        for ax,feature,label in zip(axes.flat,FEATURES,LABELS):
            for i,(cat,color) in enumerate(zip(CATS,COLORS),1):
                values=np.array([float(r[feature]) for r in selected if r['category']==cat])
                if not len(values):continue
                ax.boxplot([values],positions=[i],widths=.5,showfliers=False,patch_artist=True,
                    boxprops={'facecolor':color,'alpha':.25},medianprops={'color':color,'linewidth':1.7},
                    whiskerprops={'color':color},capprops={'color':color})
                rng=np.random.default_rng(499+i)
                ax.scatter(i+rng.uniform(-.16,.16,len(values)),values,s=10,alpha=.5,c=color,edgecolors='none')
                ax.text(i,.98,f'n={len(values)}',transform=ax.get_xaxis_transform(),ha='center',va='top',fontsize=7)
            ax.set_xticks(range(1,6),TICKS,rotation=25,ha='right');ax.set_ylabel(label)
            ax.set_ylim(bottom=0,top=ax.get_ylim()[1]*1.13)
            ax.grid(axis='y',alpha=.15)
        axes.flat[-1].axis('off')
        axes.flat[-1].text(0,1,'Descriptive workload-validation pilot\n\n'+('Eligible foreground windows.' if eligible_only else 'ALL completed foreground windows.')+'\nNormal: matched 15-second reference period.\nSlow: eventual HTTP 200 status.\nAttacks: unfinished headers, existing generator.\n\n3 trials per category; points are correlated.\nNo classifier trained or scored.\nConfigured counts are not impact levels.',
                           va='top',fontsize=9,linespacing=1.5)
        fig.suptitle(f'Corrected workload pilot — nominal W={width} s',fontsize=13)
        fig.tight_layout(rect=(0,0,1,.95))
        for suffix in ('pdf','png'):
            target=path/(f'five-feature-overlap-w{width}'+('' if eligible_only else '-all-completed')+f'.{suffix}')
            require(not target.exists(),'Do not overwrite figures')
            fig.savefig(target,bbox_inches='tight')
        plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(10,3.6))
    for ax,metric,label,scale in zip(axes,('successRate','p95','successfulResponseThroughputPerSecond'),
                                     ('Request success (%)','Request elapsed p95 (ms)','Successful responses/s'),(100,1000,1)):
        for i,cat in enumerate(CATS,1):
            trials=[r for r in report['trials'] if r['category']==cat]
            values=[(r['active']['elapsedSeconds']['p95'] if metric=='p95' else r['active'][metric]) for r in trials]
            values=[v*scale for v in values if v is not None]
            ax.scatter([i]*len(values),values,color=COLORS[i-1],s=35)
        ax.set_xticks(range(1,6),TICKS,rotation=25,ha='right');ax.set_ylabel(label);ax.grid(axis='y',alpha=.15)
        ax.set_ylim(bottom=0)
        if metric=='successRate':ax.set_ylim(0,105)
    fig.suptitle('Observed legitimate HTTP service during the workload / matched reference',fontsize=11)
    fig.tight_layout(rect=(0,0,1,.9))
    for suffix in ('pdf','png'):fig.savefig(path/f'service-impact.{suffix}',bbox_inches='tight')
    plt.close(fig)
    print('Plots generated from audited actual pilot evidence:',path)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);draw(p.parse_args().directory)
