/**
 * Storybook dev-server middleware: answers the email stories' "Send to:" button.
 *
 * It renders the template with the same bundle the backend uses and sends it to a local SMTP catcher (Mailcatcher by
 * default), never to a real provider. Storybook loads this file through `getMiddleware(configDir)` and passes its
 * polka app, which has no body parser and a plain `http.ServerResponse`.
 */
const fs = require('fs');
const path = require('path');

const nodemailer = require('nodemailer');

const RENDERER_PATH = path.resolve(__dirname, '../../webapp-libs/webapp-emails/build/email-renderer/index.umd.js');
const SMTP_TIMEOUT_MS = 5000;
const MAX_BODY_BYTES = 1024 * 1024;

let renderEmail;

const sendJson = (res, statusCode, body) => {
  res.statusCode = statusCode;
  res.setHeader('Content-Type', 'application/json');
  res.end(JSON.stringify(body));
};

const readJsonBody = (req) =>
  new Promise((resolve, reject) => {
    let body = '';
    let size = 0;
    req.setEncoding('utf8');
    req.on('data', (chunk) => {
      size += Buffer.byteLength(chunk);
      if (size > MAX_BODY_BYTES) {
        // Drain the rest without buffering it, so the 413 response can still be written.
        req.removeAllListeners('data');
        req.resume();
        reject(Object.assign(new Error('Request body is too large'), { statusCode: 413 }));
        return;
      }
      body += chunk;
    });
    req.on('end', () => {
      try {
        resolve(JSON.parse(body));
      } catch (error) {
        reject(error);
      }
    });
    req.on('error', reject);
  });

const isNonEmptyString = (value) => typeof value === 'string' && value.trim() !== '';

// Node reports a refused connection to a dual-stack host as an AggregateError with an empty message.
const describeError = (error) => {
  if (isNonEmptyString(error.message)) {
    return error.message;
  }
  const causes = (error.errors || []).map((cause) => cause.message).filter(isNonEmptyString);
  return causes.length ? causes.join('; ') : error.code || String(error);
};

const getSmtpConfig = () => ({
  host: process.env.STORYBOOK_SMTP_HOST || 'localhost',
  port: Number(process.env.STORYBOOK_SMTP_PORT) || 1025,
  from: process.env.STORYBOOK_EMAIL_FROM || 'storybook@localhost',
});

// A browser sends Origin on a cross-site POST. Only the Storybook page itself may send; tools without Origin may too.
const isSameOrigin = (req) => {
  const { origin } = req.headers;
  if (!origin) {
    return true;
  }
  try {
    return new URL(origin).host === req.headers.host;
  } catch {
    return false;
  }
};

const handleSendEmail = async (req, res) => {
  if (!isSameOrigin(req)) {
    return sendJson(res, 403, { error: 'Requests from other origins are not allowed' });
  }

  // A JSON content type forces a CORS preflight on cross-origin requests; text/plain would skip it.
  if (!(req.headers['content-type'] || '').startsWith('application/json')) {
    return sendJson(res, 415, { error: 'Content-Type must be application/json' });
  }

  let payload;
  try {
    payload = await readJsonBody(req);
  } catch (error) {
    if (error.statusCode) {
      return sendJson(res, error.statusCode, { error: error.message });
    }
    return sendJson(res, 400, { error: 'Request body is not valid JSON' });
  }

  const { recipient, type, data = {} } = payload !== null && typeof payload === 'object' ? payload : {};
  if (!isNonEmptyString(recipient) || !isNonEmptyString(type)) {
    return sendJson(res, 400, { error: 'recipient and type are required' });
  }

  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    return sendJson(res, 400, { error: 'data must be an object' });
  }

  if (!renderEmail) {
    if (!fs.existsSync(RENDERER_PATH)) {
      return sendJson(res, 500, { error: 'Email renderer not built: run pnpm nx run webapp-emails:build' });
    }
    // The renderer reads this once, when it loads. A relative URL would resolve against Mailcatcher, so point it at
    // the assets Storybook serves from public/email-assets, as the backend points it at the web app. The port the
    // server listens on stays valid for the whole session; the client's Host header may name a short-lived tunnel.
    // A relative value, such as the commented `/email-assets` in .env.shared, gets the same origin.
    const assetsUrl = process.env.VITE_EMAIL_ASSETS_URL || '/email-assets';
    if (assetsUrl.startsWith('/')) {
      process.env.VITE_EMAIL_ASSETS_URL = `http://localhost:${req.socket.localPort}${assetsUrl}`;
    }
    // Loaded once: a template rebuilt while Storybook runs is picked up after a restart.
    renderEmail = require(RENDERER_PATH).renderEmail;
  }

  let email;
  try {
    email = renderEmail(type, data, 'en');
  } catch (error) {
    return sendJson(res, 500, { error: error.message });
  }

  const { host, port, from } = getSmtpConfig();
  const transport = nodemailer.createTransport({
    host,
    port,
    secure: false,
    ignoreTLS: true,
    connectionTimeout: SMTP_TIMEOUT_MS,
    greetingTimeout: SMTP_TIMEOUT_MS,
    socketTimeout: SMTP_TIMEOUT_MS,
  });

  let info;
  try {
    info = await transport.sendMail({ from, to: recipient, subject: email.subject, html: email.html });
  } catch (error) {
    return sendJson(res, 502, { error: `Could not send through SMTP at ${host}:${port}: ${describeError(error)}` });
  }

  // nodemailer resolves when the server accepts at least one address of a list. Name the accepted ones too, so a
  // retry can leave them out.
  if (info.rejected && info.rejected.length > 0) {
    const accepted = info.accepted && info.accepted.length > 0 ? `; sent to: ${info.accepted.join(', ')}` : '';
    return sendJson(res, 502, { error: `SMTP at ${host}:${port} rejected: ${info.rejected.join(', ')}${accepted}` });
  }

  return sendJson(res, 200, { ok: true });
};

module.exports = (app) => {
  app.post('/sendEmail', (req, res) => {
    handleSendEmail(req, res).catch((error) => sendJson(res, 500, { error: error.message }));
  });
};
