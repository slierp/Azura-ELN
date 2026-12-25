import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { MobileNavDrawerComponent } from './mobile-nav-drawer.component';

describe('MobileNavDrawerComponent', () => {
  let component: MobileNavDrawerComponent;
  let fixture: ComponentFixture<MobileNavDrawerComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MobileNavDrawerComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(MobileNavDrawerComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('renders nothing while closed (desktop DOM keeps exactly one <nav>)', () => {
    expect(fixture.nativeElement.querySelector('.drawer-panel')).toBeNull();
    expect(fixture.nativeElement.querySelector('.drawer-backdrop')).toBeNull();
  });

  it('renders the modal dialog with the same nav tree when open', () => {
    fixture.componentRef.setInput('open', true);
    fixture.detectChanges();

    const panel = fixture.nativeElement.querySelector('.drawer-panel');
    expect(panel).toBeTruthy();
    expect(panel.getAttribute('role')).toBe('dialog');
    expect(panel.getAttribute('aria-modal')).toBe('true');
    expect(panel.getAttribute('id')).toBe('mobile-nav-drawer');
    expect(fixture.nativeElement.querySelectorAll('.drawer-section').length).toBe(5);
    expect(fixture.nativeElement.querySelectorAll('.drawer-messages').length).toBe(1);
  });

  it('closes on Escape and on backdrop click', () => {
    fixture.componentRef.setInput('open', true);
    fixture.detectChanges();

    let closed = 0;
    component.closed.subscribe(() => closed++);

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(closed).toBe(1);

    fixture.nativeElement.querySelector('.drawer-backdrop').click();
    expect(closed).toBe(2);
  });

  it('locks body scroll while open and restores it on close', () => {
    const body = document.body;
    const previous = body.style.overflow;

    fixture.componentRef.setInput('open', true);
    fixture.detectChanges();
    expect(body.style.overflow).toBe('hidden');

    fixture.componentRef.setInput('open', false);
    fixture.detectChanges();
    expect(body.style.overflow).toBe(previous);
  });
});