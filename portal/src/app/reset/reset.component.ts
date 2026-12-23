import { Component, ChangeDetectionStrategy, DestroyRef } from '@angular/core';

import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RouterLink, Router, ActivatedRoute } from '@angular/router';
import { AppService, OtpEnrolmentResponse } from '../app.service';
import { routefields, formfields, buttonfields, apiresponses, uifields } from '../app.enums';
import { FAIL_NOTICE_MS } from '../app.constants';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEye, faEyeSlash, faLock } from '@fortawesome/free-solid-svg-icons';
import { NoticeService, errorDetail } from '../shared/notice.service';
import { TwoFactorQrModalComponent } from '../shared/two-factor-qr-modal.component';
import { extract_qr_secret } from '../shared/qrcode';

/**
 * Password-reset screen (route `:id/:token/.`).
 *
 * Prompt 03 (section A): this component NO LONGER extends `RegisterComponent`
 * just to reuse the QR enrolment modal — that UI is now the standalone
 * `TwoFactorQrModalComponent`, notices go through the shared `NoticeService`,
 * and clipboard/store-link handling lives in `ClipboardService`.
 */
@Component({
    selector: 'app-reset',
    imports: [ReactiveFormsModule, RouterLink, FontAwesomeModule, TwoFactorQrModalComponent],
    templateUrl: './reset.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './reset.component.css'
})
export class ResetComponent {
  faEye = faEye;
  faEyeSlash = faEyeSlash;
  faLock = faLock;

  /** Password show/hide toggles — pure UI, no contract change (prompt 05). */
  show_password1 = false;
  show_password2 = false;

  reset_form: FormGroup;
  request_fail: boolean = false;
  reset_success: boolean = false;
  error: string = '';

  routefields = routefields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;
  uifields = uifields;

  qrcode: string = 'otpauth://';
  qrcode_copy_text: string = '-';
  qrcode_mode: boolean = false;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    private router: Router,
    private route: ActivatedRoute,
    private noticeService: NoticeService,
    private destroyRef: DestroyRef,
  ) {    
    this.reset_form = this.formBuilder.group({
      password1: [null, [Validators.required]],
      password2: [null, [Validators.required]],
    }, { updateOn: 'submit' });

    // Shared notice state (prompt 03, section B): start fresh on mount and
    // mirror failures/successes into the template flags. Auto-cleaned on destroy.
    this.noticeService.clear();
    this.noticeService.state$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((state) => {
      this.request_fail = state.active && state.kind === 'failure';
      this.reset_success = state.active && state.kind === 'success';
      this.error = state.message;
    });
  }

  get password1() { return this.reset_form.get('password1'); }
  get password2() { return this.reset_form.get('password2'); }

  toggle_password1_visibility(): void {
    this.show_password1 = !this.show_password1;
  }

  toggle_password2_visibility(): void {
    this.show_password2 = !this.show_password2;
  }

  submit(): void {
    this.reset_form.markAllAsTouched();

    if (!this.reset_form.valid) {
      this.noticeService.show_failure(apiresponses.invalid, FAIL_NOTICE_MS);
      return;
    }

    const id: string | null = this.route.snapshot.paramMap.get('id');
    const token: string | null = this.route.snapshot.paramMap.get('token');

    if (!id || !token) {
      this.noticeService.show_failure(apiresponses.credentials, FAIL_NOTICE_MS);
      return;
    }

    if (this.password1?.value !== this.password2?.value) {
      this.noticeService.show_failure(apiresponses.identical, FAIL_NOTICE_MS);
      return;
    }

    this.appService.reset_password(this.reset_form.getRawValue(), id, token).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res: OtpEnrolmentResponse | null) => {
        this.noticeService.show_success();

        if (res?.otp_auth_url) {
          this.qrcode = res.otp_auth_url;
          this.qrcode_copy_text = extract_qr_secret(res.otp_auth_url);
          this.qrcode_mode = true;
        }
      },
      error: (err: unknown) => {
        this.noticeService.show_server_failure(`${(err as { status?: number })?.status} ${errorDetail(err)}`);
      },
    });
  }

  cancelQR() {
    this.qrcode_mode = false;
    this.router.navigate(['/login'])
  }
}