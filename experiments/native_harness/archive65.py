"""Package formal trials into six normal zip archives while retaining per-run JSON gzip members."""
import gzip
import re
import json
import zipfile
from pathlib import Path

def records(out):
    seen=set()
    for file in sorted((out/"runs").glob("*.json.gz")):
        with gzip.open(file,"rt",encoding="utf8") as stream:
            yield json.load(stream)
        seen.add(file.name)
    archives=list((out/"runs").glob("evidence-*.zip"))+list((out/"runs").glob("checkpoint-*.zip"))
    for file in sorted(archives):
        with zipfile.ZipFile(file) as archive:
            for name in archive.namelist():
                if name not in seen:
                    yield json.loads(gzip.decompress(archive.read(name)))
                    seen.add(name)

def package(out):
    folder=out/"runs"
    for arm in ("multi","single"):
        for rep in (1,2,3):
            files=sorted(folder.glob(f"all-{arm}-r{rep}-*.json.gz"))
            target=folder/f"evidence-{arm}-r{rep}.zip"
            if not files and target.exists():continue
            checkpoint=folder/f"checkpoint-{arm}-r{rep}.zip"
            if checkpoint.exists():
                with zipfile.ZipFile(checkpoint) as old:
                    for name in old.namelist():
                        if Path(name).name!=name or not name.startswith(f"all-{arm}-r{rep}-"):
                            raise ValueError("Unexpected archive member")
                        path=folder/name
                        if not path.exists():path.write_bytes(old.read(name))
                files=sorted(folder.glob(f"all-{arm}-r{rep}-*.json.gz"))
            assert len(files)==65
            tmp=target.with_suffix(".tmp")
            with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_STORED) as archive:
                for file in files:
                    payload=gzip.decompress(file.read_bytes())
                    if re.search(rb"(?i)(?:sk-|ghp_|Bearer )[a-z0-9_-]{24,}",payload):
                        raise ValueError("Review potential credential before publishing "+file.name)
                    archive.write(file,file.name)
            with zipfile.ZipFile(tmp) as archive:assert archive.testzip() is None
            tmp.replace(target)
