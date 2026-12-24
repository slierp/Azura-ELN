import { ComponentFixture, TestBed } from '@angular/core/testing';

import { SchedulingMasterComponent } from './scheduling-master.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('SchedulingMasterComponent', () => {
  let component: SchedulingMasterComponent;
  let fixture: ComponentFixture<SchedulingMasterComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SchedulingMasterComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(SchedulingMasterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
