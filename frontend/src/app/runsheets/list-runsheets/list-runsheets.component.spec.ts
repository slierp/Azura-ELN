import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ListRunsheetsComponent } from './list-runsheets.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('ListRunsheetsComponent', () => {
  let component: ListRunsheetsComponent;
  let fixture: ComponentFixture<ListRunsheetsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ListRunsheetsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ListRunsheetsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
