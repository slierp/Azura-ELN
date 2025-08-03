import { ComponentFixture, TestBed } from '@angular/core/testing';

import { SchedulingMasterComponent } from './scheduling-master.component';

describe('SchedulingMasterComponent', () => {
  let component: SchedulingMasterComponent;
  let fixture: ComponentFixture<SchedulingMasterComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SchedulingMasterComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(SchedulingMasterComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
