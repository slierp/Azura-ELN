import { ComponentFixture, TestBed } from '@angular/core/testing';

import { EditScheduleTimelineComponent } from './edit-schedule-timeline.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('EditScheduleTimelineComponent', () => {
  let component: EditScheduleTimelineComponent;
  let fixture: ComponentFixture<EditScheduleTimelineComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [EditScheduleTimelineComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(EditScheduleTimelineComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
