import { ComponentFixture, TestBed } from '@angular/core/testing';

import { SharedBackupsComponent } from './backups.component';

describe('SharedBackupsComponent', () => {
  let component: SharedBackupsComponent;
  let fixture: ComponentFixture<SharedBackupsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SharedBackupsComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(SharedBackupsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
