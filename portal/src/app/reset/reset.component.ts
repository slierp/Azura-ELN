import { Component, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';

import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RouterLink, Router, ActivatedRoute  } from '@angular/router';
import { AppService } from '../app.service';
import { apiresponses } from '../app.enums';
import { QrCodeModule } from 'ng-qrcode';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RegisterComponent } from '../register/register.component';

@Component({
    selector: 'app-reset',
    imports: [ReactiveFormsModule, RouterLink, QrCodeModule, FontAwesomeModule],
    templateUrl: './reset.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './reset.component.css'
})
export class ResetComponent extends RegisterComponent {
  reset_form: FormGroup;
  request_fail: boolean = false;
  reset_success: boolean = false;

  constructor(
    private _formBuilder: FormBuilder,
    private _appService: AppService,
    private _router: Router,
    @Inject(DOCUMENT) private __doc: Document,
    private route: ActivatedRoute,        
  ) {    
    super(_formBuilder,_appService,_router,__doc);
    this.reset_form = this._formBuilder.group({
      password1: [null, [Validators.required]],
      password2: [null, [Validators.required]],
    }, { updateOn: 'submit' });
  } 

  get password1() { return this.reset_form.get('password1'); }
  get password2() { return this.reset_form.get('password2'); }

  override submit(): void {
    this.reset_form.markAllAsTouched();

    if (!this.reset_form.valid) {
      this.error = apiresponses.invalid;
      this.showRequestFail();
      return;
    }

    const id: string | null = this.route.snapshot.paramMap.get('id');
    const token: string | null = this.route.snapshot.paramMap.get('token');

    if (!id || !token) {
      this.error = apiresponses.credentials;
      this.showRequestFail();
      return;
    }

    if (this.password1?.value !== this.password2?.value) {
      this.error = apiresponses.identical;
      this.showRequestFail();
      return;
    }

    this._appService.reset_password(this.reset_form.getRawValue(),id,token).subscribe({
      next: (res: any) => {
        this.reset_success = true;

        if (res?.otp_auth_url) {
          this.qrcode = res.otp_auth_url;
          this.qrcode_mode = true;

          const secretIndex: number = this.qrcode.indexOf('secret');
          if(secretIndex !== -1) {
            const substring: string = this.qrcode.substr(secretIndex + 7).replace('&issuer=Azura', '');
            this.qrcode_copy_text = substring || '';    
          }
        }
      },
      error: (err) => {
        this.error = `${err.status} ${err.error.detail || apiresponses.noresponse}`;
        this.showRequestFail(10000);
      },
    });
  }

  private showRequestFail(timeout: number = 5000): void {
    this.request_fail = true;
    setTimeout(() => { this.request_fail = false; this.error = ''; }, timeout);
  }
}
