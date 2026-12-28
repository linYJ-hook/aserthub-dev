"""Detect cuts on small local proxy frames. Persist only the selected 1/8 s ticks."""
import hashlib
import math
import os
import subprocess
import tempfile
from pathlib import Path

from assethub_backend.storage import runtime_paths as rt
from assethub_backend.operations import ingest_events as events

RATE = 8
SIDE = 96
LIMIT = 960
MAX_SHOTS = 8


def seconds(path):
    stem = path.stem
    if stem.isdigit():
        return int(stem) / 2
    if len(stem) == 9 and stem[0] == 's' and stem[1:].isdigit():
        return int(stem[1:]) / RATE
    return None


def enabled():
    return os.getenv('AH_SCENE_DETECT', '1').lower() not in ('0', 'off', 'false')


def command(video):
    return [rt.FFMPEG, '-nostdin', '-loglevel', 'error', '-threads', '4', '-filter_threads', '2',
            '-protocol_whitelist', 'file', '-f', 'mov', '-i', str(video), '-an']


def detect(video):
    import numpy as np
    import cv2
    from scenedetect.detectors import AdaptiveDetector

    duration = float(subprocess.check_output(
        [rt.FFPROBE, '-v', 'error', '-protocol_whitelist', 'file', '-f', 'mov',
         '-show_entries', 'format=duration', '-of', 'csv=p=0', str(video)],
        timeout=5, stderr=subprocess.DEVNULL))
    if not 0 < duration <= 14400:
        raise ValueError('invalid proxy duration')
    stride = math.ceil(duration * RATE / LIMIT)
    detector = AdaptiveDetector(adaptive_threshold=2.5, min_content_val=9,
                                min_scene_len=2, window_width=2)
    cuts = []
    samples = []
    sharpness = []
    # Do not pipe full resolution frames into the worker. Bound decoded storage to 26 MiB.
    with tempfile.TemporaryFile() as stream:
        filters = f"fps={RATE}:round=up,select='not(mod(n,{stride}))',scale={SIDE}:{SIDE}"
        subprocess.run(command(video) + ['-vf', filters, '-fps_mode', 'vfr',
                       '-frames:v', str(LIMIT), '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'],
                       stdout=stream, stderr=subprocess.DEVNULL, check=True, timeout=40)
        stream.seek(0)
        while raw := stream.read(SIDE * SIDE * 3):
            n = len(samples)
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(SIDE, SIDE, 3)
            cuts.extend(detector.process_frame(n, frame))
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            sharpness.append(cv2.Laplacian(gray, cv2.CV_32F).var())
            samples.append(cv2.resize(frame, (8, 8), interpolation=cv2.INTER_AREA).astype('int16'))
    return choose(samples, cuts, stride, sharpness), len(samples), len(cuts)


def choose(samples, cuts, stride, sharpness=None):
    """Reserve scene representatives first, then spread action changes across the clip."""
    boundaries = [0, *cuts, len(samples)]
    anchors, changes = [], []
    for start, end in zip(boundaries, boundaries[1:]):
        visible = [i for i in range(start, end) if samples[i].mean() >= 9]
        if not visible:
            continue
        if sharpness is not None:
            # Avoid defocused transitions, but keep at least one frame of a low-detail shot.
            floor = min(24, max(sharpness[i] for i in visible) * .05)
            visible = [i for i in visible if sharpness[i] >= floor]
        last = visible[0]
        anchors.append(last)
        for i in visible[1:]:
            if (i - last) * stride < 3:
                continue
            diff = abs(samples[i] - samples[last])
            if (diff >= 24).sum() >= 12 and (diff.mean() >= 7 or (diff >= 60).sum() >= 6):
                changes.append(i)
                last = i
    if len(anchors) > MAX_SHOTS:
        anchors = [anchors[round(i * (len(anchors)-1) / (MAX_SHOTS-1))] for i in range(MAX_SHOTS)]
    def priority(i):
        distance = min(abs(i-j) for j in anchors) * stride
        if distance < 5:
            return 0
        novelty = 24
        for j in anchors:
            diff = abs(samples[i]-samples[j])
            mean = diff.mean()
            if mean < 9 or (mean < 16 and (diff >= 65).sum() < 12):
                return 0
            novelty = min(novelty, mean)
        return distance * novelty

    while changes and len(anchors) < MAX_SHOTS:
        pick = max(changes, key=priority)
        if not priority(pick):
            break
        anchors.append(pick)
    return sorted(i * stride for i in anchors)


def frame_side():
    return 1024 if os.getenv('AH_VIDEO_FRAME_SIDE') == '1024' else 768


def local_original(video, store, ref, digest):
    """Only consider same-asset local uploads. Never resolve a shared source binding."""
    if type(ref) is not int or not digest or video != store / str(ref) / 'proxy.mp4':
        return None
    for ext in ('mp4', 'mov', 'm4v'):
        candidate = video.with_name('original.' + ext)
        try:
            if candidate.is_symlink() or not candidate.is_file() or candidate.resolve(strict=True) != candidate:
                continue
            with candidate.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() == digest:
                    return candidate
        except OSError:
            continue
    return None


def render(video, folder, ticks, *, original=None, side=None, rate=RATE):
    """Replay exact proxy ticks. Legacy 2 Hz selection uses FFmpeg's default rounding."""
    if (rate not in (2, RATE) or not 1 <= len(ticks) <= MAX_SHOTS or ticks != sorted(set(ticks))
            or any(type(t) is not int or not 0 <= t < 14400 * rate for t in ticks)):
        raise ValueError('invalid scene ticks')
    if side is None:
        side = frame_side()
    if side not in (512, 768, 1024):
        raise ValueError('invalid frame size')
    if original:
        try:
            return render(original, folder, ticks, side=side, rate=rate)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            events.event('frame_render', 'proxy_fallback', error=type(error).__name__)
    select = '+'.join(f'eq(n,{t})' for t in ticks)
    fps, prefix = (f'{RATE}:round=up', 's') if rate == RATE else ('2', '')
    filters = f"fps={fps},select='{select}',scale={side}:{side}:force_original_aspect_ratio=decrease"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        # Legacy sampling-v4 frames must reproduce their old bytes and embedding cache key.
        stream=[] if side==512 else ['-map','0:v:0']
        quality=['-q:v','4'] if side==512 else ['-q:v','2','-flags:v','+bitexact']
        subprocess.run(command(video) + stream + ['-vf', filters, '-fps_mode', 'vfr',
                       '-enc_time_base', f'1:{rate}', '-frame_pts', '1', '-frames:v', str(len(ticks)),
                       *quality, '-map_metadata', '-1',
                       str(Path(tmp)/(prefix+'%08d.jpg'))],
                       check=True, timeout=40, stderr=subprocess.DEVNULL)
        paths = sorted(Path(tmp).glob('*.jpg'))
        if [seconds(p) for p in paths] != [t/rate for t in ticks]:
            raise ValueError('scene timestamp mismatch')
        return [p.replace(folder/p.name) for p in paths]


def extract(video, folder, *, original=None):
    try:
        ticks, count, cuts = detect(video)
        paths = render(video, folder, ticks, original=original)
    except Exception as error:
        events.event('scene_sampling', 'fallback', error=type(error).__name__)
        return []
    events.event('scene_sampling', 'ok', candidates=count, cuts=cuts, selected=len(paths))
    return paths
