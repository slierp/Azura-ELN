import { Component, Inject, LOCALE_ID, ChangeDetectionStrategy, PLATFORM_ID, DestroyRef, OnDestroy } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { AppService } from '../app.service';
import { RouterLink } from '@angular/router';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';
import {
  FAIL_NOTICE_MS,
  FAIL_NOTICE_LONG_MS,
  SUCCESS_NOTICE_MS,
  AUTO_LOGIN_TICK_MS,
  AUTO_LOGIN_TICK_STEP,
  AUTO_LOGIN_COUNTDOWN_MAX,
} from '../app.constants';
import { interval } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { takeWhile } from 'rxjs/operators';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope, faLock, faRightToBracket, faToggleOn, faToggleOff } from '@fortawesome/free-solid-svg-icons';

/** Safe extraction of the backend error detail from any error shape. */
function errorDetail(err: unknown): string {
  const detail = (err as { error?: { detail?: string } })?.error?.detail;
  return detail ?? apiresponses.noresponse;
}

@Component({
    selector: 'app-login',
    imports: [ReactiveFormsModule, FontAwesomeModule, RouterLink],
    templateUrl: './login.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './login.component.css'
})
export class LoginComponent implements OnDestroy {
  faEnvelope = faEnvelope;
  faLock = faLock;
  faRightToBracket = faRightToBracket;
  faToggleOn = faToggleOn;
  faToggleOff = faToggleOff;

  login_form: FormGroup;
  login_fail: boolean = false;
  login_success: boolean = false;
  otp_form: FormGroup;
  error: string = '';
  home: string = '';
  auto_login_counter: number = 0;
  auto_login_counter_enabled: boolean = false;

  routefields = routefields;
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;

  user_id: string = '';
  otp_mode: boolean = false;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    @Inject(LOCALE_ID) private locale: string,
    @Inject(PLATFORM_ID) private platformId: string,
    private destroyRef: DestroyRef,
  ) {
    this.login_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
      password: [null, [Validators.required]],
      // updateOn: 'change' (overriding the group's 'submit') so the toggle
      // reflects immediately for the checkbox/progress-bar state (prompt 02, B5).
      auto_login: this.formBuilder.control(false, { validators: [Validators.required], updateOn: 'change' }),
    }, { updateOn: 'submit' });

    this.otp_form = this.formBuilder.group({
      otp: [null, [Validators.minLength(6), Validators.maxLength(6), Validators.required]],
    }, { updateOn: 'submit' });

    this.home = this.appService.get_home_location();
    if (isPlatformBrowser(this.platformId) && this.appService.get_auto_login_localstorage()) {
      this.auto_login?.setValue(true);
      this.startAutoLoginCountdown();
    }
  }

  get email() { return this.login_form?.get('email'); }
  get password() { return this.login_form?.get('password'); }
  get auto_login() { return this.login_form?.get('auto_login'); }  
  get otp() { return this.otp_form?.get('otp'); }

  // login using email/password
  submit(): void {
    this.auto_login_counter_enabled = false;
    this.login_form?.markAllAsTouched();

    if (!this.login_form?.valid) {          
      this.error = apiresponses.invalid;
      this.showLoginFail(FAIL_NOTICE_MS);
      return;
    }

    this.appService.login(this.login_form?.getRawValue()).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      complete: () => {},
      next: (res: any) => {
        if (!res) { // login without 2FA
          this.appService.redirect_to(encodeURI(this.home + '/' + this.locale + '/'));
          this.showSuccessNotice(); // will only show if not redirected
        }
        else {
          this.user_id = res;
          this.otp_mode = true;
        }
      },
      error: (err: unknown) => {
        this.error = `${(err as { status?: number })?.status} ${errorDetail(err)}`;
        this.showLoginFail(FAIL_NOTICE_LONG_MS);
      }
    });
  }

  // login using http cookie alone
  auto_login_submit(): void {
    this.auto_login_counter_enabled = false;

    this.appService.auto_login().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      complete: () => {},
      next: (res: any) => {
        this.redirectAndShowSuccess();
      },
      error: (err: unknown) => {
        this.error = `${(err as { status?: number })?.status} ${errorDetail(err)}`;
        this.showLoginFail(FAIL_NOTICE_LONG_MS);
      },
    });
  }

  cancelOTP() { this.otp_mode = false; }

  submit_otp(): void {

    this.otp_form?.markAllAsTouched();

    if (!this.otp_form?.valid) {
      this.error = apiresponses.invalid;
      this.showLoginFail(FAIL_NOTICE_MS);
      return;
    }

    const form = { ...this.otp_form?.getRawValue(), user_id: this.user_id, auto_login: this.auto_login?.value };

    this.appService.login_otp(form).pipe(takeUntilDestroyed(this.destroyRef)).subscribe(
      {
        complete: () => {         
          this.user_id = '';
          this.otp_mode = false;
          this.redirectAndShowSuccess();
        },
        error: (err: unknown) => {
          this.user_id = '';
          this.otp_mode = false;

          this.error = `${(err as { status?: number })?.status} ${errorDetail(err)}`;
          this.showLoginFail(FAIL_NOTICE_LONG_MS);
        },
      }
    );

  }

  toggle_auto_login() {
    this.auto_login?.setValue(!this.auto_login.value);
    this.auto_login?.markAsTouched();

    if(!this.auto_login?.value) {
      this.auto_login_counter_enabled = false;
    }
  }

  private startAutoLoginCountdown(): void {
    this.auto_login_counter_enabled = true;
    this.auto_login_counter = 0;

    // Ticks the progress bar (~10 s at 0.1 per 100 ms) and submits the
    // auto-login once the countdown elapses. Cleaned up automatically on
    // destroy and when the toggle is switched off (prompt 02, B3).
    interval(AUTO_LOGIN_TICK_MS).pipe(
      takeWhile(() => this.auto_login_counter_enabled && !!this.auto_login?.value
        && this.auto_login_counter < AUTO_LOGIN_COUNTDOWN_MAX),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => { this.auto_login_counter += AUTO_LOGIN_TICK_STEP; },
      complete: () => {
        if (this.auto_login_counter_enabled && !!this.auto_login?.value
            && this.auto_login_counter >= AUTO_LOGIN_COUNTDOWN_MAX) {
          // Countdown elapsed — call the auto-login function
          this.auto_login_submit();
        }
      },
    });
  }

  private showSuccessNotice(): void {
    this.trackTimeout(setTimeout(() => { this.login_success = true; }, SUCCESS_NOTICE_MS));
  }

  private trackTimeout(id: ReturnType<typeof setTimeout>): void {
    this.timers.add(id);
  }

  private timers = new Set<ReturnType<typeof setTimeout>>();

  ngOnDestroy(): void {
    this.timers.forEach((id) => clearTimeout(id));
    this.timers.clear();
  }

  private redirectAndShowSuccess(): void {
    this.appService.redirect_to(encodeURI(`${this.home}/${this.locale}/`));
    this.showSuccessNotice(); // will only show if not redirected
  }

  private showLoginFail(timeout: number = FAIL_NOTICE_MS): void {
    this.login_fail = true;
    this.trackTimeout(setTimeout(() => { this.login_fail = false; this.error = ''; }, timeout));
  }
}
