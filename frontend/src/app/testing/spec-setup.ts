import { RouterTestingModule } from '@angular/router/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { TestBed } from '@angular/core/testing';

/**
 * Shared spec infrastructure (prompt 03).
 *
 * Every TestBed run starts from a fresh root injector, so the startup
 * registrations the running app performs are missing from standalone
 * component specs:
 *
 * - `app.config.ts` calls `provideRouter(...)` and `provideHttpClient(...)`;
 *   routed components read `route.snapshot.paramMap` and templates use
 *   `routerLink`, which both need the router DI surface.
 * - `AppComponent`'s constructor registers the full solid icon pack
 *   (`library.addIconPacks(fas)`), which every `<fa-icon icon="...">`
 *   template resolves against.
 *
 * `SPEC_IMPORTS` restores the DI surface; `registerSolidIconPacks()`
 * restores the icon pack. Call both in `beforeEach`, after
 * `configureTestingModule` and before `createComponent`.
 */
export const SPEC_IMPORTS = [RouterTestingModule, HttpClientTestingModule];

export function registerSolidIconPacks(): void {
  TestBed.inject(FaIconLibrary).addIconPacks(fas);
}