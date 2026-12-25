import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NavStateService } from '../../core/nav-state.service';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { SideNavComponent } from './side-nav.component';

describe('SideNavComponent', () => {
  let component: SideNavComponent;
  let fixture: ComponentFixture<SideNavComponent>;

  beforeEach(async () => {
    // NavStateService reads `nav_state` from localStorage on construction;
    // keep the shell state deterministic across specs.
    localStorage.removeItem(NavStateService.STORAGE_KEY);

    await TestBed.configureTestingModule({
      imports: [SideNavComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(SideNavComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('renders exactly one labelled <nav> with the five sections and the messages entry', () => {
    const navs = fixture.nativeElement.querySelectorAll('nav');
    expect(navs.length).toBe(1);
    expect(navs[0].getAttribute('aria-label')).toBeTruthy();
    expect(fixture.nativeElement.querySelectorAll('.side-nav-section').length).toBe(5);
    expect(fixture.nativeElement.querySelectorAll('.side-nav-messages').length).toBe(1);
  });

  it('toggles the icon rail through NavStateService', () => {
    const navState = TestBed.inject(NavStateService);
    expect(navState.railCollapsed()).toBeFalse();

    fixture.nativeElement.querySelector('.side-nav-rail-toggle').click();
    fixture.detectChanges();

    expect(navState.railCollapsed()).toBeTrue();
    expect(fixture.nativeElement.querySelector('nav').classList.contains('side-nav--rail')).toBeTrue();
    // Rail mode swaps the section headings for icon buttons.
    expect(fixture.nativeElement.querySelectorAll('.side-nav-rail-button').length).toBe(5);
    expect(fixture.nativeElement.querySelectorAll('.side-nav-section').length).toBe(0);
  });

  it('collapses a section via its heading and reports aria-expanded', () => {
    const heading = fixture.nativeElement.querySelector('.side-nav-heading');
    heading.click();
    fixture.detectChanges();

    expect(heading.getAttribute('aria-expanded')).toBe('false');
    expect(fixture.nativeElement.querySelectorAll('.side-nav-items').length).toBe(4);
  });

  it('shows the unread counter on the messages entry and emits when opened', () => {
    fixture.componentRef.setInput('newMessage', true);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelectorAll('.msg-counter').length).toBe(1);

    let emitted = 0;
    component.newMessageClicked.subscribe(() => emitted++);
    fixture.nativeElement.querySelector('.side-nav-messages').click();
    expect(emitted).toBe(1);
  });
});