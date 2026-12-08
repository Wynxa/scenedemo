from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import statistics
import hashlib
from .common import read,jsonlines,dump,csv_rows

def generate(out,performance_run=None,stability_run=None):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    # Prefer portable Chinese fonts, but make English chart text the reproducible fallback.
    names={f.name for f in font_manager.fontManager.ttflist}
    chinese=next((x for x in ['Noto Serif CJK SC','Noto Sans CJK SC','SimSun','Microsoft YaHei','WenQuanYi Micro Hei'] if x in names),None)
    plt.rcParams.update({'font.family':chinese or 'DejaVu Sans','font.size':9,'axes.labelsize':9,
        'xtick.labelsize':8,'ytick.labelsize':8,'axes.unicode_minus':False,'svg.fonttype':'none','pdf.fonttype':42})
    out=Path(out);out.mkdir(parents=True,exist_ok=True);provenance={'charts':[],'language':'Chinese' if chinese else 'English font fallback'}
    def save(fig,name,debug=False):
        if debug:fig.text(.5,.99,'DEBUG / PARTIAL PROTOCOL',ha='center',va='top',fontsize=9,color='#9b3427')
        fig.tight_layout(rect=(0,0,1,.96 if debug else 1))
        for suffix in ['svg','pdf','png']:fig.savefig(out/(name+'.'+suffix),dpi=300)
        plt.close(fig);provenance['charts'].append({'name':name,'debug_or_partial':debug})
    if performance_run:
        folder=Path(performance_run);summary=read(folder/'summary.json')
        if summary.get('command')!='performance':raise ValueError('Not a performance run')
        grouped=defaultdict(list)
        for row in summary['rounds']:
            if row.get('mean_s') is not None and row.get('p95_s') is not None:grouped[row['concurrency']].append(row)
        if not grouped:raise ValueError('No completed measured requests to plot')
        missing={r['concurrency'] for r in summary['rounds']}-set(grouped)
        if missing:raise ValueError(f'No successful completions at C={sorted(missing)}; inspect failure records instead of hiding these conditions in a curve')
        cs=sorted(grouped);fig,axes=plt.subplots(2,1,figsize=(15/2.54,7/2.54))
        curves=[('mean_s','均值' if chinese else 'Mean','#245c8a','o','-'),('p95_s','P95','#a34428','^','--')]
        for key,label,color,marker,style in curves:
            sets=[[r[key] for r in grouped[c]] for c in cs];means=[statistics.mean(v) for v in sets]
            errors=[[m-min(v) for m,v in zip(means,sets)],[max(v)-m for m,v in zip(means,sets)]]
            axes[0].errorbar(cs,means,yerr=errors,label=label,color=color,marker=marker,linestyle=style,capsize=2,linewidth=1)
        sets=[[r['throughput_images_s'] for r in grouped[c]] for c in cs];means=[statistics.mean(v) for v in sets]
        axes[1].errorbar(cs,means,yerr=[[m-min(v) for m,v in zip(means,sets)],[max(v)-m for m,v in zip(means,sets)]],color='#333333',marker='s',capsize=2,linewidth=1)
        axes[0].set_ylabel('完成时延 / s' if chinese else 'Completion latency / s');axes[0].legend(fontsize=8,loc='best')
        axes[1].set_ylabel('吞吐量 / (张/s)' if chinese else 'Throughput / (image/s)')
        for ax in axes:
            ax.set_xlabel('并发任务数' if chinese else 'Concurrent tasks');ax.set_xticks(cs)
            ax.set_ylim(0,max(1e-9,ax.get_ylim()[1])*1.15);ax.grid(axis='y',color='#dddddd',linewidth=.5)
        save(fig,'concurrency_curves',not summary.get('completed_protocol',False))
        csv_rows(out/'concurrency_source.csv',summary['rounds'])
        provenance['performance_source']=str(folder.resolve())
        provenance['performance_notes']=['Each point averages per-round statistics; bars are the observed min/max across rounds, not a confidence interval.',
            'Mean/P95 use successful observed completions only. See round_summary.csv for failures/rejections; throughput window includes reconciliation drain.']
    if stability_run:
        folder=Path(stability_run);summary=read(folder/'summary.json')
        if summary.get('command')!='stability':raise ValueError('Not a stability run')
        samples=list(jsonlines(folder/'resources.jsonl'));samples=[s for s in samples if s['elapsed_s']<=summary['target_duration_s']]
        if not samples:raise ValueError('No resource samples available')
        fig,axes=plt.subplots(3,1,sharex=True,figsize=(15/2.54,8.5/2.54))
        x=[s['elapsed_s']/60 for s in samples]
        groups=[ [('gpu_util_percent',1,'GPU','#245c8a','-')], [('gpu_memory_used_mib',1024,'GPU','#245c8a','-')],
            [('backend_rss_bytes',1024**3,'Backend','#245c8a','-'),('ner_rss_bytes',1024**3,'NER','#a34428','--')]]
        for ax,group in zip(axes,groups):
            any_data=False
            for key,divisor,label,color,style in group:
                y=[s.get(key)/divisor if s.get(key) is not None else float('nan') for s in samples]
                if any(s.get(key) is not None for s in samples):
                    ax.plot(x,y,color=color,linestyle=style,label=label,linewidth=.8);any_data=True
            if not any_data:ax.text(.5,.5,'未采集到数据' if chinese else 'Not collected',transform=ax.transAxes,ha='center')
            elif len(group)>1:ax.legend(fontsize=8)
            ax.set_ylim(0,max(1e-9,ax.get_ylim()[1])*1.12);ax.grid(axis='y',color='#dddddd',linewidth=.5)
        axes[0].set_ylim(0,100)
        total=[s.get('gpu_memory_total_mib') for s in samples if s.get('gpu_memory_total_mib')]
        if total:axes[1].set_ylim(0,max(total)/1024)
        for ax,label in zip(axes,['GPU / %','显存 / GiB' if chinese else 'VRAM / GiB','RSS / GiB']):ax.set_ylabel(label)
        axes[-1].set_xlabel('运行时间 / min' if chinese else 'Elapsed time / min')
        save(fig,'stability_curves',not summary.get('completed_protocol',False) or not summary.get('resource_coverage_complete',False))
        csv_rows(out/'stability_source.csv',samples);provenance['stability_source']=str(folder.resolve())
        provenance['stability_notes']=['Raw samples only; no smoothing or replacement of missing values with zero. Drain after the planned time window is retained in the original log.']
    dump(out/'chart_sources.json',provenance);return provenance
