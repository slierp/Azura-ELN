import { Component, ChangeDetectionStrategy, DestroyRef } from '@angular/core';

import { RouterLink, Router } from '@angular/router';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { AppService, OtpEnrolmentResponse } from '../app.service';
import { routefields, extrafields, formfields, buttonfields, apiresponses, uifields } from '../app.enums';
import { FAIL_NOTICE_MS } from '../app.constants';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope, faEye, faEyeSlash, faLock, faUser, faUserPlus } from '@fortawesome/free-solid-svg-icons';
import { NoticeService, errorDetail } from '../shared/notice.service';
import { TwoFactorQrModalComponent } from '../shared/two-factor-qr-modal.component';
import { extract_qr_secret } from '../shared/qrcode';

@Component({
    selector: 'app-register',
    imports: [RouterLink, ReactiveFormsModule, FontAwesomeModule, TwoFactorQrModalComponent],
    templateUrl: './register.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './register.component.css'
})
export class RegisterComponent {
  faEnvelope = faEnvelope;
  faEye = faEye;
  faEyeSlash = faEyeSlash;
  faLock = faLock;
  faUser = faUser;
  faUserPlus = faUserPlus;

  /** Password show/hide toggle — pure UI, no contract change (prompt 05). */
  show_password = false;

  registration_form: FormGroup;
  register_fail: boolean = false;
  register_success: boolean = false;
  error: string = '';

  routefields = routefields;
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;
  uifields = uifields;

  //qrcode: string = 'otpauth://totp/Azura:test%40test.com?secret=6TQYXR63BUDBFYYZZ4BVIWGKLUW7KLWW&issuer=Azura';  
  qrcode: string = 'otpauth://';
  qrcode_copy_text: string = '-';
  qrcode_mode: boolean = false;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    private router: Router,
    private noticeService: NoticeService,
    private destroyRef: DestroyRef,
  ) { 
    this.registration_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
      password: [null, [Validators.required]],
      name: [null, [Validators.required, Validators.maxLength(4)]],
    }, { updateOn: 'submit' });

    // Shared notice state (prompt 03, section B): start fresh on mount and
    // mirror failures/successes into the template flags. Auto-cleaned on destroy.
    this.noticeService.clear();
    this.noticeService.state$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((state) => {
      this.register_fail = state.active && state.kind === 'failure';
      this.register_success = state.active && state.kind === 'success';
      this.error = state.message;
    });
  }

  get email() { return this.registration_form.get('email'); }
  get password() { return this.registration_form.get('password'); }
  get name() { return this.registration_form.get('name'); }

  submit(): void {
    this.registration_form.markAllAsTouched();

    if (!this.registration_form.valid) {
      this.noticeService.show_failure(apiresponses.invalid, FAIL_NOTICE_MS);
      return;
    }

    this.appService.register(this.registration_form.getRawValue()).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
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

  toggle_password_visibility(): void {
    this.show_password = !this.show_password;
  }

  cancelQR() {
    this.qrcode_mode = false;
    this.router.navigate(['/login'])
  }
}
