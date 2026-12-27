"""Provision a project-local FFmpeg pair only during desktop setup."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from runtime_tools import _find_ffmpeg
from local_setup import fetch

URL='https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
SHA='b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'


def prepare():
    ff=Path(_find_ffmpeg())
    probe=ff.with_name('ffprobe.exe')
    try:
        for exe in (ff,probe if probe.exists() else 'ffprobe'):
            subprocess.run([str(exe),'-version'],check=True,capture_output=True,timeout=10)
        return
    except (OSError,subprocess.SubprocessError):
        pass
    if '--check-only' in sys.argv:
        raise RuntimeError('No working FFmpeg and FFprobe pair.')
    target=ROOT/'backend/studio-data/media-bin'
    target.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(target).free<800*1024**2:
        raise RuntimeError('Allow at least 800 MiB free for the media tools.')
    print('FFmpeg or FFprobe is missing. Downloading verified Windows tools (114 MiB).',flush=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        archive=Path(tmp)/'tools.zip'
        fetch(URL,archive,119467219,SHA)
        with zipfile.ZipFile(archive) as z:
            for name in ('ffmpeg.exe','ffprobe.exe'):
                member=next(n for n in z.namelist() if n.endswith('/bin/'+name))
                file=Path(tmp)/name
                with z.open(member) as src,file.open('wb') as dest:
                    shutil.copyfileobj(src,dest)
                subprocess.run([str(file),'-version'],check=True,capture_output=True,timeout=10)
                file.replace(target/name)


if __name__=='__main__':
    prepare()
