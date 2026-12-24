import { ComponentFixture, TestBed } from '@angular/core/testing';

import { AutomaticUpdateComponent } from './automatic-update.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('AutomaticUpdateComponent', () => {
  let component: AutomaticUpdateComponent;
  let fixture: ComponentFixture<AutomaticUpdateComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AutomaticUpdateComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(AutomaticUpdateComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
