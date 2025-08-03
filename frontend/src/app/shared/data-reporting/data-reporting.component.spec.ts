import { ComponentFixture, TestBed } from '@angular/core/testing';

import { DataReportingComponent } from './data-reporting.component';

describe('DataReportingComponent', () => {
  let component: DataReportingComponent;
  let fixture: ComponentFixture<DataReportingComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DataReportingComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(DataReportingComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
