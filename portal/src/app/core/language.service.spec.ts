import { DOCUMENT } from '@angular/core';
import { LOCALE_ID } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { languages } from '../app.enums';
import { LanguageService } from './language.service';

describe('LanguageService', () => {
  let baseEl: HTMLBaseElement | null = null;

  /** Set the document `<base href>` the service derives the app root from. */
  function set_base_href(href: string): void {
    const doc = TestBed.inject(DOCUMENT);
    doc.querySelector('base')?.remove();
    baseEl = doc.createElement('base');
    baseEl.setAttribute('href', href);
    doc.head.appendChild(baseEl);
  }

  function configure(locale: string): void {
    TestBed.configureTestingModule({
      providers: [{ provide: LOCALE_ID, useValue: locale }],
    });
  }

  afterEach(() => {
    baseEl?.remove();
    baseEl = null;
  });

  it('should be created', () => {
    configure('en');
    expect(TestBed.inject(LanguageService)).toBeTruthy();
  });

  it('should expose every locale of the languages enum, flagging the current one', () => {
    configure('de');
    const links = TestBed.inject(LanguageService).language_links();

    expect(links.map((l) => l.code)).toEqual(Object.keys(languages));
    expect(links.map((l) => l.name)).toEqual(Object.values(languages));
    expect(links.filter((l) => l.is_current).map((l) => l.code)).toEqual(['de']);
  });

  it('should build switch URLs from a locale-prefixed base href', () => {
    configure('en');
    set_base_href('/portal/en/');
    const service = TestBed.inject(LanguageService);

    expect(service.switch_url('nl')).toEqual('/portal/nl/');
    expect(service.switch_url('en')).toEqual('/portal/en/');
  });

  it('should keep the deployment root when the base href has no locale segment', () => {
    configure('en');
    set_base_href('/portal/');
    expect(TestBed.inject(LanguageService).switch_url('de')).toEqual('/portal/de/');
  });

  it('should fall back to the origin root when there is no base href', () => {
    configure('fr');
    expect(TestBed.inject(LanguageService).switch_url('fr')).toEqual('/fr/');
  });
});
