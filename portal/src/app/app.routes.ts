import { Routes } from '@angular/router';

import { routefields } from './app.enums';

let azura: string = 'AZURA ' + routefields.portal + ' - ';

/**
 * Route table (prompt 03, sections C & D).
 *
 * - All screen components are lazy-loaded standalone components (`loadComponent`).
 * - Paths use the normalized trailing-slash convention documented in `core/url.ts`:
 *   external URLs keep their trailing slash (`/portal/<locale>/<page>/`) via
 *   `TrailingSlashPathLocationStrategy`; the legacy internal `.`-marker patch was
 *   removed because it is incompatible with the Angular 22 prerenderer and caused
 *   the "wrong component for non-root URLs" bug (prompts 01/02 hand-off #1).
 * - Literal paths are declared BEFORE the `:id/:token` reset route so a literal
 *   path can never be captured by the parameter route.
 * - The wildcard `**` error route stays last.
 */
export const routes: Routes = [
    { path: '', pathMatch: 'full', loadComponent: () => import('./login/login.component').then(m => m.LoginComponent), title: azura + routefields.login },
    { path: 'login', pathMatch: 'full', loadComponent: () => import('./login/login.component').then(m => m.LoginComponent), title: azura + routefields.login },
    { path: 'sign-up', pathMatch: 'full', loadComponent: () => import('./register/register.component').then(m => m.RegisterComponent), title: azura + routefields.signup },
    { path: 'reset-request', pathMatch: 'full', loadComponent: () => import('./reset-request/reset-request.component').then(m => m.ResetRequestComponent), title: azura + routefields.passw_reset_request },
    // Reset via emailed link: /portal/<locale>/<id>/<token>/ — declared after the
    // literal routes so it only matches genuine credential paths.
    { path: ':id/:token', pathMatch: 'full', loadComponent: () => import('./reset/reset.component').then(m => m.ResetComponent), title: azura + routefields.passw_reset },
    { path: '**', loadComponent: () => import('./error/error.component').then(m => m.ErrorComponent), title: azura + routefields.error },
];