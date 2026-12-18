"""Unit tests for GUI-independent diagnostics presentation and worker."""
import queue
import unittest

from modules.diagnostics_view import diagnostics_cards, diagnostics_status, collect_diagnostics


def section(*rows):
    return {'status': 'ok', 'data': list(rows)}


def lookup(snapshot, title):
    return next(card for card in diagnostics_cards(snapshot) if card[0] == title)


class DiagnosticsViewTests(unittest.TestCase):
    def test_all_sections_render_when_unavailable(self):
        cards = diagnostics_cards({'status': 'unavailable', 'sections': {}})
        self.assertEqual(len(cards), 10)
        self.assertTrue(all(card[2] == 'Information unavailable.' for card in cards))

    def test_memory_total_and_modules(self):
        snapshot = {'sections': {'memory': section(
            {'capacity_bytes': 16 * 1024**3, 'smbios_memory_type': 26, 'slot': 'A1'},
            {'capacity_bytes': 16 * 1024**3, 'smbios_memory_type': 26, 'slot': 'B1'})}}
        _, groups, reason = lookup(snapshot, 'Memory')
        self.assertIsNone(reason)
        self.assertEqual(dict(groups[0][1])['Total reported capacity'], '32 GiB')
        self.assertEqual(dict(groups[1][1])['Type'], 'DDR4')
        self.assertEqual(dict(groups[2][1])['Slot'], 'B1')

    def test_unknown_capacity_does_not_invent_total(self):
        snapshot = {'sections': {'memory': section(
            {'capacity_bytes': 16 * 1024**3}, {'capacity_bytes': None})}}
        _, groups, _ = lookup(snapshot, 'Memory')
        self.assertEqual(len(groups), 2)
        self.assertEqual(dict(groups[1][1])['Capacity'], 'Unavailable')

    def test_multiple_graphics_adapters(self):
        snapshot = {'sections': {'gpu': section({'name': 'NVIDIA'}, {'name': 'AMD'})}}
        _, groups, _ = lookup(snapshot, 'Graphics')
        self.assertEqual([dict(rows)['Adapter'] for _, rows in groups], ['NVIDIA', 'AMD'])

    def test_security_false_is_distinct_from_unknown(self):
        snapshot = {'sections': {'secure_boot': section({'enabled': False}),
                                 'tpm': section({'present': True, 'ready': None})}}
        _, groups, _ = lookup(snapshot, 'Secure Boot')
        self.assertEqual(dict(groups[0][1])['Status'], 'Disabled')
        _, groups, _ = lookup(snapshot, 'Trusted Platform Module (TPM)')
        self.assertEqual(dict(groups[0][1]), {'Present': 'Yes', 'Ready': 'Unavailable'})

    def test_security_unavailable_is_not_disabled(self):
        snapshot = {'sections': {'secure_boot': {'status': 'unavailable', 'data': []}}}
        _, groups, reason = lookup(snapshot, 'Secure Boot')
        self.assertEqual(groups, ())
        self.assertEqual(reason, 'Information unavailable.')

    def test_partial_status(self):
        self.assertIn('Some information is unavailable', diagnostics_status({'status': 'partial'})[0])

    def test_timeout_keeps_firmware_result(self):
        snapshot = {'status': 'timeout', 'sections': {
            'cpu': {'status': 'timeout', 'data': []},
            'firmware': section({'boot_mode': 'UEFI'})}}
        self.assertEqual(lookup(snapshot, 'Processor')[2], 'Query timed out.')
        self.assertEqual(dict(lookup(snapshot, 'Firmware')[1][0][1])['Boot mode'], 'UEFI')

    def test_worker_success(self):
        events = queue.Queue()
        snapshot = {'status': 'ok', 'sections': {}}
        collect_diagnostics(events, lambda: snapshot)
        self.assertEqual(events.get_nowait(), ('diagnostics_result', snapshot))

    def test_worker_failure(self):
        events = queue.Queue()
        def fail():
            raise OSError('private details')
        collect_diagnostics(events, fail)
        self.assertEqual(events.get_nowait(),
                         ('diagnostics_result', {'status': 'unavailable', 'sections': {}}))

    def test_worker_invalid_result(self):
        events = queue.Queue()
        collect_diagnostics(events, lambda: None)
        self.assertEqual(events.get_nowait()[1]['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
