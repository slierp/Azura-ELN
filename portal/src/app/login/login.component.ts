import { Component, Inject, LOCALE_ID, ChangeDetectionStrategy, PLATFORM_ID } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { AppService } from '../app.service';
import { RouterLink } from '@angular/router';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope, faLock, faRightToBracket, faToggleOn, faToggleOff } from '@fortawesome/free-solid-svg-icons';

@Component({
    selector: 'app-login',
    imports: [ReactiveFormsModule, FontAwesomeModule, RouterLink],
    templateUrl: './login.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './login.component.css'
})
export class LoginComponent {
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
  ) {
    this.login_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
      password: [null, [Validators.required]],
      auto_login: [false, [Validators.required]],
    }, { updateOn: 'submit' });

    this.otp_form = this.formBuilder.group({
      otp: [null, [Validators.minLength(6), Validators.maxLength(6), Validators.required]],
    }, { updateOn: 'submit' });

    this.home = this.appService.get_home_location();
    if (isPlatformBrowser(this.platformId) && this.appService.get_auto_login_localstorage()) {
      this.auto_login?.setValue(true);
      this.auto_login_counter_enabled = true;
      this.auto_login_progress();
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
      this.showLoginFail(10000);
      return;
    }

    this.appService.login(this.login_form?.getRawValue()).subscribe({
      complete: () => {},
      next: (res: any) => {
        if (!res) { // login without 2FA
          this.appService.redirect_to(encodeURI(this.home + '/' + this.locale + '/'));
          setTimeout(() => { this.login_success = true; }, 1000); // will only show if not redirected
        }
        else {
          this.user_id = res;
          this.otp_mode = true;
        }
      },
      error: (err) => {
        this.error = `${err.status} ${err.error.detail || apiresponses.noresponse}`;
        this.showLoginFail(10000);
      }
    });
  }

  // login using http cookie alone
  auto_login_submit(): void {
    this.auto_login_counter_enabled = false;

    this.appService.auto_login().subscribe({
      complete: () => {},
      next: (res: any) => {
        this.redirectAndShowSuccess();
      },
      error: (err) => {
        this.error = `${err.status} ${err.error.detail || apiresponses.noresponse}`;
        this.showLoginFail(10000);
      },
    });
  }

  cancelOTP() { this.otp_mode = false; }

  submit_otp(): void {

    this.otp_form?.markAllAsTouched();

    if (!this.otp_form?.valid) {
      this.error = apiresponses.invalid;
      this.showLoginFail(10000);
      return;
    }

    const form = { ...this.otp_form?.getRawValue(), user_id: this.user_id, auto_login: this.auto_login?.value };

    this.appService.login_otp(form).subscribe(
      {
        complete: () => {         
          this.user_id = '';
          this.otp_mode = false;
          this.redirectAndShowSuccess();
        },
        error: (err) => {
          this.user_id = '';
          this.otp_mode = false;

          let details: string = apiresponses.noresponse;
          if (err.error.detail) { details = err.error.detail }
          this.error = err.status + ' ' + details;
          this.showLoginFail(10000);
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

  auto_login_progress() {
    if(!this.auto_login_counter_enabled) return;

    this.auto_login_counter += 0.1;

    if(this.auto_login?.value && this.auto_login_counter < 9.9) {
      setTimeout(() => { this.auto_login_progress() }, 100);
      return;
    }

    // call autologin function
    this.auto_login_submit();
  }

  private redirectAndShowSuccess(): void {
    this.appService.redirect_to(encodeURI(`${this.home}/${this.locale}/`));
    setTimeout(() => this.login_success = true, 1000); // will only show if not redirected
  }

  private showLoginFail(timeout: number = 5000): void {
    this.login_fail = true;
    setTimeout(() => { this.login_fail = false; this.error = ''; }, timeout);
  }
}
