import { ComponentFixture, TestBed } from '@angular/core/testing';

import { RunsheetsBackupsComponent } from './backups.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('RunsheetsBackupsComponent', () => {
  let component: RunsheetsBackupsComponent;
  let fixture: ComponentFixture<RunsheetsBackupsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [RunsheetsBackupsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(RunsheetsBackupsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
