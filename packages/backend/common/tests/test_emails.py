from unittest.mock import Mock, patch, MagicMock
import json

import pytest
from django.conf import settings

from django.core import mail
from ..emails import Email, send_email

pytestmark = pytest.mark.django_db


class TestEmail:
    @patch('common.emails.send_email')
    def test_send_without_serializer_passes_empty_data(self, send_email):
        class EmailWithoutSerializer(Email):
            name = 'EMAIL_WITHOUT_SERIALIZER'

        EmailWithoutSerializer(to='test@example.org').send()

        send_email.apply_async.assert_called_once_with(('test@example.org', 'EMAIL_WITHOUT_SERIALIZER', {}, 'en'))


class TestSendEmail:
    @patch('common.emails.subprocess.run')
    @patch('common.emails.send_email.update_state')
    def test_send_example_email(self, mock_update_state, mock_subprocess):
        # Mock the node subprocess to return a valid email JSON
        mock_process = Mock()
        mock_process.stdout = json.dumps(
            {
                'subject': 'Activate your account',
                'html': f'<p>Click <a href="http://localhost:3000/en/auth/confirm/test-user/test-token">here</a> to activate</p>',
            }
        ).encode('utf-8')
        mock_subprocess.return_value = mock_process

        to = 'test@example.org'
        email_type = 'ACCOUNT_ACTIVATION'
        email_data = {'token': 'test-token', 'user_id': 'test-user'}

        # Call the run method - celery binds self automatically, so we don't pass it
        send_email.run(to, email_type, email_data)

        assert len(mail.outbox) == 1

        sent_email = mail.outbox[0]
        assert sent_email.to == [to]
        assert sent_email.from_email == settings.EMAIL_FROM_ADDRESS
        assert f"http://localhost:3000/en/auth/confirm/{email_data['user_id']}/{email_data['token']}" in sent_email.body

    @patch('common.emails.subprocess.run')
    def test_send_email_with_none_data_renders_empty_data(self, mock_subprocess):
        mock_process = Mock()
        mock_process.stdout = json.dumps({'subject': 'Subscription error', 'html': '<p>Error</p>'}).encode('utf-8')
        mock_subprocess.return_value = mock_process

        # Tasks queued before the Email.send() fix carry None as the email data
        send_email.run('test@example.org', 'SUBSCRIPTION_ERROR', None)

        render_script = mock_subprocess.call_args.kwargs['input'].decode('utf-8')
        assert "renderEmail('SUBSCRIPTION_ERROR', {}, 'en'" in render_script
        assert len(mail.outbox) == 1
