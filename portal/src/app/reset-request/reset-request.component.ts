import { Component, Inject, LOCALE_ID, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RouterLink  } from '@angular/router';
import { AppService } from '../app.service';
import { routefields, extrafields, formfields, buttonfields, apiresponses } from '../app.enums';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { faEnvelope } from '@fortawesome/free-solid-svg-icons';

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
  extrafields = extrafields;
  formfields = formfields;
  buttonfields = buttonfields;
  apiresponses = apiresponses;

  constructor(
    private formBuilder: FormBuilder,
    private appService: AppService,
    @Inject(LOCALE_ID) private locale: string,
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
      this.request_fail = true;
      setTimeout(() => { this.request_fail = false; this.error = ''; }, 5000);
      return;
    }

    this.appService.reset_request({ ...this.reset_request_form.getRawValue(), locale: this.locale }).subscribe({
      complete: () => {
        this.request_success = true;
      },
      error: (err) => {
        this.error = `${err.status} ${err.error.detail || apiresponses.noresponse}`;
        this.request_fail = true;
        setTimeout(() => { this.request_fail = false; this.error = ''; }, 10000);
      },
    });
  }
}
