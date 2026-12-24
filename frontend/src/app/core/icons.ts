import { APP_INITIALIZER, EnvironmentProviders, makeEnvironmentProviders } from '@angular/core';
import { FaIconLibrary } from '@fortawesome/angular-fontawesome';

/**
 * Single registration point for icon packs (prompt 04, cluster A, option A1).
 *
 * Previously every component injected `FaIconLibrary` and called
 * `addIconPacks(fas)` itself, pulling the ~1 MB solid pack into every eager
 * bundle and relying on each screen to remember to register.
 *
 * `provideIcons()` registers the pack exactly once, via an APP_INITIALIZER
 * that lazy-imports the pack:
 * - the pack is a separate async chunk, so it no longer inflates the initial
 *   bundles (a follow-up win for the prompt 08 budget work);
 * - the initializer completes before the app bootstraps on both browser and
 *   server (SSR/prerender), so `fa-icon` never renders against an empty
 *   registry. That matters because angular-fontawesome 5.x *throws*
 *   (`faWarnIfIconDefinitionMissing`) instead of rendering nothing when an
 *   icon definition is absent.
 */
export function provideIcons(): EnvironmentProviders {
  return makeEnvironmentProviders([
    {
      provide: APP_INITIALIZER,
      multi: true,
      useFactory: (library: FaIconLibrary) => () => registerSolidIconPack(library),
      deps: [FaIconLibrary],
    },
  ]);
}

/**
 * Registers the Font Awesome solid pack on the given library.
 *
 * The pack is imported lazily so that production bundles keep it out of the
 * initial chunk. Tests `await` this through the app testing helper, which keeps
 * the synchronous `addIconPacks` call in exactly one file (this registry).
 */
export async function registerSolidIconPack(library: FaIconLibrary): Promise<void> {
  const { fas } = await import('@fortawesome/free-solid-svg-icons');
  library.addIconPacks(fas);
}