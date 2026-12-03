"""Plan or launch the paired 3 x 3 x 2 baseline. Running requires --execute."""
import argparse
from pathlib import Path
import subprocess
import sys
from bench import ROOT
p=argparse.ArgumentParser()
for provider in ("gpt","deepseek","qwen"):
    p.add_argument("--"+provider+"-env",type=Path,required=True)
p.add_argument("--execute",action="store_true")
p.add_argument("--jobs",type=int,default=4)
p.add_argument("--out",type=Path,default=ROOT/"results/matrix")
a=p.parse_args()
for rep in range(1,4):
    for provider in ("gpt","deepseek","qwen"):
        for mode in (["single","multi"] if rep%2 else ["multi","single"]):
            env=getattr(a,provider+"_env");out=a.out/f"{provider}-{mode}-r{rep}"
            print(provider,mode,rep,"50 requests",flush=True)
            if a.execute:
                subprocess.run([sys.executable,str(ROOT/"bench.py"),"run","--env-file",str(env),"--out",str(out),
                                "--round",str(rep),"--mode",mode,"--jobs",str(a.jobs)],check=True)
                subprocess.run([sys.executable,str(ROOT/"bench.py"),"verify","--out",str(out)],check=True)
                subprocess.run([sys.executable,str(ROOT/"analyze.py"),"--out",str(out)],check=True)
print("900 task-runs in full matrix")
