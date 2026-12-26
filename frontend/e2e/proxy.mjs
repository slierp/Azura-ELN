/**
 * e2e/proxy.mjs - the tiny production-shape proxy (§F, prompt 12).
 *
 * In production nginx fronts the SSR app and proxies `/backend/api/*` to the
 * backend (server.ts deliberately 404s that prefix). This proxy reproduces
 * that shape locally so `e2e:prod` exercises the SHIPPED wire contract
 * (`${origin}/backend/api`) instead of the dev `http://localhost:8000/api`
 * hard-code + the request-level :8000->:8011 bridge used by `e2e:live`.
 *
 *   PROXY_PORT (default 4300)
 *     /backend/api/*  ->  API_ORIGIN (default http://localhost:8011) + /api/*
 *     everything else ->  SSR_ORIGIN (default http://localhost:4301)
 *
 * Cookies pass through untouched; they are host-scoped to `localhost` and
 * therefore port-independent, so a session created on the API origin is sent
 * to the proxy origin exactly like a real deployment.
 *
 * Usable standalone (`node e2e/proxy.mjs`) or in-process via startProxy().
 */
import http from 'node:http';
import { fileURLToPath } from 'node:url';

const HOP_HEADERS = new Set([
  'connection',
  'keep-alive',
  'transfer-encoding',
  'content-encoding', // node fetch decodes bodies; re-compressing would double-encode
  'content-length', // recomputed by the forwarding response
]);

function collectBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

/** Forward one request to `targetBase` (URL prefix rewritten by `rewrite`). */
async function forward(req, res, targetBase, rewrite) {
  const path = rewrite(req.url);
  const target = new URL(path, targetBase);
  const headers = {};
  for (const [k, v] of Object.entries(req.headers)) {
    if (!HOP_HEADERS.has(k.toLowerCase())) headers[k] = v;
  }
  const hasBody = !['GET', 'HEAD'].includes(req.method);
  const body = hasBody ? await collectBody(req) : undefined;

  const r = await fetch(target, {
    method: req.method,
    headers,
    body,
    redirect: 'manual',
    // the e2e backend is plain HTTP; no TLS semantics to mirror here
  });

  // raw node:http response - res.status()/res.append() are express-only and
  // do not exist here (they crashed the prod proxy with "res.status is not a
  // function" on the first forwarded request). setHeader() + statusCode + end.
  for (const [k, v] of r.headers) {
    if (k.toLowerCase() === 'set-cookie') continue; // re-set below as an array
    if (!HOP_HEADERS.has(k.toLowerCase())) res.setHeader(k, v);
  }
  const cookies = r.headers.getSetCookie?.() ?? [];
  if (cookies.length) res.setHeader('Set-Cookie', cookies); // array form -> one header per cookie
  res.statusCode = r.status;
  res.end(Buffer.from(await r.arrayBuffer()));
}

/**
 * Start the proxy. Returns { server, proxyBase, close() }.
 * @param {object} [opts]
 * @param {number} [opts.proxyPort=4300]
 * @param {string} [opts.ssrOrigin='http://localhost:4301']
 * @param {string} [opts.apiOrigin='http://localhost:8011']
 */
export async function startProxy(opts = {}) {
  const proxyPort = opts.proxyPort ?? Number(process.env.E2E_PROXY_PORT || 4300);
  const ssrOrigin = opts.ssrOrigin ?? process.env.E2E_SSR_ORIGIN ?? 'http://localhost:4301';
  const apiOrigin = opts.apiOrigin ?? process.env.E2E_PROXY_API ?? 'http://localhost:8011';

  const server = http.createServer((req, res) => {
    // plain node:http - the request path lives on req.url (no express here)
    const handler = req.url?.startsWith('/backend/api')
      ? forward(req, res, apiOrigin, (u) => u.replace(/^\/backend\/api/, '/api'))
      : forward(req, res, ssrOrigin, (u) => u);
    handler.catch((e) => {
      if (!res.headersSent) {
        res.statusCode = 502;
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ error: `proxy: ${String(e.message ?? e)}` }));
      } else {
        res.destroy();
      }
    });
  });

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(proxyPort, '127.0.0.1', resolve);
  });

  return {
    server,
    proxyPort,
    proxyBase: `http://localhost:${proxyPort}`,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

// Standalone use: `node e2e/proxy.mjs` (env: E2E_PROXY_PORT / E2E_SSR_ORIGIN / E2E_PROXY_API).
if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const p = await startProxy();
  console.log(`[proxy] listening on ${p.proxyBase} -> ssr + /backend/api forwarding`);
  for (const sig of ['SIGINT', 'SIGTERM']) {
    process.on(sig, async () => {
      await p.close();
      process.exit(0);
    });
  }
}