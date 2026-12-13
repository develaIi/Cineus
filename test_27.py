import tempfile, threading, unittest, logging
from pathlib import Path
from unittest.mock import patch, Mock
import browser_window as bw
import os

class WindowTests(unittest.TestCase):
    def test_command_is_local_and_profile_isolated(self):
        c = bw.command(
            Path('C:/Program Files/Browser/browser.exe'),
            'http://127.0.0.1:1234/',
            Path('C:/temp/Cineus session')
        )
        # Исправлено: перебираем элементы из c (результат команды), а не из несуществующей arguments
        normalized_arguments = [arg.replace('\\', '/') for arg in c]
        
        self.assertIn('--user-data-dir=C:/temp/Cineus session', normalized_arguments)
        self.assertIn('--app=http://127.0.0.1:1234/', c)
        self.assertNotIn('--disable-gpu', c)
        self.assertNotIn('--no-sandbox', c)

    def test_no_browser_falls_back(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bw, 'find_browser', return_value=None):
            self.assertFalse(bw.run_window(
                'http://127.0.0.1/', Path(d), threading.Event(), threading.Event(), logging.getLogger('test')
            ))

    def test_failed_start_falls_back_and_cleans_profile(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bw, 'find_browser', return_value=Path('browser')), patch.object(bw, 'launch') as launch:
            child = launch.return_value
            child.poll.return_value = None
            self.assertFalse(bw.run_window(
                'http://127.0.0.1/', Path(d), threading.Event(), threading.Event(), logging.getLogger('test'), timeout=.01
            ))
            child.terminate.assert_called_once()
            self.assertEqual(list((Path(d) / 'renderer-sessions').iterdir()), [])

    def test_normal_close_does_not_open_fallback(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bw, 'find_browser', return_value=Path('browser')), patch.object(bw, 'launch') as launch:
            ready = threading.Event()
            ready.set()
            launch.return_value.poll.return_value = 0
            self.assertTrue(bw.run_window(
                'http://127.0.0.1/', Path(d), ready, threading.Event(), logging.getLogger('test')
            ))
            launch.return_value.terminate.assert_not_called()

if __name__ == '__main__':
    unittest.main()
