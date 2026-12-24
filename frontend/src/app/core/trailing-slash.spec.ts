import { Location } from '@angular/common';
import { azuraStripTrailingSlash, installTrailingSlashPatch } from './trailing-slash';

/**
 * Verbatim copy of @angular/common v22's first-party `stripTrailingSlash`
 * (node_modules/@angular/common/fesm2022/_location-chunk.mjs). Used as the
 * `original` stand-in so the pure function can be tested without touching
 * the framework static.
 */
function angularOriginal(url: string): string {
  const pathEndIdx = url.search(/#|\?|$/);
  return url[pathEndIdx - 1] === '/' ? url.slice(0, pathEndIdx - 1) + url.slice(pathEndIdx) : url;
}

describe('trailing-slash patch (prompt 04, cluster H)', () => {
  describe('azuraStripTrailingSlash (pure behaviour, pinned)', () => {
    // Inputs and expected outputs are the recorded current behaviour of the
    // former app.config.ts monkey-patch. Prompt 04 forbids URL/behaviour
    // changes, so these assertions pin the quirks too — if you change them,
    // the public URLs change.
    const cases: Array<[string, string]> = [
      // The four cases required by prompt 04:
      ['/schedules/schedule/', '/schedules/schedule/.'],
      ['/schedules/schedule/.', '/schedules/schedule/./.'],   // quirk: not idempotent
      ['/schedules/schedule/?page=2', '/schedules/schedule/.?page=2/'], // quirk: query gets trailing '/'
      ['/', ''],                                               // same as the first-party behaviour
      // More trailing-slash shapes:
      ['/messages', '/messages/.'],
      ['/messages/.', '/messages/./.'],
      ['//double/', '//double/.'],
      // Query strings / hashes:
      ['/schedules/schedule/?page=2#frag', '/schedules/schedule/.?page=2#frag/'],
      ['/messages/.?a=b', '/messages/.?a=b/'],                // marker branch skips '?', fallback keeps it
      ['/x?a=b', '/x?a=b/'],                                  // fallback: path has no trailing slash
      ['/x/?a=b', '/x/.?a=b/'],                               // marker inserted before the query
      ['/#hash', '/#hash/.'],                                 // only '?' splits path/query here
    ];

    for (const [input, expected] of cases) {
      it(`maps ${JSON.stringify(input)} -> ${JSON.stringify(expected)}`, () => {
        expect(azuraStripTrailingSlash(input, angularOriginal)).toBe(expected);
      });
    }

    it('delegates to the first-party static in the fallback branch', () => {
      const spy = jasmine.createSpy('original').and.callFake(angularOriginal);
      // '/x?a=b' has no 'char/' path ending, so the fallback runs — and it
      // receives the slash-forced URL, which is why queries gain a trailing '/'.
      expect(azuraStripTrailingSlash('/x?a=b', spy)).toBe('/x?a=b/');
      expect(spy).toHaveBeenCalledTimes(1);
      expect(spy).toHaveBeenCalledWith('/x?a=b/');
    });
  });

  describe('installTrailingSlashPatch (framework static)', () => {
    afterEach(() => {
      // Ensure no test leaks the patched static into other spec files.
      installTrailingSlashPatchRestore?.();
    });

    let installTrailingSlashPatchRestore: (() => void) | null = null;

    it('installs the patch on Location.stripTrailingSlash and can restore it', () => {
      const before = Location.stripTrailingSlash;
      const restore = installTrailingSlashPatch();
      installTrailingSlashPatchRestore = restore;

      expect((Location.stripTrailingSlash as unknown as Record<string, unknown>)['__azuraTrailingSlashPatch']).toBeTrue();
      expect(Location.stripTrailingSlash('/messages/')).toBe('/messages/.');

      restore();
      installTrailingSlashPatchRestore = null;
      expect(Location.stripTrailingSlash).toBe(before);
    });

    it('is idempotent — a second install does not double-wrap', () => {
      const restore = installTrailingSlashPatch();
      installTrailingSlashPatchRestore = restore;
      const installed = Location.stripTrailingSlash;

      const restore2 = installTrailingSlashPatch();
      expect(Location.stripTrailingSlash).toBe(installed);
      // The second restore is a deliberate no-op; the first undoes the install.
      restore2();
      expect(Location.stripTrailingSlash).toBe(installed);
    });

    it('installed static matches the pure function for every pinned case', () => {
      const restore = installTrailingSlashPatch();
      installTrailingSlashPatchRestore = restore;

      for (const [input, expected] of [
        ['/schedules/schedule/', '/schedules/schedule/.'],
        ['/schedules/schedule/?page=2', '/schedules/schedule/.?page=2/'],
        ['/', ''],
      ] as Array<[string, string]>) {
        expect(Location.stripTrailingSlash(input)).toBe(expected);
      }
    });
  });
});