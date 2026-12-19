"""Render paper-ready figures from the independently audited CSVs (requires matplotlib)."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

NAVY = '#24395B'
TEAL = '#087F8C'
GOLD = '#D68B19'
GRAY = '#667085'


def load(path):
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def setup(title, subtitle, ylabel='Recovery rate (%)', height=3.8):
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.labelsize':10,
                         'pdf.fonttype':42,'svg.fonttype':'none','axes.spines.top':False,
                         'axes.spines.right':False})
    fig, ax = plt.subplots(figsize=(7.1,height), layout='constrained')
    fig.suptitle(title, fontsize=14, weight='bold', color=NAVY)
    ax.set_title(subtitle, fontsize=9, color=GRAY, pad=11)
    ax.set_ylabel(ylabel)
    ax.grid(axis='y',alpha=.2); ax.set_axisbelow(True)
    return fig,ax


def save(fig, output, name):
    for extension in ('pdf','png'):
        path=output/f'{name}.{extension}'
        if path.exists(): raise FileExistsError(path)
        fig.savefig(path,dpi=300,facecolor='white')
    plt.close(fig)


def bar_summary(rows, ax, labels):
    x=np.arange(len(rows)); w=.33
    for off,field,color,label in ((-w/2,'pointer_recovery_rate',NAVY,'Pointer only'),(w/2,'combined_recovery_rate',TEAL,'Combined')):
        mids=np.array([float(r[field+'_median']) for r in rows]); mins=np.array([float(r[field+'_min']) for r in rows]); maxs=np.array([float(r[field+'_max']) for r in rows]);
        ax.bar(x+off,mids,w,color=color,label=label,yerr=np.array([mids-mins,maxs-mids]),capsize=3,error_kw={'ecolor':'#202938','lw':1})
        for pos,m,hi in zip(x+off,mids,maxs): ax.text(pos,hi+2,f'{m:g}%',ha='center',va='bottom',fontsize=9,color=color,weight='bold')
    ax.set_xticks(x,labels); ax.set_ylim(0,117); ax.set_yticks([0,25,50,75,100]); ax.legend(loc='upper center', bbox_to_anchor=(.5,-.14), ncol=2, frameon=False)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--audit',type=Path,required=True); p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    summary={r['group']:r for r in load(a.audit/'summary.csv')}; trials=load(a.audit/'per_trial.csv'); out=a.out; out.mkdir(parents=True,exist_ok=True)
    e2=sorted((r for r in trials if r['condition']=='E2'),key=lambda r:int(r['seed']))
    fig,ax=setup('E2 | Immediate recovery after committed deletion','Five fresh trials; 100 selected records per trial; both methods coincide')
    x=np.arange(5); ax.axhline(50,color=GOLD,ls='--',lw=1.3,label='H1 threshold (50%)')
    ax.scatter(x,[float(r['combined_recovery_rate']) for r in e2],s=75,facecolors=TEAL,edgecolors=NAVY,lw=1.4,zorder=3,label='Pointer and combined')
    ax.axhline(float(summary['E2']['combined_recovery_rate_median']),color=NAVY,lw=.8,alpha=.55)
    ax.set_xticks(x,[r['seed'] for r in e2]); ax.set_xlabel('Trial seed'); ax.set_ylim(0,113); ax.set_yticks([0,25,50,75,100]); ax.text(2,104,'100% in all five trials',ha='center',color=NAVY,weight='bold'); ax.legend(loc='lower center',ncol=2,frameon=False)
    save(fig,out,'figure_e2_immediate')
    idle=[summary[f'E4: {m} min'] for m in (0,1,5,10)]; fig,ax=setup('E4 | Recovery during idle time','Five trials per condition; autovacuum off; measured on the monotonic clock')
    x=[0,1,5,10]; y=[float(r['combined_recovery_rate_median']) for r in idle]; ax.errorbar(x,y,yerr=[[float(r['combined_recovery_rate_median'])-float(r['combined_recovery_rate_min']) for r in idle],[float(r['combined_recovery_rate_max'])-float(r['combined_recovery_rate_median']) for r in idle]],fmt='o-',color=TEAL,lw=2,ms=6,capsize=3,label='Pointer and combined (identical)'); ax.set_xticks(x); ax.set_xlabel('Planned idle interval (minutes)'); ax.set_ylim(0,113); ax.set_yticks([0,25,50,75,100]); ax.text(5,104,'100% at every condition',ha='center',color=NAVY,weight='bold'); ax.legend(loc='lower center',frameon=False)
    save(fig,out,'figure_e4_idle')
    workloads=['insert-100','insert-500','update-100','update-500']; data=[summary['E2']]+[summary[f'E5: {w}'] for w in workloads]
    fig,ax=setup('E5 | Recovery after database activity','Five trials per condition; bars show medians, whiskers show min-max',height=4.4)
    bar_summary(data,ax,['No workload\n(E2)','100\ninserts','500\ninserts','100\nupdates','500\nupdates']); save(fig,out,'figure_e5_workload')
    data=sorted([r for r in trials if r['workload']=='update-100'],key=lambda r:int(r['seed']))
    fig,ax=setup('Contribution of residual carving | 100 updates','Five trials; each stack is the total, with no repeated exact pairs',height=3.9)
    x=np.arange(len(data)); ptr=np.array([float(r['pointer_recovery_rate']) for r in data]); additional=np.array([float(r['residual_additional_recovery_rate']) for r in data]); totals=ptr+additional
    ax.bar(x,ptr,.55,color=NAVY,label='Pointer only');ax.bar(x,additional,.55,bottom=ptr,color=GOLD,label='Additional residual')
    for i,n in enumerate(totals): ax.text(i,n+.15,f'{n:g}%',ha='center',weight='bold',color=NAVY)
    ax.set_ylim(0,max(totals)+1.4);ax.set_xticks(x,[r['seed'] for r in data]);ax.set_xlabel('Trial seed');ax.legend(loc='upper center',bbox_to_anchor=(.5,-.15),ncol=2,frameon=False)
    save(fig,out,'figure_pointer_vs_combined')

if __name__=='__main__': main()
