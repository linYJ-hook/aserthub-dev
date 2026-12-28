"""Bounded scene sampling from the local video preview only."""
from assethub_backend.storage import runtime_paths as runtime
import subprocess
from pathlib import Path


def gradient(sig):
    gray=[sum(sig[i:i+3]) for i in range(0,len(sig),3)]
    return tuple(gray[i]>gray[i+1] for i in range(63) if i%8!=7)


def duplicate(sig,old):
    delta=[abs(x-y) for x,y in zip(sig,old)]
    distance=sum(delta)/192
    return distance<14 or (distance<21 and max(delta)<80 and
                            sum(a!=b for a,b in zip(gradient(sig),gradient(old)))<=4)


def short_clip(video):
    try:
        duration=subprocess.check_output([runtime.FFPROBE,'-v','error','-protocol_whitelist','file',
            '-f','mov','-show_entries','format=duration','-of','csv=p=0',str(video)],
            timeout=5,stderr=subprocess.DEVNULL)
        return 0<float(duration)<=8
    except (ValueError,OSError,subprocess.SubprocessError):
        return False


def motion_changed(sig,old):
    # Local changes such as hands lifting a lid can occupy very little of the frame.
    return sum(abs(a-b)>=24 for a,b in zip(sig,old))>=12


def extract(video,folder,legacy=True,motion=False,*,rerender=False,original=None):
    dense=motion
    selection="1" if dense else "isnan(prev_selected_t)+gt(scene,0.22)+gte(t-prev_selected_t,4)"
    # Select scene changes plus periodic samples. Deduplicate by mean RGB tile distance.
    subprocess.run([runtime.FFMPEG,'-nostdin','-loglevel','error','-protocol_whitelist','file',
                    '-f','mov','-i',str(video),'-an','-vf',
                    f"fps=2,scale=512:512:force_original_aspect_ratio=decrease,select='{selection}'",
                    '-fps_mode','vfr','-enc_time_base','1:2','-frame_pts','1','-frames:v','40','-q:v','4','-map_metadata','-1',str(folder/'%08d.jpg')],
                   check=True,timeout=40,stderr=subprocess.DEVNULL)
    selected=[]
    signatures=[]
    for path in sorted(folder.glob('*.jpg')):
        sig=subprocess.check_output([runtime.CONVERT,str(path),'-resize','8x8!','-depth','8','rgb:-'],timeout=4)
        if len(sig)!=192 or sum(sig)/192<9:
            continue
        if dense:
            if signatures and not motion_changed(sig,signatures[-1]):continue
        elif any((sum(abs(a-b) for a,b in zip(sig,old))/192<14 if legacy else duplicate(sig,old)) for old in signatures):
            continue
        signatures.append(sig)
        selected.append(path)
    if len(selected)>8:
        selected=[selected[round(i*(len(selected)-1)/7)] for i in range(8)]
    if selected and rerender:
        from assethub_backend.analysis import scenes
        return scenes.render(video,folder,[int(p.stem) for p in selected],rate=2,original=original)
    return selected
