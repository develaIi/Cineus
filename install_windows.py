"""Cineus Windows build and installation, with persistent diagnostics."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import traceback
import datetime
import time
import tempfile

SOURCE = Path(__file__).resolve().parent
LOCAL = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
BUILD = LOCAL / 'CineusBuild'
TARGET = LOCAL / 'Cineus' / 'app'
LOG = BUILD / 'install.log'


def main(log):
    def say(s):
        print(s, flush=True)
        print(s, file=log, flush=True)

    def run(args):
        args = [str(x) for x in args]
        say('\n> ' + subprocess.list2cmdline(args))
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
        with subprocess.Popen(args, cwd=SOURCE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                              errors='replace', env=env) as p:
            for line in p.stdout:
                say(line.rstrip('\r\n'))
            return p.wait()

    def must(args, step):
        rc = run(args)
        if rc:
            raise RuntimeError(f'{step} failed (exit code {rc}). See details above.')

    say('Cineus 2.9 - Windows update / installer')
    say(f'Time: {datetime.datetime.now().isoformat()}')
    say(f'Python: {sys.version}\nSource: {SOURCE}\nBuild: {BUILD}')
    if sys.version_info < (3, 10):
        raise RuntimeError('Python 3.10 or newer is required.')
    for name in ('cineus.py', 'browser_window.py', 'winjob.py', 'stop_cineus.ps1', 'core.py', 'genre_catalog.py', 'providers.py', 'network.py', 'public_proxy.py', 'requirements.txt',
                 'requirements-build.txt', 'ui/index.html', 'ui/app.js', 'ui/style.css', 'ui/favicon.ico'):
        if not (SOURCE / name).is_file():
            raise FileNotFoundError(f'Missing {name}. Extract the entire ZIP archive first.')
    venv = BUILD / 'venv'
    py = venv / 'Scripts' / 'python.exe'
    if not py.is_file():
        must([sys.executable, '-m', 'venv', venv], 'Creating virtual environment')
    must([py, '-c', 'import sys; print(sys.version); assert sys.version_info >= (3,10)'], 'Checking build Python')
    must([py, '-m', 'pip', 'install', '--disable-pip-version-check', '-r', SOURCE / 'requirements-build.txt'], 'Installing dependencies')
    cmd = [py, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--onefile',
           '--name', 'Cineus', '--add-data', f'{SOURCE / "ui"};ui', '--exclude-module', 'webview',
           '--distpath', BUILD / 'dist', '--workpath', BUILD / 'work', '--specpath', BUILD]
    icon = SOURCE / 'cineus.ico'
    exe = BUILD / 'dist' / 'Cineus.exe'
    # Never accidentally install a stale build after a failed compilation.
    if exe.exists():
        exe.unlink()
    if icon.is_file():
        rc = run(cmd + ['--icon', icon, SOURCE / 'cineus.py'])
        if rc:
            say('Build with custom icon failed. Retrying once without the custom icon.')
            if exe.exists():
                exe.unlink()
            must(cmd + [SOURCE / 'cineus.py'], 'Building executable without custom icon')
    else:
        say('Custom icon not found; using the default icon.')
        must(cmd + [SOURCE / 'cineus.py'], 'Building executable')
    if not exe.is_file() or exe.stat().st_size == 0:
        raise RuntimeError('The build did not produce Cineus.exe.')
    if '--portable' in sys.argv:
        out=SOURCE/'Cineus_Portable';out.mkdir(exist_ok=True)
        shutil.copy2(exe,out/'Cineus.exe')
        (out/'PORTABLE_README.txt').write_text('Run Cineus.exe. Python is not needed on the target PC. Chrome or Edge is required for the standalone window. With portable.flag present, data lives in the data folder beside the EXE. To use the existing installed library instead, remove portable.flag before launch. Close Cineus before moving the folder. Do not copy your API keys to untrusted PCs.',encoding='utf-8')
        (out/'portable.flag').touch()
        shutil.copy2(SOURCE/'PORTABLE_RU.txt',out/'README_RU.txt')
        say(f'Portable executable created: {out / "Cineus.exe"}')
        return
    TARGET.mkdir(parents=True, exist_ok=True)
    installed = TARGET / 'Cineus.exe'
    # Close only the installed Cineus binary; external personal browser is untouched.
    def processes(mode):
        rc=run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',SOURCE/'stop_cineus.ps1',mode])
        if rc not in ((0,10) if mode=='list' else (0,)):
            raise RuntimeError('Could not inspect/close Cineus processes. Existing installation unchanged.')
        return rc==10
    def stop_existing():
        if not processes('list'):return
        processes('close')
        for _ in range(3):
            time.sleep(2)
            if not processes('list'):return
        say('Cineus is still running. Save changes and close all Cineus windows. Force close may lose unsaved changes.')
        if input('Force close ONLY Cineus.exe? [y/N]: ').strip().lower() not in ('y','yes','д','да'):
            raise RuntimeError('Update cancelled; existing executable and library preserved.')
        processes('force')
        for _ in range(5):
            time.sleep(1)
            if not processes('list'):return
        raise RuntimeError('Cineus is still running. Restart Windows, then run this updater before opening Cineus.')
    stop_existing()
    # Unique staging file; never overwrite existing executable unless new build is ready.
    fd,name=tempfile.mkstemp(prefix='Cineus-',suffix='.new.exe',dir=TARGET);os.close(fd);pending=Path(name)
    try:
        shutil.copy2(exe,pending)
        for attempt in range(8):
            try:
                os.replace(pending,installed);break
            except PermissionError as e:
                if attempt==7:raise RuntimeError('Windows still locks Cineus.exe. Restart Windows and rerun before opening Cineus. Compiled file remains in CineusBuild/dist. Do not disable antivirus.') from e
                if attempt==0:stop_existing()
                time.sleep(1)
    finally:
        try:pending.unlink(missing_ok=True)
        except OSError:say('WARNING: Temporary staging file could not be removed.')
    ps = ("$ErrorActionPreference='Stop'; $target=Join-Path $env:LOCALAPPDATA 'Cineus\\app\\Cineus.exe'; "
          "$ws=New-Object -ComObject WScript.Shell; foreach($folder in @('Desktop','Programs')) { "
          "$dir=[Environment]::GetFolderPath($folder); if($dir) { "
          "$s=$ws.CreateShortcut((Join-Path $dir 'Cineus.lnk')); $s.TargetPath=$target; "
          "$s.WorkingDirectory=(Split-Path $target); $s.IconLocation=$target; $s.Save(); $b=$ws.CreateShortcut((Join-Path $dir 'Cineus (Browser).lnk')); $b.TargetPath=$target; $b.Arguments='--external-browser'; $b.WorkingDirectory=(Split-Path $target); $b.IconLocation=$target; $b.Save(); $g=$ws.CreateShortcut((Join-Path $dir 'Cineus (GPU).lnk')); $g.TargetPath=$target; $g.Arguments=''; $g.WorkingDirectory=(Split-Path $target); $g.IconLocation=$target; $g.Save() } }")
    try:
        if run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps]):
            say('WARNING: Shortcut creation failed. Open the installed EXE directly.')
    except OSError as e:
        say(f'WARNING: Shortcut creation failed: {e}')
    say(f'\nInstallation complete: {installed}')
    say('Your existing library has not been overwritten.')
    say('Open Cineus using its normal desktop shortcut when ready.')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    BUILD.mkdir(parents=True, exist_ok=True)
    with LOG.open('w', encoding='utf-8') as log:
        try:
            main(log)
        except Exception:
            traceback.print_exc(file=log)
            log.flush()
            traceback.print_exc()
            print(f'\nInstallation failed. Full log: {LOG}', flush=True)
            sys.exit(1)
