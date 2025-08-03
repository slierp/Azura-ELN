import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ListRunsheetsComponent } from './list-runsheets.component';

describe('ListRunsheetsComponent', () => {
  let component: ListRunsheetsComponent;
  let fixture: ComponentFixture<ListRunsheetsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ListRunsheetsComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ListRunsheetsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
