from dataclasses import replace
from contextlib import closing
from decimal import localcontext
import json
import os
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from carr_library.providers import ProviderError, ProviderProfile, ProviderRequest
from carr_library.ui.api_connections import ConnectionsController, parse_budget


class LocalTransport:
    def __init__(self):
        self.called = 0

    def post(self, profile, route, body, headers, **kwargs):
        self.called += 1
        return b'{"choices":[{"message":{"content":"Local generated text"}}]}'


class ConnectionControllerTests(unittest.TestCase):
    def test_decimal_budget_is_exact(self):
        self.assertEqual(parse_budget('0.012345'), 12345)
        for value in ('NaN', 'Infinity', '-1', '10001', '0.0000001', 'not money'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_budget(value)

    def test_decimal_budget_does_not_round_or_underflow_in_ambient_context(self):
        valid = {'0': 0, '-0e-999999': 0, '0.012345': 12345,
                 '1e-6': 1, '0.0000010000000000000000000000000000000000': 1,
                 '9999.999999': 9999999999, '10000.000000000000000000': 10000000000}
        invalid = ('0.0000010000000000000000000000000000000001',
                   '0.012345000000000000000000000000000001',
                   '9999.999999000000000000000000000000000001',
                   '1e-999999999999999999', '0.0000001', '10000.0000001')
        for precision in (6, 28, 50):
            with localcontext() as context:
                context.prec = precision
                for text, expected in valid.items():
                    with self.subTest(precision=precision, text=text):
                        self.assertEqual(parse_budget(text), expected)
                for text in invalid:
                    with self.subTest(precision=precision, text=text), self.assertRaises(ValueError):
                        parse_budget(text)

    def test_cleanup_failure_preserves_uncertain_charge_or_unsent_cancellation(self):
        for before_send in (False, True):
            with self.subTest(before_send=before_send), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / 'private'
                root.mkdir()
                transport = LocalTransport()
                controller = ConnectionsController(root, transport=transport)
                profile = ProviderProfile('local', 'Local', 'openai-compatible',
                    'http://127.0.0.1:8080/v1', 'model', ('llm',), local=True)
                output = Path(temp) / 'result.txt'
                unlink = os.unlink
                def obstruct_result_cleanup(path, *args, **kwargs):
                    if Path(path).name.startswith('.provider-result-'):
                        raise PermissionError('synthetic cleanup denial')
                    return unlink(path, *args, **kwargs)
                cancellations = iter((False, before_send))
                expected = ('No request was sent' if before_send else 'uncertain charge status')
                with patch.object(transport, 'post', side_effect=TimeoutError('synthetic transport failure')) as send, \
                        patch('os.unlink', side_effect=obstruct_result_cleanup):
                    with self.assertRaisesRegex(ProviderError, expected) as caught:
                        controller.run(profile, ProviderRequest('llm', 'Test'), output,
                            approved=True, estimate_micros=0, cancelled=lambda: next(cancellations))
                    self.assertEqual(send.call_count, 0 if before_send else 1)
                self.assertEqual(caught.exception.__notes__,
                    ['Temporary provider result cleanup failed: PermissionError'])
                with closing(sqlite3.connect(root / 'api-operations.sqlite')) as db:
                    rows = db.execute('SELECT state,estimate_micros,output_sha256 FROM operation').fetchall()
                self.assertEqual(rows, [('cancelled_before_send' if before_send else 'uncertain', 0, None)])
                self.assertFalse(output.exists())
                temporary, = Path(temp).glob('.provider-result-*')
                self.assertEqual(temporary.read_bytes(), b'')

    def test_profile_does_not_enable_remote_calls_and_output_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'private'
            root.mkdir()
            transport = LocalTransport()
            controller = ConnectionsController(root, transport=transport)
            profile = ProviderProfile('local', 'Local model', 'openai-compatible',
                'http://127.0.0.1:8080/v1', 'local-model', ('llm',), local=True)
            controller.store.save(profile)
            self.assertEqual(transport.called, 0)
            request = ProviderRequest('llm', 'Synthetic task')
            target = Path(temp) / 'result.txt'
            with self.assertRaises(ValueError):
                controller.run(profile, request, target, estimate_micros=0)
            self.assertEqual(transport.called, 0)
            result = controller.run(profile, request, target, approved=True, estimate_micros=0)
            self.assertEqual(target.read_text(), 'Local generated text')
            self.assertEqual(result['billed_cost'], 'unknown')
            with self.assertRaises(FileExistsError):
                controller.run(profile, request, target, approved=True, estimate_micros=0)
            self.assertEqual(transport.called, 1)

    def test_output_is_checked_before_any_billable_request(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'private'
            root.mkdir()
            transport = LocalTransport()
            controller = ConnectionsController(root, transport=transport)
            profile = ProviderProfile('local', 'Local model', 'openai-compatible',
                'http://127.0.0.1:8080/v1', 'local-model', ('llm',), local=True)
            request = ProviderRequest('llm', 'Synthetic task')
            for output in (root / 'library.sqlite', Path(temp) / 'CON.txt', Path(temp) / 'audio:secret.mp3'):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    controller.run(profile, request, output, approved=True, estimate_micros=0)
            with patch('tempfile.mkstemp', side_effect=OSError('full disk')):
                with self.assertRaises(OSError):
                    controller.run(profile, request, Path(temp) / 'result.txt', approved=True, estimate_micros=0)
            self.assertEqual(transport.called, 0)

    def test_post_generation_disk_failure_warns_against_rebilling(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'private'
            root.mkdir()
            transport = LocalTransport()
            controller = ConnectionsController(root, transport=transport)
            profile = ProviderProfile('local', 'Local', 'openai-compatible',
                'http://127.0.0.1:8080/v1', 'model', ('llm',), local=True)
            original_fsync = os.fsync
            def result_fsync(fd):
                # The durable review now precedes dispatch. Fault only the
                # chosen output after a completed response, preserving that
                # review and the independent private recovery artifacts.
                info = os.fstat(fd)
                if any(os.path.samestat(info, item.stat())
                       for item in Path(temp).glob('.provider-result-*')):
                    raise OSError('full disk')
                return original_fsync(fd)
            with patch('os.fsync', side_effect=result_fsync):
                with self.assertRaisesRegex(ValueError, 'do not repeat the paid request'):
                    controller.run(profile, ProviderRequest('llm', 'Test'), Path(temp) / 'result.txt',
                                   approved=True, estimate_micros=0)
            self.assertEqual(transport.called, 1)
            from carr_library.provider_history import ProviderHistory
            history = ProviderHistory(root)
            record, = history.records()
            self.assertEqual(record['state'], 'complete')
            self.assertEqual(history.artifact(record['context']['operation']), b'Local generated text')



class MenuMnemonicTests(unittest.TestCase):
    def test_actual_settings_and_tools_keep_distinct_access_keys_and_dispatch(self):
        """Headless installer protocol; native wx remains a separate gate."""
        from types import SimpleNamespace
        from carr_library.ui import api_connections, assistant_dialog

        # Other top-level captions in the current DesktopFrame composition.
        # Language actions reuse Audio; document conversion reuses Tools.
        prefix = ('&File', '&Library', '&Research', '&Bibliography', '&Academic',
                  '&Help', '&Source', 'Rea&ding', 'A&udio')
        menus = [(caption, Mock()) for caption in prefix]
        bar = SimpleNamespace(
            Append=lambda menu, caption: menus.append((caption, menu)),
            FindMenu=lambda title: next((index for index, (caption, _) in enumerate(menus)
                                         if caption.replace('&', '') == title), -1),
            GetMenu=lambda index: menus[index][1],
        )
        bindings = []
        frame = SimpleNamespace(menu_bar=bar, GetMenuBar=lambda: bar,
            Bind=lambda event, handler, item: bindings.append((event, handler, item)))
        wx = SimpleNamespace(Menu=Mock(side_effect=Mock), ID_ANY=-1,
                             NOT_FOUND=-1, EVT_MENU=object())
        with patch.dict('sys.modules', {'wx': wx}), \
                patch.object(api_connections, 'show_api_connections') as show_connections, \
                patch.object(assistant_dialog, 'show_assistant') as show_assistant:
            api_connections.install_api_connection_actions(frame)
            assistant_dialog.install_assistant_actions(frame)
            bar.Append(Mock(), '&Options')
            captions = [caption for caption, _ in menus]
            access_keys = [caption.split('&', 1)[1][0].casefold()
                           for caption in captions if '&' in caption]
            self.assertEqual(len(access_keys), len(set(access_keys)))
            self.assertEqual([caption.replace('&', '') for caption in captions],
                ['File', 'Library', 'Research', 'Bibliography', 'Academic', 'Help',
                 'Source', 'Reading', 'Audio', 'Settings', 'Tools', 'Options'])
            settings = bar.GetMenu(bar.FindMenu('Settings'))
            tools = bar.GetMenu(bar.FindMenu('Tools'))
            settings.Append.assert_called_once_with(wx.ID_ANY, 'AI and API &connections...')
            tools.Append.assert_called_once_with(wx.ID_ANY, 'Local assistant...\tCtrl+Alt+J')
            self.assertEqual(len(bindings), 2)
            for (_, handler, item), menu in zip(bindings, (settings, tools)):
                self.assertIs(item, menu.Append.return_value)
                handler(None)
            self.assertTrue(all(event is wx.EVT_MENU for event, _, _ in bindings))
            show_connections.assert_called_once_with(frame)
            show_assistant.assert_called_once_with(frame)

if __name__ == '__main__':
    unittest.main()
