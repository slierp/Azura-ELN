import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ResourcesBackupsComponent } from './backups.component';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

describe('ResourcesBackupsComponent', () => {
  let component: ResourcesBackupsComponent;
  let fixture: ComponentFixture<ResourcesBackupsComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ResourcesBackupsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ResourcesBackupsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
