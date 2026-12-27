"""Stage the private Windows Python distribution and tracked production sources."""
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

version = json.loads(Path('package.json').read_text())['version']
python = Path('dist/python/cpython-3.11.13-windows-x86_64-none')
assert (python/'python.exe').exists(), 'Prepare the standalone Python runtime first'
files = subprocess.check_output(['git','ls-files','backend','frontend','agents'],text=True).splitlines()
with ZipFile('dist/runtime.zip','w',ZIP_DEFLATED,compresslevel=3) as z:
    for f in files:
        p=Path(f)
        if p.suffix in {'.js','.css','.py'} and not p.name.startswith('test') and (p.parts[0]!='backend' or len(p.parts)==2):
            z.write(p)
    for f in ('index.html','backend/requirements.txt','backend/rider-front.png','desktop-downloads.js','desktop-unsaved.js',
              'scripts/desktop.ps1','scripts/check_install.py','scripts/prepare_media.py','scripts/cartoon.cjs','scripts/cartoon.mjs',
              'scripts/cartoon.html','colab/SmartEdit_Colab.ipynb','colab/omnivoice_support.py','node_modules/three/build/three.module.js'):
        z.write(f)
    for f in python.rglob('*'):
        if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc':
            z.write(f,Path('python-'+version)/f.relative_to(python))

