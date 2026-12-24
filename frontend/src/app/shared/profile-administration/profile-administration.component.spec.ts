import { ComponentFixture, TestBed } from '@angular/core/testing';
import { registerSolidIconPacks } from './../../testing/spec-setup';

import { ProfileAdministrationComponent } from './profile-administration.component';

describe('ProfileAdministrationComponent', () => {
  let component: ProfileAdministrationComponent;
  let fixture: ComponentFixture<ProfileAdministrationComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ProfileAdministrationComponent]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ProfileAdministrationComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
