"""Local service paths shared by the catalog and workers."""
import os
from pathlib import Path

WINDOWS = os.name == 'nt'
DATA = Path(os.environ['LOCALAPPDATA']) / 'AssetHub' if WINDOWS else Path('/var/lib')
CONFIG = DATA / 'assethub-native.json' if WINDOWS else Path('/etc/assethub-native.json')
AI = DATA / 'assethub-ingest' / 'ai'
MEDIA = DATA / 'assethub-native' / 'media'
CONVERT = 'magick.exe' if WINDOWS else '/usr/bin/convert'
FFMPEG = 'ffmpeg.exe' if WINDOWS else '/usr/bin/ffmpeg'
FFPROBE = 'ffprobe.exe' if WINDOWS else '/usr/bin/ffprobe'
EXIFTOOL = 'exiftool.exe' if WINDOWS else '/usr/bin/exiftool'
