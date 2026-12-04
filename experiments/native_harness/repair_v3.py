"""Scoped MYATOM runtime adapters for the controlled benchmark."""
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

def derived_plan(raw):
    data = raw.get("business_data")
    if not isinstance(data,dict) or raw.get("data_model") != []:
        return raw
    fields = data.get("fields")
    if data.get("required") is True and isinstance(fields,list) and 0 < len(fields) <= 16 and all(
            isinstance(f,str) and 0 < len(f.strip()) <= 220 for f in fields):
        return {**raw,"data_model":["项目存储适配器 localStorage 保存 "+f.strip() for f in fields]}
    return raw

def install(profile,arm):
    from harness import install_plan, install_clarity, install_read
    from deployment_roles import install as roles
    if profile in ("plan2","all"):
        import backend
        import subprocess
        overlay=Path(os.environ["MYATOM_DATA_DIR"])/"product-overlay"
        module=overlay/"backend"/"workflow.py"
        module.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(Path(backend.__file__).parent/"workflow.py",module)
        patch=Path(__file__).resolve().parent/"fixtures"/"persistence.patch"
        subprocess.run(["git","apply","--no-index","--ignore-space-change",str(patch)],cwd=overlay,check=True)
        backend.__path__.insert(0,str(module.parent))
    from backend import workflow
    install_plan(True,True)
    install_clarity()
    install_read()
    if profile in ("plan","plan2","all"):
        normalize = workflow.normalize_plan
        workflow.normalize_plan = lambda raw: normalize(derived_plan(raw))
    roles(arm,repair_review=profile in ("review","all"),repair_source=profile in ("source","all"))

@contextmanager
def build_slot(folder, slots):
    import msvcrt
    folder.mkdir(exist_ok=True,parents=True)
    while True:
        for i in range(slots):
            f=(folder / str(i)).open("a+b")
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                f.close()
                continue
            try:
                yield
            finally:
                f.close()
            return
        time.sleep(.25)

def limit_build_disk():
    from backend.runner import LocalRunner
    build=LocalRunner.build
    def bounded(self, project, rid):
        from uuid import UUID
        root=Path(os.environ["MYATOM_DATA_DIR"]).resolve()
        deps=(root/"projects"/str(UUID(project))/"runs"/str(UUID(rid))/"workspace"/"node_modules")
        with build_slot(Path(os.environ["MYATOM_BUILD_SLOTS"]),2):
            try:
                return build(self,project,rid)
            finally:
                if deps.is_dir() and deps.resolve()==deps.absolute() and deps.resolve().is_relative_to(root):
                    shutil.rmtree(deps)
    LocalRunner.build=bounded
