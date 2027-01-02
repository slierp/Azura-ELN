import { DOCUMENT } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpTestingController } from '@angular/common/http/testing';

import { OperatorsComponent } from './operators.component';
import { Operator } from '../models/operator.model';
import { SessionService } from '../../core/session.service';
import { computeBackendUrl } from '../../core/api-client';
import { SPEC_IMPORTS, registerSolidIconPacks } from '../../testing/spec-setup';

/**
 * Operators renders `../tools/tools.component.html` (shared templateUrl), and a
 * standalone component resolves that template's tags against its OWN imports.
 * The settings sheet holds the two `app-time-field`s, so this spec doubles as
 * the guard for that coupling: an import missing here leaves the fields unknown
 * elements and Angular throws NG01203 ("No value accessor for form control
 * name: 'start_time'") the moment a row's Edit settings button is pressed -
 * which the "should create" stub never saw, because the panel is conditional.
 */
describe('OperatorsComponent', () => {
  let component: OperatorsComponent;
  let fixture: ComponentFixture<OperatorsComponent>;
  let httpMock: HttpTestingController;
  let base: string;

  function makeOperator(id = 1, name = 'Assembly'): Operator {
    const op = new Operator();
    op.id = id;
    op.name = name;
    op.area = 'main';
    op.specification = `${name} spec`;
    op.availability_set = true;
    op.start_time = '08:30';
    op.end_time = '16:30';
    return op;
  }

  /** Resolve the init /get-operators request and re-render. */
  function flushOperators(operators: Operator[]): void {
    const req = httpMock.expectOne(`${base}/get-operators`);
    expect(req.request.method).toBe('PUT'); // inventory reads are PUTs
    req.flush(operators);
    fixture.detectChanges();
  }

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [OperatorsComponent, ...SPEC_IMPORTS]
    })
    .compileComponents();
    await registerSolidIconPacks();

    httpMock = TestBed.inject(HttpTestingController);
    base = computeBackendUrl(TestBed.inject(DOCUMENT));
    TestBed.inject(SessionService).locale.set('en-GB');

    fixture = TestBed.createComponent(OperatorsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges(); // ngOnInit fires getOperators(false)
  });

  afterEach(() => {
    fixture.destroy();
    httpMock.verify();
  });

  it('should be created', () => {
    flushOperators([]);
    expect(component).toBeTruthy();
  });

  it('shows the start and stop time fields of the Edit settings panel', () => {
    flushOperators([makeOperator()]);

    // The row's pen button is the "Edit settings" action.
    const edit = fixture.nativeElement.querySelector('tbody tr td:last-child button');
    expect(edit).toBeTruthy();
    edit.click();
    fixture.detectChanges();

    const fields = fixture.nativeElement.querySelectorAll('app-time-field');
    expect(fields.length).toBe(2);
    // Rendered in the session locale (24h) from the HH:mm model values.
    expect(fields[0].querySelector('input').value).toBe('08:30');
    expect(fields[1].querySelector('input').value).toBe('16:30');
  });

  it('commits HH:mm from the settings panel back into the form', () => {
    flushOperators([makeOperator()]);
    component.CustomAvailability(0);
    fixture.detectChanges();

    const start = fixture.nativeElement.querySelector('app-time-field input');
    start.value = '9:05 am'; // sloppy typing the field normalises
    start.dispatchEvent(new Event('input', { bubbles: true }));
    start.dispatchEvent(new Event('blur'));
    fixture.detectChanges();

    expect(component.editToolForms[0].controls['start_time'].value).toBe('09:05');
  });
});

