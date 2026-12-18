'use strict';

/* Hollin Skin Clinic, a made-up clinic for the booking assistant demo. Booking server, copied from the You Aesthetics project.
   No dependencies: Node's built-in http server and SQLite.
   Run with `node server.js` (PORT and HOST can be set in the environment). */

const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { DatabaseSync } = require('node:sqlite');
const CONFIG = require('./config');

const PORT = Number(process.env.PORT) || 5050;
const HOST = process.env.HOST || '127.0.0.1';
const PUBLIC_DIR = path.join(__dirname, 'public');
const DATA_DIR = process.env.DATA_DIR || path.join(__dirname, 'data');
const TZ = CONFIG.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone;
const SERVICES = new Map(CONFIG.services.map((s) => [s.id, s]));
// Bookings allowed per hour from one address. 10 suits a real clinic's booking page. The web demo (web.py) raises it,
// because there every booking reaches this server from the one demo program; web.py applies its own limits per visitor.
const BOOKINGS_PER_HOUR = Number(process.env.BOOKINGS_PER_HOUR) || 10;

fs.mkdirSync(DATA_DIR, { recursive: true });

/* ---------- Database ---------- */
const db = new DatabaseSync(path.join(DATA_DIR, 'bookings.db'));
db.exec(`
  PRAGMA journal_mode = WAL;
  CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY,
    ref          TEXT NOT NULL UNIQUE,
    service_id   TEXT NOT NULL,
    service_name TEXT NOT NULL,
    mins         INTEGER NOT NULL,
    price        INTEGER NOT NULL,
    date         TEXT NOT NULL,      -- YYYY-MM-DD, clinic local
    time         INTEGER NOT NULL,   -- minutes from midnight, clinic local
    name         TEXT NOT NULL,
    email        TEXT NOT NULL,
    phone        TEXT NOT NULL,
    notes        TEXT NOT NULL DEFAULT '',
    first_visit  INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'confirmed',  -- confirmed | cancelled
    created_at   TEXT NOT NULL,
    cancelled_at TEXT
  );
  CREATE INDEX IF NOT EXISTS bookings_date ON bookings (date, status);
`);

const q = {
  dayBookings: db.prepare(`SELECT time, mins FROM bookings WHERE date = ? AND status = 'confirmed'`),
  rangeBookings: db.prepare(`SELECT date, time, mins FROM bookings WHERE date BETWEEN ? AND ? AND status = 'confirmed'`),
  insert: db.prepare(`INSERT INTO bookings
    (ref, service_id, service_name, mins, price, date, time, name, email, phone, notes, first_visit, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`),
  refExists: db.prepare(`SELECT 1 FROM bookings WHERE ref = ?`),
  upcoming: db.prepare(`SELECT * FROM bookings WHERE status = 'confirmed' AND date >= ? ORDER BY date, time`),
  past: db.prepare(`SELECT * FROM bookings WHERE status = 'confirmed' AND date < ? ORDER BY date DESC, time DESC LIMIT 300`),
  cancelled: db.prepare(`SELECT * FROM bookings WHERE status = 'cancelled' ORDER BY date DESC, time DESC LIMIT 300`),
  cancel: db.prepare(`UPDATE bookings SET status = 'cancelled', cancelled_at = ? WHERE ref = ? AND status = 'confirmed'`),
};

/* ---------- Dates and availability ---------- */
const pad = (n) => String(n).padStart(2, '0');
const nowFmt = new Intl.DateTimeFormat('en-CA', {
  timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

// The current date and time on the clinic's clock.
function clinicNow() {
  const p = Object.fromEntries(nowFmt.formatToParts(new Date()).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, mins: Number(p.hour) * 60 + Number(p.minute) };
}

function isValidDate(s) {
  if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const d = new Date(`${s}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s;
}

const weekday = (date) => new Date(`${date}T00:00:00Z`).getUTCDay();

function lastBookableDate(today) {
  const [y, m] = today.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1 + CONFIG.monthsAhead + 1, 0)).toISOString().slice(0, 10);
}

// Every start time the service could begin on a date, each marked free or not.
// One appointment at a time: the clinic is treated as a single diary.
function slotsFor(date, service, booked, now) {
  const hours = CONFIG.hours[weekday(date)];
  if (!hours || date < now.date || date > lastBookableDate(now.date)) return [];
  const earliest = date === now.date ? now.mins + CONFIG.minNoticeMinutes : -1;
  const out = [];
  for (let start = hours.open; start + service.mins <= hours.close; start += CONFIG.slotMinutes) {
    const end = start + service.mins;
    const clash = booked.some((b) => start < b.time + b.mins && b.time < end);
    out.push({ start, free: !clash && start >= earliest });
  }
  return out;
}

function monthAvailability(month, service) {
  const now = clinicNow();
  const [y, m] = month.split('-').map(Number);
  const daysInMonth = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const first = `${month}-01`;
  const last = `${month}-${pad(daysInMonth)}`;
  const byDate = new Map();
  for (const b of q.rangeBookings.all(first, last)) {
    if (!byDate.has(b.date)) byDate.set(b.date, []);
    byDate.get(b.date).push(b);
  }
  const days = {};
  for (let d = 1; d <= daysInMonth; d++) {
    const date = `${month}-${pad(d)}`;
    const slots = slotsFor(date, service, byDate.get(date) || [], now);
    if (slots.length) days[date] = slots;
  }
  return days;
}

/* ---------- Bookings ---------- */
class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const REF_CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; // no 0/O or 1/I
function newRef() {
  for (;;) {
    let ref = 'HS-';
    for (let i = 0; i < 6; i++) ref += REF_CHARS[crypto.randomInt(REF_CHARS.length)];
    if (!q.refExists.get(ref)) return ref;
  }
}

function cleanText(v, max) {
  return typeof v === 'string' ? v.replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, '').trim().slice(0, max) : '';
}

function createBooking(body) {
  const service = SERVICES.get(body.serviceId);
  if (!service) throw new HttpError(400, 'Please choose a treatment.');
  if (!isValidDate(body.date) || !Number.isInteger(body.time)) throw new HttpError(400, 'Please choose a date and time.');

  const name = cleanText(body.name, 100);
  const email = cleanText(body.email, 200);
  const phone = cleanText(body.phone, 30);
  const notes = cleanText(body.notes, 1000);
  if (name.length < 2) throw new HttpError(400, 'Please enter your full name.');
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) throw new HttpError(400, 'Please enter a valid email address.');
  const digits = phone.replace(/\D/g, '').length;
  if (digits < 9 || digits > 15) throw new HttpError(400, 'Please enter a valid mobile number.');

  // Check and insert inside one write transaction so two people cannot take the same time.
  db.exec('BEGIN IMMEDIATE');
  try {
    const slot = slotsFor(body.date, service, q.dayBookings.all(body.date), clinicNow()).find((s) => s.start === body.time);
    if (!slot) throw new HttpError(400, 'That time is not available for this treatment.');
    if (!slot.free) throw new HttpError(409, 'Sorry, that time has just been taken. Please pick another.');
    const ref = newRef();
    q.insert.run(ref, service.id, service.name, service.mins, service.price, body.date, body.time,
      name, email, phone, notes, body.firstVisit === true ? 1 : 0, new Date().toISOString());
    db.exec('COMMIT');
    return { ref, serviceName: service.name, mins: service.mins, price: service.price, date: body.date, time: body.time, name };
  } catch (err) {
    db.exec('ROLLBACK');
    throw err;
  }
}

/* ---------- Admin sign-in ---------- */
function loadAdminPassword() {
  if (process.env.ADMIN_PASSWORD) return process.env.ADMIN_PASSWORD;
  const file = path.join(DATA_DIR, 'admin-password.txt');
  try {
    const saved = fs.readFileSync(file, 'utf8').trim();
    if (saved) return saved;
  } catch { /* first run */ }
  const generated = crypto.randomBytes(15).toString('base64url');
  fs.writeFileSync(file, generated + '\n', { mode: 0o600 });
  return generated;
}

const ADMIN_PASSWORD = loadAdminPassword();
const SESSION_MS = 12 * 60 * 60 * 1000;
const sessions = new Map(); // token → expiry

function passwordMatches(given) {
  const a = crypto.createHash('sha256').update(String(given)).digest();
  const b = crypto.createHash('sha256').update(ADMIN_PASSWORD).digest();
  return crypto.timingSafeEqual(a, b);
}

function sessionToken(req) {
  const m = /(?:^|;\s*)ya_admin=([A-Za-z0-9_-]+)/.exec(req.headers.cookie || '');
  return m ? m[1] : null;
}

function isAdmin(req) {
  const token = sessionToken(req);
  const expiry = token && sessions.get(token);
  if (!expiry) return false;
  if (expiry < Date.now()) {
    sessions.delete(token);
    return false;
  }
  return true;
}

const cookie = (value, maxAge) =>
  `ya_admin=${value}; HttpOnly; SameSite=Strict; Path=/; Max-Age=${maxAge}${process.env.COOKIE_SECURE ? '; Secure' : ''}`;

/* ---------- Rate limiting (in memory, per address) ---------- */
// Behind a reverse proxy every request arrives from the proxy's address; read its forwarded header here when hosting.
const buckets = new Map();
function limited(req, name, max, windowMs) {
  const key = `${name}|${req.socket.remoteAddress}`;
  const now = Date.now();
  let b = buckets.get(key);
  if (!b || b.reset < now) {
    b = { count: 0, reset: now + windowMs };
    buckets.set(key, b);
  }
  b.count += 1;
  return b.count > max;
}
setInterval(() => {
  const now = Date.now();
  for (const [k, b] of buckets) if (b.reset < now) buckets.delete(k);
  for (const [t, exp] of sessions) if (exp < now) sessions.delete(t);
}, 10 * 60 * 1000).unref();

/* ---------- HTTP plumbing ---------- */
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'same-origin',
  'Content-Security-Policy':
    "default-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
};

function send(res, status, body, headers = {}) {
  res.writeHead(status, { ...SECURITY_HEADERS, ...headers });
  res.end(body);
}

function json(res, status, data, headers = {}) {
  send(res, status, JSON.stringify(data), { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers });
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    if (!/^application\/json\b/i.test(req.headers['content-type'] || '')) {
      return reject(new HttpError(415, 'Send JSON.'));
    }
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > 10_000) {
        reject(new HttpError(413, 'Request too large.'));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      try {
        const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        if (!body || typeof body !== 'object' || Array.isArray(body)) throw new Error('not an object');
        resolve(body);
      } catch {
        reject(new HttpError(400, 'Invalid request.'));
      }
    });
    req.on('error', reject);
  });
}

function serveStatic(req, res, pathname) {
  if (pathname === '/') pathname = '/index.html';
  if (pathname === '/admin') pathname = '/admin.html';
  let file;
  try {
    file = path.join(PUBLIC_DIR, decodeURIComponent(pathname));
  } catch {
    return send(res, 400, 'Bad request');
  }
  if (file.includes('\0') || !file.startsWith(PUBLIC_DIR + path.sep)) return send(res, 404, 'Not found');
  fs.readFile(file, (err, data) => {
    if (err) return send(res, 404, 'Not found', { 'Content-Type': 'text/plain; charset=utf-8' });
    send(res, 200, req.method === 'HEAD' ? '' : data, {
      'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream',
      'Cache-Control': 'no-cache',
    });
  });
}

const adminRow = (b) => ({
  ref: b.ref, serviceName: b.service_name, mins: b.mins, price: b.price, date: b.date, time: b.time,
  name: b.name, email: b.email, phone: b.phone, notes: b.notes, firstVisit: !!b.first_visit,
  status: b.status, createdAt: b.created_at,
});

/* ---------- Routes ---------- */
async function handleApi(req, res, url) {
  const { pathname, searchParams } = url;
  const route = `${req.method} ${pathname}`;

  if (route === 'GET /api/config') {
    const { timezone, ...publicConfig } = CONFIG;
    return json(res, 200, { ...publicConfig, today: clinicNow().date });
  }

  if (route === 'GET /api/availability') {
    const service = SERVICES.get(searchParams.get('service'));
    const month = searchParams.get('month') || '';
    if (!service) throw new HttpError(400, 'Unknown treatment.');
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) throw new HttpError(400, 'Invalid month.');
    return json(res, 200, { month, days: monthAvailability(month, service) });
  }

  if (route === 'POST /api/bookings') {
    if (limited(req, 'book', BOOKINGS_PER_HOUR, 60 * 60 * 1000)) throw new HttpError(429, 'Too many bookings from this connection. Please try again later or call us.');
    const booking = createBooking(await readJson(req));
    return json(res, 201, booking);
  }

  if (route === 'POST /api/admin/login') {
    if (limited(req, 'login', 8, 15 * 60 * 1000)) throw new HttpError(429, 'Too many attempts. Try again in 15 minutes.');
    const body = await readJson(req);
    if (typeof body.password !== 'string' || !passwordMatches(body.password)) throw new HttpError(401, 'Wrong password.');
    const token = crypto.randomBytes(32).toString('base64url');
    sessions.set(token, Date.now() + SESSION_MS);
    return json(res, 200, { ok: true }, { 'Set-Cookie': cookie(token, SESSION_MS / 1000) });
  }

  if (pathname.startsWith('/api/admin/')) {
    if (route === 'GET /api/admin/me') return json(res, 200, { signedIn: isAdmin(req) });
    if (!isAdmin(req)) throw new HttpError(401, 'Please sign in.');

    if (route === 'POST /api/admin/logout') {
      sessions.delete(sessionToken(req));
      return json(res, 200, { ok: true }, { 'Set-Cookie': cookie('', 0) });
    }

    if (route === 'GET /api/admin/bookings') {
      const view = searchParams.get('view') || 'upcoming';
      const today = clinicNow().date;
      const rows = view === 'past' ? q.past.all(today) : view === 'cancelled' ? q.cancelled.all() : q.upcoming.all(today);
      return json(res, 200, { view, today, currency: CONFIG.currency, bookings: rows.map(adminRow) });
    }

    const cancel = /^\/api\/admin\/bookings\/(HS-[A-Z0-9]{6})\/cancel$/.exec(pathname);
    if (req.method === 'POST' && cancel) {
      const result = q.cancel.run(new Date().toISOString(), cancel[1]);
      if (!result.changes) throw new HttpError(404, 'Booking not found or already cancelled.');
      return json(res, 200, { ok: true });
    }
  }

  throw new HttpError(404, 'Not found.');
}

const server = http.createServer((req, res) => {
  let url;
  try {
    url = new URL(req.url, 'http://localhost');
  } catch {
    return send(res, 400, 'Bad request');
  }
  if (url.pathname.startsWith('/api/')) {
    handleApi(req, res, url).catch((err) => {
      if (res.headersSent) return res.end();
      if (err instanceof HttpError) return json(res, err.status, { error: err.message });
      console.error(err);
      json(res, 500, { error: 'Something went wrong on our side. Please try again.' });
    });
    return;
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, 'Method not allowed');
  serveStatic(req, res, url.pathname);
});

server.listen(PORT, HOST, () => {
  console.log(`${CONFIG.name} running at http://${HOST === '127.0.0.1' ? 'localhost' : HOST}:${PORT}  (clinic timezone: ${TZ})`);
  console.log(`Diary: http://localhost:${PORT}/admin` + (process.env.ADMIN_PASSWORD ? '' : `  (password is in ${path.join(DATA_DIR, 'admin-password.txt')})`));
});

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => {
    server.close(() => {
      db.close();
      process.exit(0);
    });
  });
}
