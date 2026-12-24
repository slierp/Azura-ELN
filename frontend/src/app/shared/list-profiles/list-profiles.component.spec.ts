import { ComponentFixture, TestBed } from '@angular/core/testing';
import { registerSolidIconPacks } from './../../testing/spec-setup';

import { ListProfilesComponent } from './list-profiles.component';

describe('ListProfilesComponent', () => {
  let component: ListProfilesComponent;
  let fixture: ComponentFixture<ListProfilesComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ListProfilesComponent]
    })
    .compileComponents();
    await registerSolidIconPacks();

    fixture = TestBed.createComponent(ListProfilesComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
