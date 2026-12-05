// Session and role gate for the studio route.
//
// The studio is a top-level route, so it must prove the same thing the
// dashboard proves before rendering: a stored token, and a role allowed to see
// the Intelligence module. The API remains the authority on data access; this
// only prevents a signed-out or unprivileged visitor from reaching the surface.

function storages() {
  const list = [];
  try {
    list.push(window.sessionStorage);
  } catch {
    // Storage blocked.
  }
  try {
    list.push(window.localStorage);
  } catch {
    // Storage blocked.
  }
  return list;
}

export function readSession() {
  for (const storage of storages()) {
    try {
      const raw = storage.getItem('user');
      const token = storage.getItem('access_token');
      if (!raw || typeof token !== 'string' || !token.trim()) continue;
      const user = JSON.parse(raw);
      if (user && typeof user === 'object' && !Array.isArray(user)) return { user, token };
    } catch {
      // Ignore inaccessible or malformed storage.
    }
  }
  return null;
}

export function canUseStudio(user) {
  const role = String(user?.role || '').toUpperCase();
  if (user?.is_global_admin === true) return true;
  if (['OWNER', 'المالك', 'MANAGER', 'SUPERVISOR', 'ADMIN', 'مشرف'].includes(role)) return true;
  return false;
}
