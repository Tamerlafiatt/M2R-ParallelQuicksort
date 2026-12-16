"""Run from any directory with Python 3, numpy, pandas and matplotlib."""
from pathlib import Path
import random
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
root = Path(__file__).resolve().parents[1]
folder = root/'results/v2/cross-19883079'
figs = root/'results/figures'
figs.mkdir(exist_ok=True)
df = pd.read_csv(folder/'raw.csv')
sizes = [1000,5000,10000,20000,30000,40000]+list(range(50000,1000001,50000))
names = {'seq':'Sequential','par':'Parallel','libc':'C library qsort'}
keys = ['n','algo','seed','rep']
idx = pd.MultiIndex.from_product([sizes,list(names),range(101,121),range(3)],names=keys)
d = df.set_index(keys,verify_integrity=True).reindex(idx)
if len(df)!=4680 or d.isna().drop(columns='error').any().any() or not (
    (d.correct==1)&(d.returncode==0)&(d.cores==4)&(d.optimization=='-O2')&
    (d.host=='cn222')&(d.distribution=='random')&(d.wall_ms>0)&
    (d.level==np.where(d.index.get_level_values('algo')=='par',3,0))).all():
    raise ValueError('Unexpected design or failed measurement')
d['cpu_ms']=d.user_cpu_ms+d.sys_cpu_ms
d['cores_used']=d.cpu_ms/d.wall_ms
d['rss_mib']=d.peak_rss_kb/1024
g=d.groupby(level=['n','algo'])
stats=g[['wall_ms','cpu_ms','sys_cpu_ms','cores_used','rss_mib','voluntary_ctx','involuntary_ctx']].median()
stats['iqr_ms']=g.wall_ms.quantile(.75)-g.wall_ms.quantile(.25)
stats['relative_iqr_pct']=100*stats.iqr_ms/stats.wall_ms
stats.to_csv(folder/'resources.csv')
rng=random.Random(20261214)
rows=[]
for n in sizes:
    # Each draw keeps the same seeds and all three repetitions across methods.
    ids=np.array([rng.choices(range(20),k=20) for _ in range(2000)])
    for metric in ['wall_ms','cpu_ms']:
        a=d[metric].to_numpy().reshape(len(sizes),3,20,3)[sizes.index(n)]
        m=np.median(a,axis=(1,2))
        b=np.median(a[:,ids,:],axis=(2,3))
        for i in [0,2]:
            ratio=m[i]/m[1] if metric=='wall_ms' else m[1]/m[i]
            draws=b[i]/b[1] if metric=='wall_ms' else b[1]/b[i]
            lo,hi=np.sort(draws)[[50,1949]]
            rows.append([n,list(names)[i],'speedup' if metric=='wall_ms' else 'cpu_cost',ratio,lo,hi])
r=pd.DataFrame(rows,columns=['n','baseline','metric','ratio','low','high'])
original=pd.read_csv(folder/'summary.csv').sort_values('n')
np.testing.assert_allclose(r.iloc[::4,[0,3,4,5]],original.iloc[:,[0,3,4,5]],rtol=1e-10)
r.to_csv(folder/'comparisons.csv',index=False)
print(stats.loc[[400000,1000000]].round(3).to_string())
print(r[r.n==400000])
print(r[(r.metric=='speedup')&(r.baseline=='libc')&(r.low>1)].n.tolist())
colors={'seq':'#22558a','par':'#c24b20','libc':'#008576'}
def plot(file,title,panels,ratio=False):
    fig,axes=plt.subplots(len(panels),1,figsize=(7,3.55 if len(panels)==1 else 5.2),sharex=True,layout='constrained')
    axes=np.atleast_1d(axes)
    for ax,(key,label) in zip(axes,panels):
        for alg in (['seq','libc'] if ratio else names):
            x=np.array(sizes)/1000
            if ratio:
                t=r[(r.metric=='speedup')&(r.baseline==alg)]
                y=t.ratio
                ax.fill_between(x,t.low.to_numpy(),t.high.to_numpy(),color=colors[alg],alpha=.16)
            else:
                y=stats.xs(alg,level='algo')[key]
            ax.plot(x,y,'o-',ms=3,color=colors[alg],label=('vs ' if ratio else '')+names[alg])
        if ratio: ax.axhline(1,color='#333333',ls='--',lw=1)
        ax.axvline(400,ls=':',color='gray')
        ax.set_ylabel(label)
        ax.grid(axis='y',alpha=.2)
        ax.spines[['right','top']].set_visible(False)
        ax.set_xlim(-10,1010)
    axes[0].set_title(title,loc='left',weight='bold',pad=30)
    axes[0].legend(ncol=3,loc='lower left',bbox_to_anchor=(0,1),frameon=False,fontsize=9,borderaxespad=0)
    axes[-1].set_xlabel('Array size (thousands of elements)')
    fig.savefig(figs/('cross_'+file+'.pdf'))
    plt.close(fig)
plot('latency','Median sorting time',[('wall_ms','Elapsed time (ms)')])
plot('speedup','Parallel speedup and pointwise 95% intervals',[('ratio','Baseline time / parallel time')],True)
plot('cpu','Median CPU time per sort',[('cpu_ms','CPU time (ms)')])
plot('utilization','Median CPU use during sorting',[('cores_used','Core equivalents')])
plot('memory','Median peak resident memory per process',[('rss_mib','Peak RSS (MiB)')])
plot('system','System time and voluntary context switches',[('sys_cpu_ms','System time (ms)'),('voluntary_ctx','Switches per sort')])
plot('variability','Spread of elapsed times across 60 runs per method',[('relative_iqr_pct','IQR / median (%)')])
