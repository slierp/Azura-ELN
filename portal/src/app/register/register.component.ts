import { Component, Inject, DOCUMENT, ChangeDetectionStrategy, DestroyRef, OnDestroy } from '@angular/core';

import { RouterLink, Router  } from '@angular/router';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { AppService } from '../app.service';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';
import { FAIL_NOTICE_MS, FAIL_NOTICE_LONG_MS, COPY_CONFIRM_MS } from '../app.constants';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { QrCodeModule } from 'ng-qrcode';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope, faLock, faUser, faUserPlus, faCopy, faCheck } from '@fortawesome/free-solid-svg-icons';
import { faGooglePlay, faAppStore } from '@fortawesome/free-brands-svg-icons';

/** Safe extraction of the backend error detail from any error shape. */
function errorDetail(err: unknown): string {
  const detail = (err as { error?: { detail?: string } })?.error?.detail;
  return detail ?? apiresponses.noresponse;
}

@Component({
    selector: 'app-register',
    imports: [RouterLink, ReactiveFormsModule, QrCodeModule, FontAwesomeModule],
    templateUrl: './register.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './register.component.css'
})
export class RegisterComponent implements OnDestroy {
  faEnvelope = faEnvelope;
  faLock = faLock;
  faUser = faUser;
  faUserPlus = faUserPlus;
  faCopy = faCopy;
  faCheck = faCheck;
  faGooglePlay = faGooglePlay;
  faAppStore = faAppStore;

  registration_form: FormGroup;
  register_fail: boolean = false;
  register_success: boolean = false;
  error: string = '';

  routefields = routefields;
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;

  //qrcode: string = 'otpauth://totp/Azura:test%40test.com?secret=6TQYXR63BUDBFYYZZ4BVIWGKLUW7KLWW&issuer=Azura';  
  qrcode: string = 'otpauth://';
  qrcode_copy_text: string = '-';
  qrcode_mode: boolean = false;
  text_copy_confirm: boolean = false;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    private router: Router,
    @Inject(DOCUMENT) private _doc: Document,
    private destroyRef: DestroyRef,
  ) { 
    this.registration_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
      password: [null, [Validators.required]],
      name: [null, [Validators.required, Validators.maxLength(4)]],
    }, { updateOn: 'submit' });
  }

  get email() { return this.registration_form.get('email'); }
  get password() { return this.registration_form.get('password'); }
  get name() { return this.registration_form.get('name'); }

  submit(): void {
    this.registration_form.markAllAsTouched();

    if (!this.registration_form.valid) {
      this.error = apiresponses.invalid;
      this.showRegisterFail(FAIL_NOTICE_MS);
      return;
    }

    this.appService.register(this.registration_form.getRawValue()).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (res: any) => {
        this.register_success = true;

        if (res?.otp_auth_url) {
          this.qrcode = res.otp_auth_url;
          this.qrcode_mode = true;

          const secretIndex: number = this.qrcode.indexOf('secret');
          if(secretIndex !== -1) {
            const substring: string = this.qrcode.substring(secretIndex + 7).replace('&issuer=Azura', '');
            this.qrcode_copy_text = substring || '';        
          }            
        }
      },
      error: (err: unknown) => {
        this.error = `${(err as { status?: number })?.status} ${errorDetail(err)}`;
        this.showRegisterFail(FAIL_NOTICE_LONG_MS);
      },
    });
  }

  cancelQR() {
    this.qrcode_mode = false;
    this.router.navigate(['/login'])
  }

  copyText() {
    if (navigator.clipboard) { navigator.clipboard.writeText(this.qrcode_copy_text); }
    else { // deprecated   
      const selBox = this._doc.createElement('textarea');
      selBox.style.position = 'fixed';
      selBox.style.left = '0';
      selBox.style.top = '0';
      selBox.style.opacity = '0';
      selBox.value = this.qrcode_copy_text;
      this._doc.body.appendChild(selBox);
      selBox.focus();
      selBox.select();
      this._doc.execCommand('copy');
      this._doc.body.removeChild(selBox);
    }

    this.text_copy_confirm = true;
    this.timers.add(setTimeout(() => { this.text_copy_confirm = false; }, COPY_CONFIRM_MS));
  }

  goToLink(url: string){
    if(this._doc.defaultView) {this._doc.defaultView.open(url, "_blank");}
  }

  protected timers = new Set<ReturnType<typeof setTimeout>>();

  private showRegisterFail(timeout: number = FAIL_NOTICE_MS): void {
    this.register_fail = true;
    this.timers.add(setTimeout(() => { this.register_fail = false; this.error = ''; }, timeout));
  }

  ngOnDestroy(): void {
    this.timers.forEach((id) => clearTimeout(id));
    this.timers.clear();
  }
}
