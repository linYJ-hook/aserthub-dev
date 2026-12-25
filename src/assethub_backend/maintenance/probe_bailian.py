"""Run only with synthetic samples. Settings supplied on stdin."""
from assethub_backend.storage import runtime_paths as runtime
import os,sys,json,subprocess,tempfile
from pathlib import Path
if __name__=='__main__':
    os.environ.update(json.load(sys.stdin))
    from assethub_backend.providers import bailian as sf
    stage='Omni'
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            img=root/'blue.jpg'
            subprocess.run([runtime.CONVERT,'-size','224x224','xc:white','-fill','blue','-draw','rectangle 35,35 185,185',str(img)],check=True)
            sf.analyse(img,root/'labels.json')
            for stage,value in [('image',img.read_bytes()),('text','蓝色背景'.encode())]:
                vector,_=sf.embed(root,value,stage)
                print(stage,len(vector))
    except Exception as ex:
        sys.exit(stage+' '+type(ex).__name__)
