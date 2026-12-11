import axios, { AxiosError } from 'axios';
import { ReactNode, useState } from 'react';

import { EmailTemplateType } from '../types';
import {
  Container,
  Email,
  Header,
  RecipientInput,
  SendEmail,
  SendEmailButton,
  SendStatus,
  Subject,
} from './emailStory.styles';

type EmailStorybookProps = {
  children: ReactNode;
  type: EmailTemplateType;
  subject: ReactNode;
  emailData: Record<any, any>;
};

type SendEmailStatus =
  | { state: 'idle' }
  | { state: 'sending' }
  | { state: 'sent' }
  | { state: 'failed'; error: string };

// The Storybook middleware answers with `{ error }`; anything else (a static build answers 404) falls back to the
// request error itself.
const getSendErrorMessage = (error: unknown) =>
  (error as AxiosError<{ error?: string }> | null | undefined)?.response?.data?.error ??
  (error instanceof Error ? error.message : String(error ?? 'Unknown error'));

const statusText = (status: SendEmailStatus) => {
  switch (status.state) {
    case 'sending':
      return 'Sending...';
    case 'sent':
      return 'Sent, open Mailcatcher at localhost:1080';
    case 'failed':
      return `Failed: ${status.error}`;
    default:
      return null;
  }
};

export const EmailStory = ({ children, subject, emailData, type }: EmailStorybookProps) => {
  const [recipient, setRecipient] = useState('yourmail@mail.com');
  const [status, setStatus] = useState<SendEmailStatus>({ state: 'idle' });

  const handleSendEmail = async () => {
    setStatus({ state: 'sending' });
    try {
      await axios.post('/sendEmail', { recipient, type, data: emailData });
      setStatus({ state: 'sent' });
    } catch (error) {
      setStatus({ state: 'failed', error: getSendErrorMessage(error) });
    }
  };

  return (
    <Container>
      <Header>
        <Subject>{subject}</Subject>
        <SendEmail>
          <div>
            <SendEmailButton onClick={handleSendEmail} disabled={status.state === 'sending'}>
              Send to:{' '}
            </SendEmailButton>
            <RecipientInput value={recipient} onChange={(e) => setRecipient(e.target.value)} />
          </div>
          <SendStatus role="status" $failed={status.state === 'failed'}>
            {statusText(status)}
          </SendStatus>
        </SendEmail>
      </Header>
      <Email>{children}</Email>
    </Container>
  );
};
