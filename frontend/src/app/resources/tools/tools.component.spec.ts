import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DOCUMENT } from '@angular/core';
import { HttpTestingController } from '@angular/common/http/testing';

import { ToolsComponent } from './tools.component';
import { NotificationService } from '../../core/notification.service';
import { computeBackendUrl } from '../../core/api-client';
import { Tool } from '../models/tool.model';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

/**
 * Prompt 09 C.4 — representative CRUD screen (was a "should create" stub).
 *
 * Smoke-tests the full render cycle against the HTTP testing backend:
 * skeleton first (prompt 07 `api_response` gate), table after a successful
 * flush, empty state for an empty inventory, and the cluster C error
 * notification path. The endpoint pinning (verb/payload/credentials) lives in
 * `resources.service.spec.ts`; this spec covers the screen's reaction to it.
 */
describe('ToolsComponent (smoke — prompt 09)', () => {
  let component: ToolsComponent;
  let fixture: ComponentFixture<ToolsComponent>;
  let httpMock: HttpTestingController;
  let notify: NotificationService;
  let base: string;

  function makeTool(id: number, name: string): Tool {
    const tool = new Tool();
    tool.id = id;
    tool.name = name;
    tool.area = 'main';
    tool.specification = `${name} spec`;
    return tool; // active/week_days/etc. keep model defaults
  }

  /** Resolve the pending GET /get-tools with `tools` and re-render. */
  function flushTools(tools: Tool[]): void {
    const req = httpMock.expectOne(`${base}/get-tools`);
    expect(req.request.method).toBe('PUT');   // inventory reads are PUTs (backend convention)
    expect(req.request.body).toBe(false);     // getAllTools asks for the inactive-included list
    expect(req.request.withCredentials).toBeTrue();
    req.flush(tools);
    fixture.detectChanges();
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ToolsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    notify = TestBed.inject(NotificationService);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));

    fixture = TestBed.createComponent(ToolsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires getTools(false)
  });

  afterEach(() => {
    notify.clear(); // drop queued notices (and their auto-dismiss timers)
    fixture.destroy();
    httpMock.verify();
  });

  it('should be created', () => {
    flushTools([]); // settle the init request so afterEach's verify() passes
    expect(component).toBeTruthy();
  });

  it('shows the skeleton first, then the table after the flush', () => {
    // Prompt 07 gate: the skeleton renders until the first response arrives.
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeTruthy();

    flushTools([makeTool(1, 'Mixer'), makeTool(2, 'Reactor')]);

    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
    expect(component.api_response).toBeTrue();
    expect(component.editToolForms.length).toBe(2);
    // Two tool rows + the always-present "add tool" row.
    expect(fixture.nativeElement.querySelectorAll('tbody tr').length).toBe(3);
    expect(fixture.nativeElement.textContent).toContain('Mixer');
    expect(fixture.nativeElement.textContent).toContain('Reactor');
  });

  it('renders the empty state for an empty inventory', () => {
    flushTools([]);
    expect(component.editToolForms.length).toBe(0);
    expect(fixture.nativeElement.querySelector('app-empty-state')).toBeTruthy();
    expect(fixture.nativeElement.querySelector('table')).toBeNull();
  });

  it('notifies the described backend error and leaves the screen usable', () => {
    const req = httpMock.expectOne(`${base}/get-tools`);
    req.flush('Backend exploded', { status: 500, statusText: 'Server Error' });
    fixture.detectChanges();

    expect(component.api_response).toBeTrue();
    const notices = notify.notifications();
    expect(notices.length).toBe(1);
    expect(notices[0].kind).toBe('error');
    // `${apiresponses.read_fail}: ${describeApiError(err, noresponse)}`
    expect(notices[0].message).toContain('Could not access data');
    expect(notices[0].message).toContain('500 Backend exploded');
    // The error path still leaves the skeleton gone and the screen rendered.
    expect(fixture.nativeElement.querySelector('app-skeleton-table')).toBeNull();
  });
});
