import { ComponentFixture, TestBed } from '@angular/core/testing';

import { DataReportingComponent } from './data-reporting.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('DataReportingComponent', () => {
  let component: DataReportingComponent;
  let fixture: ComponentFixture<DataReportingComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DataReportingComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(DataReportingComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
