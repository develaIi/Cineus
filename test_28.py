import os,signal,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import browser_window as bw

class ShutdownTests(unittest.TestCase):
    def test_windows_job_closed_even_when_root_already_exited(self):
        child=Mock(spec=bw.ManagedBrowser)
        child.poll.return_value=0
        bw.stop_child(child)
        child.close_tree.assert_called_once()
    @unittest.skipIf(sys.platform=='win32','POSIX process-group test')
    def test_descendant_stops_after_root_exit(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'pid'
            code='import subprocess,sys,pathlib; p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]);pathlib.Path(sys.argv[1]).write_text(str(p.pid))'
            p=subprocess.Popen([sys.executable,'-c',code,str(path)],start_new_session=True)
            p._cineus_group=True;p.wait(timeout=5);pid=int(path.read_text())
            try:
                bw.stop_child(p)
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    stat=Path(f'/proc/{pid}/stat')
                    if not stat.exists() or stat.read_text().split(') ')[1].startswith('Z'):break
                    time.sleep(.05)
                else:self.fail('descendant still running')
            finally:
                try:os.kill(pid,signal.SIGKILL)
                except ProcessLookupError:pass
if __name__=='__main__':unittest.main()
