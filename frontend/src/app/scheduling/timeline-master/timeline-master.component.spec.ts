import { ComponentFixture, TestBed } from '@angular/core/testing';

import { TimelineMasterComponent } from './timeline-master.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('TimelineMasterComponent', () => {
  let component: TimelineMasterComponent;
  let fixture: ComponentFixture<TimelineMasterComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [TimelineMasterComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(TimelineMasterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
