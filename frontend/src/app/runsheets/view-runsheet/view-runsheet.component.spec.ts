import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DOCUMENT } from '@angular/core';
import { HttpTestingController } from '@angular/common/http/testing';
import { By } from '@angular/platform-browser';
import { Router } from '@angular/router';
import { Title } from '@angular/platform-browser';

import { ViewRunsheetComponent } from './view-runsheet.component';
import { NotificationService } from '../../core/notification.service';
import { computeBackendUrl } from '../../core/api-client';
import { Header } from '../models/header.model';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';
import { HeaderComponent } from './header/header.component';
import { GroupsComponent } from './groups/groups.component';
import { StepsComponent } from './steps/steps.component';

/**
 * Prompt 09 C.4 — representative view screen (was a "should create" stub).
 *
 * Flushes a minimal `/get-runsheet-data` payload through the real component
 * wiring and pins: the skeleton gate (prompt 07), the header/groups/steps
 * child render, the document title convention, the delete flow (payload +
 * navigation) and the cluster C error path. The bare TestBed route carries no
 * `:id` param, so `headerCode` is `+null === 0` — the request body pins that.
 */
describe('ViewRunsheetComponent (smoke — prompt 09)', () => {
  let component: ViewRunsheetComponent;
  let fixture: ComponentFixture<ViewRunsheetComponent>;
  let httpMock: HttpTestingController;
  let notify: NotificationService;
  let base: string;

  /** Resolve the pending PUT /get-runsheet-data with a minimal sheet. */
  function flushSheet(): void {
    const req = httpMock.expectOne(`${base}/get-runsheet-data`);
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toBe(0); // no :id param in a bare TestBed route → headerCode 0
    expect(req.request.withCredentials).toBeTrue();
    const header = Object.assign(new Header(), { id: 42, code: 7, prefix: 'A', title: 'Smoke sheet' });
    req.flush({ header, groups: [], sampletypes: [], steps: [], categories: [], recipes: [] });
    fixture.detectChanges();
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ViewRunsheetComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    notify = TestBed.inject(NotificationService);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));

    fixture = TestBed.createComponent(ViewRunsheetComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires getRunsheetData()
  });

  afterEach(() => {
    notify.clear();
    fixture.destroy();
    httpMock.verify();
  });

  it('should be created', () => {
    flushSheet(); // settle the init request so afterEach's verify() passes
    expect(component).toBeTruthy();
  });

  it('shows the skeleton first, then the sheet components after the flush', () => {
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeTruthy();

    flushSheet();

    expect(component.api_response).toBeTrue();
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
    expect(component.headerId).toBe(42);
    expect(component.headerView.id).toBe(42);
    expect(fixture.debugElement.query(By.directive(HeaderComponent))).toBeTruthy();
    expect(fixture.debugElement.query(By.directive(GroupsComponent))).toBeTruthy();
    expect(fixture.debugElement.query(By.directive(StepsComponent))).toBeTruthy();
    // The title service picks up the sheet code (legacy `AZURA - ... A7` convention).
    expect(TestBed.inject(Title).getTitle()).toContain('A7');
  });

  it('notifies the described error and still leaves the screen usable', () => {
    const req = httpMock.expectOne(`${base}/get-runsheet-data`);
    req.flush(null, { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();

    expect(component.api_response).toBeTrue();
    const notices = notify.notifications();
    expect(notices.length).toBe(1);
    expect(notices[0].kind).toBe('error');
    expect(notices[0].message).toContain('Could not access data');
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
  });

  it('delete posts the header id and navigates back to the sheet list', () => {
    flushSheet();
    const router = TestBed.inject(Router);
    const spy = spyOn(router, 'navigate');

    component.askDelete = true;
    component.delete();

    const req = httpMock.expectOne(`${base}/delete-header`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ header_id: 42 });
    expect(req.request.withCredentials).toBeTrue();
    req.flush(null);

    expect(spy).toHaveBeenCalledWith(['experiments/sheets/.']);
    expect(component.askDelete).toBeFalse();
    expect(component.enable_delete).toBeFalse();
  });
});
