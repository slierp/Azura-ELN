import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { TopbarComponent } from './topbar.component';

describe('TopbarComponent', () => {
  let component: TopbarComponent;
  let fixture: ComponentFixture<TopbarComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [TopbarComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(TopbarComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('renders the home breadcrumb as current on the root URL', () => {
    const crumbs = component.crumbs();
    expect(crumbs.length).toBe(1);
    expect(crumbs[0].current).toBeTrue();

    const current = fixture.nativeElement.querySelector('.breadcrumb-current');
    expect(current).toBeTruthy();
    expect(current.getAttribute('aria-current')).toBe('page');
  });

  it('emits menuRequested when the hamburger is pressed and mirrors drawerOpen', () => {
    let emitted = 0;
    component.menuRequested.subscribe(() => emitted++);

    fixture.nativeElement.querySelector('.topbar-hamburger').click();
    expect(emitted).toBe(1);

    fixture.componentRef.setInput('drawerOpen', true);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.topbar-hamburger').getAttribute('aria-expanded')).toBe('true');
  });

  it('emits logoutClicked from the logout button', () => {
    let emitted = 0;
    component.logoutClicked.subscribe(() => emitted++);

    fixture.nativeElement.querySelector('.topbar-logout').click();
    expect(emitted).toBe(1);
  });

  it('toggles the language menu with one entry per deployed locale', () => {
    fixture.nativeElement.querySelector('.topbar-lang .topbar-icon-button').click();
    fixture.detectChanges();

    expect(component.languageMenuOpen()).toBeTrue();
    expect(fixture.nativeElement.querySelectorAll('.topbar-menu-item').length).toBe(7);
  });
});