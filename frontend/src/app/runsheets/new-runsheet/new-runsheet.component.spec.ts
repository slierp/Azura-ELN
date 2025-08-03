import { ComponentFixture, TestBed } from '@angular/core/testing';

import { NewRunsheetComponent } from './new-runsheet.component';

describe('NewRunsheetComponent', () => {
  let component: NewRunsheetComponent;
  let fixture: ComponentFixture<NewRunsheetComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [NewRunsheetComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(NewRunsheetComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
