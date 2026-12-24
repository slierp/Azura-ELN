import { RouterTestingModule } from '@angular/router/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { TestBed } from '@angular/core/testing';
import { registerSolidIconPack } from '../core/icons';

/**
 * Shared spec infrastructure (prompt 03, extended by prompt 04).
 *
 * Every TestBed run starts from a fresh root injector, so the startup
 * registrations the running app performs are missing from standalone
 * component specs:
 *
 * - `app.config.ts` calls `provideRouter(...)` and `provideHttpClient(...)`;
 *   routed components read `route.snapshot.paramMap` and templates use
 *   `routerLink`, which both need the router DI surface.
 * - `app.config.ts` calls `provideIcons()`, whose APP_INITIALIZER lazily
 *   registers the solid icon pack that every `<fa-icon icon="...">` template
 *   resolves against. TestBed does not run APP_INITIALIZERs, and angular-
 *   fontawesome 5.x *throws* on a missing icon definition, so specs must
 *   register the pack themselves before the first render.
 *
 * `SPEC_IMPORTS` restores the DI surface; `registerSolidIconPacks()`
 * restores the icon pack through the same registry helper the app uses
 * (single source of truth for the pack). Both must be called in
 * `beforeEach`, after `configureTestingModule` and before `createComponent`;
 * since prompt 04 the pack import is lazy, so `await` the registration.
 */
export const SPEC_IMPORTS = [RouterTestingModule, HttpClientTestingModule];

export async function registerSolidIconPacks(): Promise<void> {
  await registerSolidIconPack(TestBed.inject(FaIconLibrary));
}