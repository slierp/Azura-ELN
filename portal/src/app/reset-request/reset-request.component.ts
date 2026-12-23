import { Component, Inject, LOCALE_ID, ChangeDetectionStrategy, DestroyRef, OnDestroy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RouterLink  } from '@angular/router';
import { AppService } from '../app.service';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';
import { FAIL_NOTICE_MS, FAIL_NOTICE_LONG_MS } from '../app.constants';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope } from '@fortawesome/free-solid-svg-icons';

/** Safe extraction of the backend error detail from any error shape. */
function errorDetail(err: unknown): string {
  const detail = (err as { error?: { detail?: string } })?.error?.detail;
  return detail ?? apiresponses.noresponse;
}

@Component({
    selector: 'app-reset-request',
    imports: [ReactiveFormsModule, RouterLink, FontAwesomeModule],
    templateUrl: './reset-request.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './reset-request.component.css'
})
export class ResetRequestComponent implements OnDestroy {

  faEnvelope = faEnvelope;

  reset_request_form: FormGroup;
  request_fail: boolean = false;
  request_success: boolean = false;
  error: string = '';

  routefields = routefields;
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    @Inject(LOCALE_ID) private locale: string,
    private destroyRef: DestroyRef,
  ) { 
    this.reset_request_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
    }, { updateOn: 'submit' });
  }

  get email() { return this.reset_request_form.get('email'); }

  submit(): void {
    this.reset_request_form.markAllAsTouched();

    if (!this.reset_request_form.valid) {
      this.error = apiresponses.invalid;
      this.showRequestFail(FAIL_NOTICE_MS);
      return;
    }

    this.appService.reset_request({ ...this.reset_request_form.getRawValue(), locale: this.locale }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      complete: () => {
        this.request_success = true;
      },
      error: (err: unknown) => {
        this.error = `${(err as { status?: number })?.status} ${errorDetail(err)}`;
        this.showRequestFail(FAIL_NOTICE_LONG_MS);
      },
    });
  }

  private timers = new Set<ReturnType<typeof setTimeout>>();

  private showRequestFail(timeout: number = FAIL_NOTICE_MS): void {
    this.request_fail = true;
    this.timers.add(setTimeout(() => { this.request_fail = false; this.error = ''; }, timeout));
  }

  ngOnDestroy(): void {
    this.timers.forEach((id) => clearTimeout(id));
    this.timers.clear();
  }
}
