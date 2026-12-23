# Portal Rebuild — Prompt Series (Master Overview)

> Original request (kept verbatim in `00-portal.txt`):
> "Please make a series of prompts in the prompt folder to rebuild this Angular app
> called portal, which is a few years old. The plan should include: (1) use the
> nodeenv already created (node=26.13.1) in `.nenv`, activate with
> `source .nenv/bin/activate`; (2) optimize the code and fix any bugs; (3) make the
> app look modern; (4) create a design theme that can later also be copied and applied
> to another Angular app (the `frontend` app)."

This folder contains a **numbered, ordered series of prompts**. Execute them in order.
Each file is a self-contained brief you can hand to an AI coding agent (or work through
yourself). Do NOT skip ahead — each step depends on the previous one being green.

## App context (what `portal` is)
- Angular **18.2** standalone app with **SSR + prerender + service worker** (`ngsw-config.json`).
- Purpose: authentication / gateway for the **Azura ELN** product.
- Screens: `login` (with 2FA/OTP modal), `register` (with QR-code 2FA enrolment),
  `reset-request`, `reset`, and a generic `error` page.
- UI stack today: **Bulma 1.0** + **bulma-switch** + **Font Awesome 6** + **ng-qrcode**.
- Full **i18n** via `$localize` and `.xlf` files — 7 locales: en, nl, de, fr, it, es, pt.
- Served under `baseHref: "/portal/"`. Talks to a backend at `http://localhost:8000/api`
  (dev) or `${origin}/backend/api` (prod).
- Routes use a trailing-slash workaround: paths end in `/.` and
  `app.config.ts` monkey-patches `Location.stripTrailingSlash`. Understand this before
  touching routing or links.

## Global ground rules (apply to EVERY prompt)
1. **Node environment**: ALWAYS activate the project nodeenv before any npm/ng command:
   ```bash
   source .nenv/bin/activate   # node v26.13.1
   node --version              # must print v26.13.1
   ```
   Do not use the system node. Do not use nvm. If Angular/Node compatibility breaks,
   capture the exact error and escalate (see prompt 01).
2. **Validate as you go**: after each prompt run `source .nenv/bin/activate && npm run build`
   and, where relevant, `npm run test`. A prompt is only DONE when the build is green.
   Tests need a Chrome binary. `npm run test` goes through `scripts/run-tests.mjs`,
   which resolves Chrome automatically: it downloads the current stable Chrome for
   Testing into `~/.cache/puppeteer` on first use (override the location with
   `PORTAL_CHROME_DIR`; a pre-set `CHROME_BIN` is honoured and skips detection):
   ```bash
   npm run test -- --watch=false --browsers=ChromeHeadless
   ```
3. **Preserve i18n**: every new/changed user-facing string must keep using `$localize`
   (in `.ts` enums/templates) so `ng extract-i18n` keeps working. Do not hardcode English.
4. **Preserve the backend contract**: do not change API URLs, HTTP verbs, request/response
   shapes, or the trailing-slash routing convention unless a prompt explicitly says so.
5. **No placeholders / no TODOs**: implement fully. Keep imports and standalone `imports[]`
   arrays correct.
6. **Commit-sized steps**: each prompt should leave the repo in a working, deployable state.

## Response protocol (agent operating rules — mandatory)

This environment has a nested shell (a `.venv` Python venv is active before the project
`.nenv` Node venv is layered on top). Because of that nesting the VS Code terminal
integration cannot reliably detect command completion, so long or backgrounded commands
print *"Command completion could not be observed; the terminal has been left open"* and
can look like a stalled or finished turn when nothing was actually wrong with the command.
To keep the session moving, follow these rules on EVERY turn:

1. **Never end a turn with prose alone.** Every assistant turn must contain at least one
   tool call. Prose explaining the plan is fine, but it must be in the *same* message as
   the tool call it sets up. A turn may be text-only ONLY when the whole task is finished
   and you are delivering the final summary.
2. **Analysis → action in one message.** If you write an analysis or a decision, emit the
   corresponding tool call in that same response. Do not stop after the analysis.
3. **Foreground + poll, don't orphan.** Prefer running a long command in the foreground
   redirecting to a log (`cmd > /tmp/x.log 2>&1; echo EXIT=$?`) and reading the log, rather
   than backgrounding and leaving the terminal "open". If you must background, poll the log
   file to completion in a follow-up tool call — never assume success.
4. **One source of activation per command.** Start every shell command with
   `cd /home/ronald/git/Azura-ELN/portal && source .nenv/bin/activate && ...` so each is
   self-contained; do not rely on state from a previous command's shell.
5. **Verify before claiming.** State a step as done only after a tool call has shown the
   result (build exit code, log tail, `npm ls`, HTTP status, etc.).

## Order of work
| # | File | Goal |
|---|------|------|
| 01 | `01-environment-setup.md` | Activate `.nenv`, install deps, get a green build/run on Node 26 |
| 02 | `02-audit-and-bug-fixes.md` | Fix concrete bugs & low-risk optimizations found in audit |
| 03 | `03-architecture-refactor.md` | Shared components/services, lazy routes, lifecycle cleanup, a11y, SSR safety |
| 04 | `04-design-system-theme.md` | Build a token-based, portable theme in a reusable `themes/` folder |
| 05 | `05-modern-ui-implementation.md` | Restyle every screen using the new theme |
| 06 | `06-build-verify-optimize.md` | Budgets, service worker, SSR prerender, i18n extract, performance |
| 07 | `07-port-theme-to-frontend.md` | Instructions to copy the theme into the separate `frontend` app |

## Definition of Done (whole series)
- `source .nenv/bin/activate && npm run build` completes with no errors (SSR + prerender).
- `npm run test` passes.
- App renders modern, themed UI on all 5 screens at multiple breakpoints, in all 7 locales.
- No console errors; no memory leaks from un-cancelled timers.
- A self-contained theme package exists under `src/themes/` (tokens + base styles) that can
  be copied verbatim into another Angular app with a one-line styles import.
- `ng extract-i18n` still extracts cleanly.
