export const environmentCore = {
    VERSION: '1.34',
    STATIC: false,    
    locales: ['en-GB', 'en-US'],
    globe_areas: ['Africa', 'America', 'Antarctica', 'Asia', 'Atlantic', 'Australia', 'Europe', 'Indian', 'Pacific'],
    // B12 (UX only — NOT a security boundary): these cookie values drive which
    // controls are enabled/disabled client-side. Anyone can set the cookie, so
    // the UI gating must never be treated as protection. The backend is the
    // only real gate: privileged endpoints verify the server-signed JWT claims
    // `stf`/`spr` (set from user.is_staff / user.is_superuser at login) via
    // check_authentication_staff / check_authentication_superuser in
    // ../backend/shared/views.py. Do not weaken the UI gating.
    COOKIE: 'cookie-QcGC5MwIXHy9x4V',
    COOKIE_VALUE: 'RgcZHHLmtHvgPX6',
    COOKIE_VALUE_STAFF: 'Bfi0yf55aVY7KDg',
    COOKIE_VALUE_ADMIN: 'zGGBLDiKyy0bKce',
};