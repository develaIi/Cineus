"""Standalone Chromium app window, independent of WebView2 and pywebview."""
from __future__ import annotations
import os, shutil, subprocess, sys, tempfile, signal
from winjob import ManagedBrowser
from pathlib import Path


def windows_candidates():
    import winreg
    names=['chrome.exe','msedge.exe']
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice') as k:
            if str(winreg.QueryValueEx(k,'ProgId')[0]).lower().startswith('msedge'):
                names.reverse()
    except OSError:
        pass
    for name in names:
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for view in (0,winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive,rf'Software\Microsoft\Windows\CurrentVersion\App Paths\{name}',0,winreg.KEY_READ|view) as k:
                        value=winreg.QueryValueEx(k,None)[0]
                    yield Path(os.path.expandvars(str(value).strip('"')))
                except OSError:
                    pass
        relative = 'Google/Chrome/Application/chrome.exe' if name=='chrome.exe' else 'Microsoft/Edge/Application/msedge.exe'
        for key in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
            if os.environ.get(key):yield Path(os.environ[key])/relative
        path=shutil.which(name)
        if path:yield Path(path)


def find_browser():
    candidates=windows_candidates() if sys.platform=='win32' else (Path(p) for name in ('google-chrome','chromium','chromium-browser','microsoft-edge') if (p:=shutil.which(name)))
    return next((p for p in candidates if p.is_file()),None)


def command(browser, url, profile):
    # Separate profile prevents browser process reuse and interference with personal tabs.
    return [str(browser),f'--user-data-dir={profile}',f'--app={url}',
            '--no-first-run','--no-default-browser-check','--disable-background-mode',
            '--window-size=1360,880','--no-proxy-server']


def stop_child(child):
    if isinstance(child,ManagedBrowser):
        child.close_tree();return
    if getattr(child,'_cineus_group',False) is True:
        try:os.killpg(child.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:child.wait(timeout=3)
        except subprocess.TimeoutExpired:pass
        try:os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        child.wait(timeout=5);return
    if child.poll() is not None:return
    child.terminate()
    try:child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill();child.wait(timeout=5)


def launch(browser,url,profile):
    args=command(browser,url,profile)
    if sys.platform=='win32':
        if getattr(sys,'frozen',False):
            import ctypes
            kernel=ctypes.windll.kernel32
            kernel.SetDllDirectoryW(None)
            try:return ManagedBrowser(args)
            finally:kernel.SetDllDirectoryW(str(sys._MEIPASS))
        return ManagedBrowser(args)
    child=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    child._cineus_group=True
    return child


def run_window(url, root, ready, exited, log, timeout=20):
    """Return True after normal app close; False if startup failed. No global process kills."""
    browser=find_browser()
    if browser is None:
        log.warning('No standalone Chromium browser found');return False
    child=None;profile=None
    try:
        profile_parent=root/'renderer-sessions'
        profile_parent.mkdir(parents=True,exist_ok=True)
        profile=Path(tempfile.mkdtemp(prefix='window-',dir=profile_parent))
        log.info('Standalone renderer selected: %s',browser.name)
        child=launch(browser,url,profile)
        import time
        deadline=time.monotonic()+timeout
        while not exited.wait(.2):
            if child.poll() is not None:
                log.info('Standalone renderer exited; ready=%s, code=%s',ready.is_set(),child.returncode)
                return ready.is_set()
            if ready.is_set():break
            if time.monotonic()>=deadline:
                log.warning('Standalone renderer did not send startup heartbeat; using browser fallback')
                return False
        if exited.is_set():return True
        log.info('Standalone renderer ready')
        while not exited.wait(.25):
            if child.poll() is not None:
                log.info('Standalone renderer closed; code=%s',child.returncode)
                return True
        return True
    except OSError as exc:
        log.warning('Standalone renderer launch failed: %s',type(exc).__name__)
        return False
    finally:
        if child is not None:
            try:stop_child(child);log.info('Dedicated renderer process tree closed')
            except (OSError,subprocess.TimeoutExpired):log.warning('Standalone renderer did not stop cleanly')
        # Only the disposable renderer profile, never Cineus data or personal browser profiles.
        if profile is not None:
            try:shutil.rmtree(profile)
            except OSError:log.info('Temporary renderer cache will remain until Windows releases it')
