// Talking to the engine: JSON requests and the live event stream.

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

export async function api(path, { method = 'GET', body } = {}) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch('/api' + path, opts);
  } catch {
    throw new ApiError('The engine isn’t responding. Start the app again from its desktop shortcut.', 0);
  }
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (res.status === 401 && data && data.error === 'login') toLogin();
  if (!res.ok) throw new ApiError((data && data.error) || `Request failed (${res.status})`, res.status);
  return data;
}

/** Server log-in (PLAN §18): when the session has ended, go to the log-in page. */
function toLogin() {
  if (location.pathname !== '/login') location.replace('/login');
}

/** Opens /api/events and calls handlers[eventName](data). EventSource reconnects by itself. */
export function connectEvents(handlers) {
  const es = new EventSource('/api/events');
  for (const [name, fn] of Object.entries(handlers)) {
    if (name.startsWith('_')) continue;
    es.addEventListener(name, (e) => {
      try { fn(JSON.parse(e.data)); } catch (err) { console.error('event', name, err); }
    });
  }
  es.onopen = () => handlers._open && handlers._open();
  es.onerror = () => {
    // The stream can't show why it failed; ask, so an ended session leads to the log-in page.
    fetch('/api/me').then(async (r) => {
      if (r.status === 401 && ((await r.json().catch(() => null)) || {}).error === 'login') toLogin();
    }).catch(() => {});
    if (handlers._error) handlers._error();
  };
  return () => es.close();
}
