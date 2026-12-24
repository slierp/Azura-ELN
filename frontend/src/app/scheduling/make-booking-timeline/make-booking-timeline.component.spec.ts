import { ComponentFixture, TestBed } from '@angular/core/testing';

import { MakeBookingTimelineComponent } from './make-booking-timeline.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('MakeBookingTimelineComponent', () => {
  let component: MakeBookingTimelineComponent;
  let fixture: ComponentFixture<MakeBookingTimelineComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MakeBookingTimelineComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(MakeBookingTimelineComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
