import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ViewTimelineComponent } from './view-timeline.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('ViewTimelineComponent', () => {
  let component: ViewTimelineComponent;
  let fixture: ComponentFixture<ViewTimelineComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ViewTimelineComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ViewTimelineComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
