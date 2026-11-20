"""Authorization changes while reading the live IMAP draft must stop SMTP."""
import unittest
from fastapi import HTTPException
from tests import test_mail_sending as fixtures


class SendReauthorizationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ServiceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_identity_revoked_during_live_draft_read_stops_before_claim(self):
        case = self.fixture
        key = case.preview()
        original = case.pilot.live_snapshot

        def read_and_revoke(*args):
            case.service.principal_loader = lambda *_: None
            return original(*args)

        case.pilot.live_snapshot = read_and_revoke
        with self.assertRaises(HTTPException):
            case.service.handle(case.actor, {'action': 'send', 'send_id': key}, case.grant)
        self.assertEqual(case.calls, [])
        self.assertEqual(case.ledger.rows[key]['state'], 'preview')

    def test_mailbox_rebound_during_live_read_stops_before_claim(self):
        case = self.fixture
        key = case.preview()
        original = case.pilot.live_snapshot

        def read_and_rebind(*args):
            case.pilot.authorize = lambda *_: 'different@example.test'
            return original(*args)

        case.pilot.live_snapshot = read_and_rebind
        with self.assertRaises(HTTPException):
            case.service.handle(case.actor, {'action': 'send', 'send_id': key}, case.grant)
        self.assertEqual(case.calls, [])
        self.assertEqual(case.ledger.rows[key]['state'], 'preview')

    def test_switch_disabled_during_live_read_stops_before_claim(self):
        case = self.fixture
        key = case.preview()
        original = case.pilot.live_snapshot

        def read_and_disable(*args):
            import os
            os.environ['UTIDE_MAIL_SEND_ENABLED'] = '0'
            return original(*args)

        case.pilot.live_snapshot = read_and_disable
        with self.assertRaises(HTTPException):
            case.service.handle(case.actor, {'action': 'send', 'send_id': key}, case.grant)
        self.assertEqual(case.calls, [])
        self.assertEqual(case.ledger.rows[key]['state'], 'preview')
