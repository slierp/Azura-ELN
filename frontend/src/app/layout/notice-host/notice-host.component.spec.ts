import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NotificationService } from '../../core/notification.service';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

import { NoticeHostComponent } from './notice-host.component';

describe('NoticeHostComponent', () => {
  let component: NoticeHostComponent;
  let fixture: ComponentFixture<NoticeHostComponent>;
  let notifications: NotificationService;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [NoticeHostComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    notifications = TestBed.inject(NotificationService);
    notifications.clear(); // deterministic queue for every spec

    fixture = TestBed.createComponent(NoticeHostComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('renders an empty live region while the queue is empty', () => {
    // The aria-live container must exist before content is inserted so
    // screen readers announce later insertions (prompt 10 D proof).
    const host = fixture.nativeElement.querySelector('.notice-host') as HTMLElement;
    expect(host).toBeTruthy();
    expect(host.getAttribute('aria-live')).toBe('polite');
    expect(host.children.length).toBe(0);
  });

  it('announces new notices in a live region and dismisses on demand', () => {
    notifications.success('Data was saved');
    fixture.detectChanges();

    const host = fixture.nativeElement.querySelector('.notice-host') as HTMLElement;
    expect(host).toBeTruthy();
    expect(host.getAttribute('aria-live')).toBe('polite');
    expect(host.querySelector('.notice-host-message')!.textContent).toContain('Data was saved');

    (host.querySelector('.notice-host-dismiss') as HTMLButtonElement).click();
    fixture.detectChanges();
    // The live region stays in the DOM; only its content goes away.
    expect(fixture.nativeElement.querySelector('.notice-host-message')).toBeNull();
    expect(host.children.length).toBe(0);
  });
});