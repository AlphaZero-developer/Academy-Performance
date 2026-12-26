"""Build the portable full-tick report from externally measured runs."""
import json
import csv
import statistics as st
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

tests=Path(__file__).resolve().parent
repo=tests.parents[1]
src=repo/"dist/matrix"
output=repo.parent/"Mod-Releases/Benchmark-024"
output.mkdir(parents=True,exist_ok=True)
sizes=[100,400,1000,2000,5000,10000]
modes=["vanilla","one","four","rayon"]
rows=[]
ticks=[]
data=[]
for size in sizes:
    digests=set()
    for mode in modes:
        name=f"{size}-{mode}"
        folder=src/name
        if not (folder/"ok").exists():
            continue
        result=json.loads((folder/"result.json").read_text())
        info=json.loads((folder/"resources.json").read_text())
        series=result["ticks"]
        assert len(series)==120 and all(x>0 for x in series)
        assert info["samples"]>0
        assert abs(sum(series)/1000-info["seconds"]) < .03*info["seconds"]
        after,before=result["after"],result["before"]
        def diff(k):
            return after.get(k,0)-before.get(k,0)
        if mode!="vanilla":
            assert diff("rows")==size*120
        if mode=="four":
            assert diff("batch_plan")>0 and not diff("parallel_errors")
        if mode=="rayon":
            assert after["threads"]==12 and diff("advance")>0
        digests.add(result["digest"])
        pct=st.quantiles(series,n=100,method="inclusive")
        row=dict(NPC=size,mode=mode,median_ms=st.median(series),mean_ms=st.mean(series),
                 p95_ms=pct[94],p99_ms=pct[98],max_ms=max(series),
                 cpu_pct=info["cpu_pct"],rss_peak_MiB=info["rss_peak"]/2**20,
                 rss_mean_MiB=info["rss_mean"]/2**20,private_peak_MiB=info["private_peak"]/2**20,
                 cpu_ms_tick=info["cpu_seconds"]*1000/120,elapsed_s=info["seconds"],
                 processes=len(info["processes"]),ram_samples=info["samples"],
                 worker_plans=diff("batch_plan"),rayon_advances=diff("advance"),final_sha256=result["digest"])
        row={key:round(value,4) if type(value) is float else value for key,value in row.items()}
        rows.append(row)
        ticks.extend((size,mode,i+1,v) for i,v in enumerate(series))
        data.append(dict(row,series=series,warmup=result["warm"]))
        print(size,mode,*[round(row[k],2) for k in ("median_ms","p95_ms","p99_ms","cpu_pct","rss_peak_MiB")],diff("batch_plan"))
    if len(digests)>1:
        print("DIGEST MISMATCH",size)
with (output/"summary.csv").open("w",encoding="utf-8-sig",newline="") as stream:
    writer=csv.DictWriter(stream,fieldnames=rows[0].keys(),delimiter=";")
    writer.writeheader()
    writer.writerows(rows)
with (output/"ticks.csv").open("w",encoding="utf-8-sig",newline="") as stream:
    writer=csv.writer(stream,delimiter=";")
    writer.writerow(["NPC","mode","tick","ms"])
    writer.writerows(ticks)
if (tests/"matrix.html").exists():
    page=(tests/"matrix.html").read_text(encoding="utf8").replace("__ROWS__",json.dumps(data))
    (output/"index.html").write_text(page,encoding="utf8")
if len(rows)==24:
    with ZipFile(output/"measurements.zip","w",ZIP_DEFLATED) as z:
        for name in ("summary.csv","ticks.csv","index.html"):
            z.write(output/name,name)
        for row in rows:
            name=f"{row['NPC']}-{row['mode']}"
            for f in ("ram.csv","result.json","resources.json"):
                z.write(src/name/f,name+"/"+f)
        for f in ("matrix.py","matrix_driver.py","matrix_report.py","matrix.html","tick_driver.rpy.txt"):
            z.write(tests/f,"tests/"+f)
    with ZipFile(output/"measurements.zip") as z:
        assert z.testzip() is None
