import { ComponentFixture, TestBed } from '@angular/core/testing';

import { RunsheetsBackupsComponent } from './backups.component';

describe('RunsheetsBackupsComponent', () => {
  let component: RunsheetsBackupsComponent;
  let fixture: ComponentFixture<RunsheetsBackupsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [RunsheetsBackupsComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(RunsheetsBackupsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
