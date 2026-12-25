import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SPEC_IMPORTS, registerSolidIconPacks } from './../../testing/spec-setup';

import { ErrorComponent } from './error.component';

describe('ErrorComponent', () => {
  let component: ErrorComponent;
  let fixture: ComponentFixture<ErrorComponent>;

  beforeEach(async () => {
    // The prompt-06 template renders a `routerLink` back button, which needs
    // the router DI surface (`SPEC_IMPORTS`), unlike the old hero-band version.
    await TestBed.configureTestingModule({
      imports: [ErrorComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ErrorComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
