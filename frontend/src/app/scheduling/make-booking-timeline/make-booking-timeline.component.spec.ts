import { ComponentFixture, TestBed } from '@angular/core/testing';

import { MakeBookingTimelineComponent } from './make-booking-timeline.component';

describe('MakeBookingTimelineComponent', () => {
  let component: MakeBookingTimelineComponent;
  let fixture: ComponentFixture<MakeBookingTimelineComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MakeBookingTimelineComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(MakeBookingTimelineComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
