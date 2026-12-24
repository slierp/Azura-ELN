import { ComponentFixture, TestBed } from '@angular/core/testing';

import { SharedBackupsComponent } from './backups.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('SharedBackupsComponent', () => {
  let component: SharedBackupsComponent;
  let fixture: ComponentFixture<SharedBackupsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [SharedBackupsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(SharedBackupsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
