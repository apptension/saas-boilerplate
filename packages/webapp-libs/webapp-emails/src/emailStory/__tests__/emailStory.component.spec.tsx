import { render, screen, waitFor } from '@testing-library/react';
import { userEvent } from '@testing-library/user-event';
import axios from 'axios';

import { EmailTemplateType } from '../../types';
import { EmailStory } from '../emailStory.component';

jest.mock('axios');

const mockedPost = axios.post as jest.MockedFunction<typeof axios.post>;

const emailData = { token: 'reset-token', userId: 'user-1' };

const renderStory = () =>
  render(
    <EmailStory type={EmailTemplateType.PASSWORD_RESET} subject="Reset your password" emailData={emailData}>
      <div>Email body</div>
    </EmailStory>
  );

const sendTo = async (recipient: string) => {
  const input = screen.getByRole('textbox');
  await userEvent.clear(input);
  await userEvent.type(input, recipient);
  await userEvent.click(screen.getByRole('button', { name: /send to/i }));
};

describe('EmailStory', () => {
  afterEach(() => {
    jest.resetAllMocks();
  });

  it('posts the recipient, template type and email data to /sendEmail', async () => {
    mockedPost.mockResolvedValue({ data: { ok: true } });
    renderStory();

    await sendTo('dev@example.com');

    expect(mockedPost).toHaveBeenCalledWith('/sendEmail', {
      recipient: 'dev@example.com',
      type: EmailTemplateType.PASSWORD_RESET,
      data: emailData,
    });
  });

  it('shows where to find the email when sending succeeds', async () => {
    mockedPost.mockResolvedValue({ data: { ok: true } });
    renderStory();

    await sendTo('dev@example.com');

    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Sent, open Mailcatcher at localhost:1080'));
  });

  it('shows the server error when sending fails', async () => {
    mockedPost.mockRejectedValue(
      Object.assign(new Error('Request failed with status code 502'), {
        response: { data: { error: 'Could not send through SMTP at localhost:1025: connect ECONNREFUSED 127.0.0.1:1025' } },
      })
    );
    renderStory();

    await sendTo('dev@example.com');

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(
        'Failed: Could not send through SMTP at localhost:1025: connect ECONNREFUSED 127.0.0.1:1025'
      )
    );
  });

  it('shows the request error when the response has no error message', async () => {
    mockedPost.mockRejectedValue(Object.assign(new Error('Request failed with status code 404'), { response: {} }));
    renderStory();

    await sendTo('dev@example.com');

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent('Failed: Request failed with status code 404')
    );
  });

  it('shows a failure when the request rejects without an error', async () => {
    mockedPost.mockRejectedValue(undefined);
    renderStory();

    await sendTo('dev@example.com');

    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Failed: Unknown error'));
    expect(screen.getByRole('button', { name: /send/i })).toBeEnabled();
  });

  it('disables the button while the email is sending', async () => {
    mockedPost.mockReturnValue(new Promise(() => undefined));
    renderStory();

    await sendTo('dev@example.com');

    expect(screen.getByRole('button', { name: /send/i })).toBeDisabled();
    expect(mockedPost).toHaveBeenCalledTimes(1);
  });
});
