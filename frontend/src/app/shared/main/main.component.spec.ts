import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { MainComponent } from './main.component';
import { NAV_SECTIONS } from '../../core/nav.service';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

/**
 * Prompt 09 C.4 — representative dashboard (was a "should create" stub).
 *
 * The dashboard issues no HTTP; it renders the shell chrome, the quick-jump
 * forms and one tile card per nav section — the same prompt-04 model the
 * sidebar uses. This spec pins the tile-card derivation and the search/goto
 * navigation guards.
 */
describe('MainComponent (smoke — prompt 09)', () => {
  let component: MainComponent;
  let fixture: ComponentFixture<MainComponent>;
  let router: Router;
  let navigateSpy: jasmine.Spy;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MainComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    router = TestBed.inject(Router);
    navigateSpy = spyOn(router, 'navigate');

    fixture = TestBed.createComponent(MainComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should be created', () => {
    expect(component).toBeTruthy();
  });

  it('renders the shell chrome plus the quick-jump card', () => {
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('.page-shell')).toBeTruthy();
    expect(el.querySelector('.main-jump-title')).toBeTruthy();
    expect(el.querySelector('.main-jump-forms')).toBeTruthy();
  });

  it('renders one tile card per nav section plus the messages card', () => {
    const el: HTMLElement = fixture.nativeElement;
    const cards = el.querySelectorAll('.main-groups .az-card');
    // Five sections + one messages entry ('other' bucket).
    expect(cards.length).toBe(NAV_SECTIONS.length + 1);
    const tiles = el.querySelectorAll('.main-tile');
    const expectedTiles =
      NAV_SECTIONS.reduce((total, section) => total + section.items.length, 0) + 1;
    expect(tiles.length).toBe(expectedTiles);
    // Section labels come from the shared nav model (i18n $localize strings).
    expect(el.textContent).toContain(NAV_SECTIONS[0].label);
  });

  it('searches to the sheet list on a valid query and blocks an empty one', () => {
    component.searchForm!.get('search')!.setValue('my sheet');
    component.searchFormSubmit();
    expect(navigateSpy).toHaveBeenCalledWith(['/experiments/sheets/my sheet/.']);

    navigateSpy.calls.reset();
    component.searchForm!.get('search')!.setValue('');
    component.searchFormSubmit();
    expect(navigateSpy).not.toHaveBeenCalled();
    // markAllAsTouched surfaces the inline notice instead of navigating.
    expect(component.search!.touched).toBeTrue();
  });

  it('goto jumps to a numeric code and rejects non-numeric input', () => {
    component.gotoForm!.get('code')!.setValue('42');
    component.gotoFormSubmit();
    expect(navigateSpy).toHaveBeenCalledWith(['/experiments/sheet/42/.']);

    navigateSpy.calls.reset();
    component.gotoForm!.get('code')!.setValue('12ab');
    component.gotoFormSubmit();
    expect(navigateSpy).not.toHaveBeenCalled();
  });
});
