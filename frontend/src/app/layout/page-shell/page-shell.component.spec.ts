import { ComponentFixture, TestBed } from '@angular/core/testing';
import { privileges } from '../../app.enums';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { PageShellComponent } from './page-shell.component';

describe('PageShellComponent', () => {
  let component: PageShellComponent;
  let fixture: ComponentFixture<PageShellComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [PageShellComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(PageShellComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('resolves title and icon from the prompt-04 nav model', () => {
    fixture.componentRef.setInput('section', 'resources');
    fixture.componentRef.setInput('component', 'tools');
    fixture.detectChanges();

    expect(component.title()).toBe('Equipment');
    expect(component.icon()).toBe('gear');
  });

  it('falls back to a spinner for unknown lookups', () => {
    expect(component.title()).toBe('');
    expect(component.icon()).toBe('spinner');
  });

  it('maps the numeric privilege hint (0/1/2) to the prompt-03 B11 labels', () => {
    fixture.componentRef.setInput('privilege', 1);
    expect(component.privilegeHint()).toBe(privileges.staff);

    fixture.componentRef.setInput('privilege', 2);
    expect(component.privilegeHint()).toBe(privileges.admin);

    fixture.componentRef.setInput('privilege', 0);
    expect(component.privilegeHint()).toBe('');
  });

  it('projects content into the body', () => {
    fixture = TestBed.createComponent(PageShellComponent);
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;
    expect(host.querySelector('.page-shell-body')).toBeTruthy();
    expect(host.querySelector('.page-shell-header')).toBeTruthy();
  });
});