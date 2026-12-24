import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ViewRunsheetComponent } from './view-runsheet.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('ViewRunsheetComponent', () => {
  let component: ViewRunsheetComponent;
  let fixture: ComponentFixture<ViewRunsheetComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ViewRunsheetComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ViewRunsheetComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
