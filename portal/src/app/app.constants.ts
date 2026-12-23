// Shared, non-localized constants (prompt 02). Do NOT $localize these:
// they are numeric/technical values, never user-facing strings.

/** Duration (ms) a transient "invalid input" failure notice is shown. */
export const FAIL_NOTICE_MS = 5000;
/** Duration (ms) a server-error failure notice is shown. */
export const FAIL_NOTICE_LONG_MS = 10000;
/** Duration (ms) before the "login successful" notice is shown after a redirect. */
export const SUCCESS_NOTICE_MS = 1000;
/** Duration (ms) the "copied" confirmation is shown after copying the QR secret. */
export const COPY_CONFIRM_MS = 3000;

/** Auto-login countdown: interval between ticks (ms). */
export const AUTO_LOGIN_TICK_MS = 100;
/** Auto-login countdown: counter increment per tick. */
export const AUTO_LOGIN_TICK_STEP = 0.1;
/** Auto-login countdown: counter value at which auto-login is submitted. */
export const AUTO_LOGIN_COUNTDOWN_MAX = 9.9;