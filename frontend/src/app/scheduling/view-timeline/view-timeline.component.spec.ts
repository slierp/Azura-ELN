import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ViewTimelineComponent } from './view-timeline.component';

describe('ViewTimelineComponent', () => {
  let component: ViewTimelineComponent;
  let fixture: ComponentFixture<ViewTimelineComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ViewTimelineComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ViewTimelineComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
