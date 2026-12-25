import { LanguageService } from './language.service';

/** Minimal `Document` stand-in carrying a URL, as prompt 03 B6 prescribes. */
function fakeDoc(url: string): Document {
  const parsed = new URL(url, 'http://localhost');
  return { location: parsed } as unknown as Document;
}

/**
 * A service bound to the given URL. Direct construction keeps the spec free
 * of TestBed (the service only needs the injected `Document`), so a single
 * test can build several URL-bound instances.
 */
function serviceAt(url: string): LanguageService {
  return new LanguageService(fakeDoc(url));
}

describe('LanguageService', () => {
  it('exposes the deployed locale codes (source + angular.json i18n targets)', () => {
    expect(serviceAt('http://localhost/').codes).toEqual(['en', 'nl', 'de', 'fr', 'it', 'es', 'pt']);
  });

  it('derives the current locale from the URL prefix', () => {
    expect(serviceAt('http://localhost/nl/experiments/sheets/.').currentLocale()).toBe('nl');
    expect(serviceAt('http://localhost/de/experiments/sheets/.').currentLocale()).toBe('de');
    expect(serviceAt('http://localhost/experiments/sheets/.').currentLocale()).toBe('en');
    expect(serviceAt('http://localhost/').currentLocale()).toBe('en');
  });

  it('treats an unknown first segment as the source locale', () => {
    expect(serviceAt('http://localhost/xyz/foo/.').currentLocale()).toBe('en');
  });

  // Note: the WHATWG URL parser (the browser address bar, SSR request URLs,
  // `new URL`) normalises away the trailing `/.` segment before the service
  // ever sees it — the same normalisation that forces the dot-less mirror
  // routes in `app.routes.ts`. The expectations below are the normalised
  // pathnames; query and fragment are preserved verbatim.

  it('switchUrl preserves the deep route path for the target prefix', () => {
    expect(serviceAt('http://localhost/experiments/sheets/.').switchUrl('nl')).toBe('/nl/experiments/sheets');
  });

  it('switchUrl replaces an existing locale prefix instead of double-prefixing', () => {
    expect(serviceAt('http://localhost/nl/experiments/sheet/123/.').switchUrl('de')).toBe('/de/experiments/sheet/123');
  });

  it('switchUrl keeps query and fragment', () => {
    expect(serviceAt('http://localhost/experiments/sheets/.?page=2#results').switchUrl('fr')).toBe('/fr/experiments/sheets?page=2#results');
  });

  it('switchUrl maps the source locale back to the unprefixed path', () => {
    expect(serviceAt('http://localhost/nl/experiments/sheets/.').switchUrl('en')).toBe('/experiments/sheets');
  });

  it('switchUrl handles the root URL for prefixed and unprefixed locales', () => {
    expect(serviceAt('http://localhost/').switchUrl('pt')).toBe('/pt');
    expect(serviceAt('http://localhost/nl/').switchUrl('en')).toBe('/');
    expect(serviceAt('http://localhost/de/').switchUrl('es')).toBe('/es');
  });

  it('switchUrl falls back to the source locale for unknown codes', () => {
    expect(serviceAt('http://localhost/experiments/sheets/.').switchUrl('xx')).toBe('/experiments/sheets');
  });
});