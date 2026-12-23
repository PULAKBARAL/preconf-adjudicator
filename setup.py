"""Download the exact tools used by bench.py: forge, anvil, solc and the Python packages.

Works on 64-bit Windows and 64-bit (x86-64) Linux. Everything goes into one folder outside
the repository: <system temp folder>/pathb-tools-171, or the folder named in PATHB_TOOLS.
Every binary is checked against the checksum published by its source before it is saved.
"""
import urllib.request as web, json, hashlib, base64, tarfile, io, concurrent.futures, os, pathlib, platform, subprocess, sys, tempfile

# Each entry: npm package suffix, solc-bin folder, file ending of the programs.
SYSTEMS={'Windows':('win32-amd64','windows-amd64','.exe'),'Linux':('linux-amd64','linux-amd64','')}
if platform.system() not in SYSTEMS or platform.machine().lower() not in ('amd64','x86_64'):
    sys.exit('setup.py supports 64-bit Windows and x86-64 Linux only. On other systems put forge, '
             'anvil, solc (same versions) and lib/ in one folder and set PATHB_TOOLS to it.')
NPM,SOLC,EXE=SYSTEMS[platform.system()]

# Same rule as bench.py, so both scripts always look in the same folder.
folder=pathlib.Path(os.environ.get('PATHB_TOOLS',pathlib.Path(tempfile.gettempdir())/'pathb-tools-171'))
folder.mkdir(parents=True,exist_ok=True)
def fetch(url):
    return web.urlopen(url,timeout=90).read()
def install(name):
    target=folder/(name+EXE)
    if name=='solc':
        url='https://raw.githubusercontent.com/ethereum/solc-bin/gh-pages/'+SOLC+'/'
        data=json.loads(fetch(url+'list.json'))
        build=next(b for b in data['builds'] if b['path']==data['releases']['0.8.24'])
        binary=fetch(url+build['path'])
        if hashlib.sha256(binary).hexdigest()!=build['sha256'][2:]: raise SystemExit('checksum mismatch: '+name)
    else:
        d=json.loads(fetch('https://registry.npmjs.org/@foundry-rs/'+name+'-'+NPM+'/1.7.1'))['dist']
        raw=fetch(d['tarball'])
        if 'sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()!=d['integrity']: raise SystemExit('checksum mismatch: '+name)
        with tarfile.open(fileobj=io.BytesIO(raw)) as t:
            binary=t.extractfile(next(m for m in t if m.name.endswith('/'+name+EXE))).read()
    target.write_bytes(binary)
    target.chmod(0o755)   # needed on Linux, harmless on Windows
    print(target,flush=True)
with concurrent.futures.ThreadPoolExecutor(3) as pool:
    for job in [pool.submit(install,n) for n in ['forge','anvil','solc'] if not (folder/(n+EXE)).exists()]:
        job.result()
# bench.py loads its packages from <tools>/lib, so they never mix with your own Python packages.
if not (folder/'lib'/'eth_account').exists():
    subprocess.check_call([sys.executable,'-m','pip','install','--only-binary=:all:','--target',str(folder/'lib'),
                           '-r',str(pathlib.Path(__file__).resolve().parent/'requirements.txt')])
print('Tools ready in',folder)
