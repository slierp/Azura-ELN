import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ProcessesComponent } from './processes.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('ProcessesComponent', () => {
  let component: ProcessesComponent;
  let fixture: ComponentFixture<ProcessesComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ProcessesComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ProcessesComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
