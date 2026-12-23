import { Component, Inject, LOCALE_ID, ChangeDetectionStrategy, DestroyRef } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { AppService } from '../app.service';
import { routefields, formfields, buttonfields, apiresponses } from '../app.enums';
import { FAIL_NOTICE_MS } from '../app.constants';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope } from '@fortawesome/free-solid-svg-icons';
import { NoticeService, errorDetail } from '../shared/notice.service';

@Component({
    selector: 'app-reset-request',
    imports: [ReactiveFormsModule, RouterLink, FontAwesomeModule],
    templateUrl: './reset-request.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './reset-request.component.css'
})
export class ResetRequestComponent {

  faEnvelope = faEnvelope;

  reset_request_form: FormGroup;
  request_fail: boolean = false;
  request_success: boolean = false;
  error: string = '';

  routefields = routefields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    @Inject(LOCALE_ID) private locale: string,
    private noticeService: NoticeService,
    private destroyRef: DestroyRef,
  ) { 
    this.reset_request_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
    }, { updateOn: 'submit' });

    // Shared notice state (prompt 03, section B): start fresh on mount and
    // mirror failures/successes into the template flags. Auto-cleaned on destroy.
    this.noticeService.clear();
    this.noticeService.state$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((state) => {
      this.request_fail = state.active && state.kind === 'failure';
      this.request_success = state.active && state.kind === 'success';
      this.error = state.message;
    });
  }

  get email() { return this.reset_request_form.get('email'); }

  submit(): void {
    this.reset_request_form.markAllAsTouched();

    if (!this.reset_request_form.valid) {
      this.noticeService.show_failure(apiresponses.invalid, FAIL_NOTICE_MS);
      return;
    }

    this.appService.reset_request({ ...this.reset_request_form.getRawValue(), locale: this.locale }).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      complete: () => {
        this.noticeService.show_success();
      },
      error: (err: unknown) => {
        this.noticeService.show_server_failure(`${(err as { status?: number })?.status} ${errorDetail(err)}`);
      },
    });
  }
}