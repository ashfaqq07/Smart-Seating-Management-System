import 'dotenv/config';
import express, { Request, Response } from 'express';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const SESSION_COOKIE_NAME = 'smartseat_session';
const SESSION_SECRET =
  process.env.SESSION_SECRET ||
  process.env.FLASK_SECRET_KEY ||
  'smartseat_dev_session_secret_key_change_in_prod';

interface BridgeResponse {
  status: number;
  payload: Record<string, unknown>;
  set_session_user_id?: string;
  clear_session?: boolean;
}

function resolvePythonBin(): string {
  if (process.env.PYTHON_BIN) {
    return process.env.PYTHON_BIN;
  }
  const candidates = process.platform === 'win32' ? ['python', 'python3'] : ['python3', 'python'];
  for (const bin of candidates) {
    const check = spawnSync(bin, ['--version'], { stdio: 'ignore' });
    if (check.status === 0) {
      return bin;
    }
  }
  return candidates[0];
}

const PYTHON_BIN = resolvePythonBin();

function signSessionToken(userId: string): string {
  const payload = Buffer.from(JSON.stringify({ uid: userId, iat: Date.now() })).toString('base64url');
  const sig = crypto.createHmac('sha256', SESSION_SECRET).update(payload).digest('base64url');
  return `${payload}.${sig}`;
}

function verifySessionToken(token: string | undefined | null): string | null {
  if (!token || typeof token !== 'string') return null;
  const parts = token.split('.');
  if (parts.length !== 2) return null;
  const [payload, sig] = parts;
  const expected = crypto.createHmac('sha256', SESSION_SECRET).update(payload).digest('base64url');
  const sigBuf = Buffer.from(sig);
  const expBuf = Buffer.from(expected);
  if (sigBuf.length !== expBuf.length || !crypto.timingSafeEqual(sigBuf, expBuf)) {
    return null;
  }
  try {
    const parsed = JSON.parse(Buffer.from(payload, 'base64url').toString('utf-8'));
    return typeof parsed?.uid === 'string' ? parsed.uid : null;
  } catch {
    return null;
  }
}

function parseCookies(header: string | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  if (!header) return out;
  for (const part of header.split(';')) {
    const idx = part.indexOf('=');
    if (idx > 0) {
      const k = part.slice(0, idx).trim();
      const v = part.slice(idx + 1).trim();
      out[k] = decodeURIComponent(v);
    }
  }
  return out;
}

function getAuthenticatedUserId(req: Request): string | null {
  const authHeader = req.headers.authorization;
  if (authHeader && authHeader.startsWith('Bearer ')) {
    const uid = verifySessionToken(authHeader.slice(7).trim());
    if (uid) return uid;
  }
  const cookies = parseCookies(req.headers.cookie);
  return verifySessionToken(cookies[SESSION_COOKIE_NAME]);
}

function callPythonBridge(input: Record<string, unknown>): Promise<BridgeResponse> {
  return new Promise((resolve, reject) => {
    const child = spawn(PYTHON_BIN, ['-B', '-m', 'backend.bridge'], {
      cwd: __dirname,
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });

    child.on('error', (err) => {
      reject(new Error(`Failed to start Python bridge (${PYTHON_BIN}): ${err.message}`));
    });

    child.on('close', (code) => {
      if (code !== 0) {
        reject(new Error(stderr.trim() || `Python bridge exited with code ${code}`));
        return;
      }
      try {
        resolve(JSON.parse(stdout) as BridgeResponse);
      } catch (err) {
        reject(
          new Error(
            `Invalid JSON from Python bridge: ${err instanceof Error ? err.message : String(err)}`
          )
        );
      }
    });

    child.stdin.write(JSON.stringify(input));
    child.stdin.end();
  });
}

function setSessionCookie(res: Response, req: Request, token: string, clear = false) {
  const isHttps = req.secure || req.headers['x-forwarded-proto'] === 'https';
  const parts = [
    `${SESSION_COOKIE_NAME}=${clear ? '' : encodeURIComponent(token)}`,
    'Path=/',
    'HttpOnly',
    clear ? 'Max-Age=0' : 'Max-Age=604800',
    isHttps ? 'SameSite=None' : 'SameSite=Lax',
  ];
  if (isHttps) {
    parts.push('Secure');
  }
  res.setHeader('Set-Cookie', parts.join('; '));
}

async function startServer() {
  // Ensure SQLite schema & initial seed data are initialized before serving traffic
  try {
    await callPythonBridge({ action: 'init' });
  } catch (err) {
    console.error('Database initialization error:', err);
  }

  const app = express();
  app.set('trust proxy', 1);
  app.use(express.json({ limit: '10mb' }));

  app.all('/api/*', async (req: Request, res: Response) => {
    try {
      const userId = getAuthenticatedUserId(req);
      const bridgeRes = await callPythonBridge({
        method: req.method,
        path: req.path,
        body: req.body,
        user_id: userId,
      });

      if (bridgeRes.set_session_user_id) {
        const token = signSessionToken(bridgeRes.set_session_user_id);
        setSessionCookie(res, req, token, false);
        const dataObj = bridgeRes.payload?.data;
        if (dataObj && typeof dataObj === 'object' && !Array.isArray(dataObj)) {
          (dataObj as Record<string, unknown>).token = token;
        }
      } else if (bridgeRes.clear_session) {
        setSessionCookie(res, req, '', true);
      }

      res.status(bridgeRes.status || 200).json(bridgeRes.payload);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Internal backend bridge error';
      console.error(`API error on ${req.method} ${req.path}:`, message);
      res.status(500).json({ success: false, error: message });
    }
  });

  if (process.env.NODE_ENV === 'production' && fs.existsSync(path.join(__dirname, 'dist'))) {
    const distDir = path.join(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  } else {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        hmr: process.env.DISABLE_HMR !== 'true',
        watch: process.env.DISABLE_HMR === 'true' ? null : {},
      },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`SmartSeat full-stack server running on http://0.0.0.0:${PORT}`);
  });
}

startServer();
