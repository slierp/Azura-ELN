import { inject, Component, OnInit, OnDestroy, Inject, LOCALE_ID, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { boolArrayToInt, convertAndFormatFromUTCDateOnly, intToBoolArray } from '../../core/date-utils';
import { FormBuilder, Validators,ReactiveFormsModule, FormGroup } from '@angular/forms';
import { SharedService } from '../shared.service';
import { Router } from '@angular/router';
import { Profile } from '../models/profile.model'
import { Subscription } from 'rxjs';
import { navfields, apiresponses, buttonfields, privileges } from '../../app.enums'
import { tooltips, extrafields, placeholders } from './profile-administration.enums'
import { NgClass } from '@angular/common';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { PageHeaderComponent } from '../page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../api-error';

@Component({
    selector: 'app-profile-administration',
    imports: [NgClass, TooltipDirective, FontAwesomeModule, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './profile-administration.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './profile-administration.component.css'
})
export class ProfileAdministrationComponent implements OnInit, OnDestroy {
  public profiles: any[]; // for receiving django objects
  profileModel: Profile; // for adding another object
  profileModels: Profile[]; // for storing data objects for edit forms
  editProfileForm: FormGroup | null = null;
  deleteSignal: boolean = false;
  deleteStarted: boolean = false;

  registration_form: any;
  register_fail: boolean = false;
  register_success: boolean = false;
  registering: boolean = false;

  testEmailForm: FormGroup | null = null;
  messageForm: FormGroup | null = null;

  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  send_success: boolean = false;
  send_fail: boolean = false;
  sending: boolean = false;
  dorefresh: boolean = false;
  enable_refresh: boolean = false;
  error: string = '';

  api_response: boolean = false;

  OnInitSubscription: Subscription;

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  disabled: boolean = false;

  view_mode: number = 0;

  edit_mode: boolean = false;
  profile_index: number = -1;

  prefixIndexSelection: boolean[] = []; // select which runsheet prefixes may be accessed
  prefixes: string[] = [];

  hide_inactive: boolean = false;

  tooltips = tooltips;
  navfields = navfields;
  privileges = privileges;
  extrafields = extrafields;
  apiresponses = apiresponses;
  buttonfields = buttonfields;
  placeholders = placeholders;

  page_section: string = 'profiles';
  page_component: string = 'administration';    
  page_privileges: number = 2;

  constructor(
    private formBuilder: FormBuilder,
    private sharedService: SharedService,
    private router: Router,
    @Inject(LOCALE_ID) private i18n_locale: string,
  ) {
    this.profiles = [];
    this.profileModel = new Profile();
    this.profileModels = new Array<Profile>();
    for (let i = 0; i < 1024; i++) this.profileModels.push(new Profile());
    this.OnInitSubscription = new Subscription();
  }

  ngOnInit(): void {
    this.prefixes = Array.from({ length: 26 }, (_, i) => String.fromCharCode(i + 65));
    
    this.prefixIndexSelection = new Array(this.prefixes.length).fill(false)

    this.profiles = [] as any[]; // empty array in case django gives no response

    this.testEmailForm = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
    }, { updateOn: 'blur' });

    this.messageForm = this.formBuilder.group({
      to_user: null,
      message: [null, [Validators.required]],
    }, { updateOn: 'blur' });

    this.registration_form = this.formBuilder.group({
      email: [null, [Validators.email, Validators.required]],
      name: [null, [Validators.required]],
    }, { updateOn: 'blur' });

    this.getAllProfiles();

    // disable clicking refresh right away
    setTimeout(() => { this.enable_refresh = true; }, 5000);
  }

  ngOnDestroy(): void {
    if (this.OnInitSubscription) {
      this.OnInitSubscription.unsubscribe();
    }
  }

  getAllProfiles() {

    this.session.refresh();

    if (!this.session.isAdmin()) {
      this.disabled = true;
    }

    if (this.disabled) {
      this.error = privileges.admin;
      this.read_success = false;
      this.api_response = true;
      setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
      return
    }

    this.OnInitSubscription = this.sharedService.getAllProfiles().subscribe(

      {
        next: (res: any) => {
          this.profiles = res

          this.api_response = true;
          // have to build forms by calling function because of subscribe delay
          this.buildForms()
        },
        error: (err) => {
          this.error = `${err.status} ${err.detail}`;
          this.read_success = false;
          this.api_response = true;
          setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
        },
      }

    );
  }

  buildForms() {

    // build form for editing profile
    this.editProfileForm = this.formBuilder.group({
      id: [this.profileModel.id, Validators.required],
      name: [this.profileModel.name, Validators.required],
      email: [this.profileModel.email, [Validators.required, Validators.email]],
      is_active: [this.profileModel.is_active, Validators.required],
      is_staff: [this.profileModel.is_staff, Validators.required],
      is_superuser: [this.profileModel.is_superuser, Validators.required],
      email_verified: [this.profileModel.email_verified, Validators.required],
      restrict_access: [this.profileModel.restrict_access, Validators.required],
      runsheet_access: [this.profileModel.runsheet_access, Validators.required],
    });

  }

  editProfileFormSubmit() {
    this.saving = true;

    let checkboxes = Object.assign([], this.prefixIndexSelection); // create clone
    let selection = boolArrayToInt(checkboxes.reverse());
    this.editProfileForm?.controls['runsheet_access'].setValue(selection);

    // get data from form
    let formData = this.editProfileForm?.getRawValue();

    this.sharedService.editProfile(formData).subscribe(

      {
        next: (res: any) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);

          this.profiles[this.profile_index] = res;
          this.profile_index = -1;
          this.edit_mode = false;
        },
        error: (err) => {
          this.error = `${err.status} ${err.detail}`;
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );

  }

  switchSignal() {
    this.deleteStarted = true;
    setTimeout(() => { this.deleteSignal = true; this.deleteStarted = false; }, 3000);
    setTimeout(() => { this.deleteSignal = false; this.deleteStarted = false; }, 8000);
  }

  deleteProfileFormSubmit() {

    if (!this.deleteSignal) { return }

    this.deleteSignal = false; // turn off deletion ability immediately

    this.sharedService.deleteProfile(this.profiles[this.profile_index]).subscribe(

      {
        complete: () => {
          this.deleteSignal = false;
          this.save_success = true;
          this.profile_index = -1;
          setTimeout(() => { this.save_success = false; }, 5000);
          this.router.navigateByUrl('/', { skipLocationChange: true }).then(() => {
            this.router.navigate(['profile-administration/.']);
          });
        },
        error: (err) => {
          this.deleteSignal = false;
          this.profile_index = -1;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );

  }

  passwordResetRequestFormSubmit() {
    this.sending = true;

    let formData = this.editProfileForm?.getRawValue();
    formData['locale'] = this.i18n_locale;

    this.sharedService.adminPasswordResetRequest(formData).subscribe(

      {
        complete: () => {
          this.sending = false;
          this.send_success = true;
          setTimeout(() => { this.sending = false; }, 3000);
          setTimeout(() => { this.send_success = false; }, 5000);
        },
        error: (err) => {
          this.sending = false;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.send_fail = true;
          setTimeout(() => { this.sending = false; }, 3000);
          setTimeout(() => { this.send_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  refresh() {
    if (this.dorefresh) { return }
    this.dorefresh = true;
    setTimeout(() => { this.dorefresh = false; }, 5000);
    this.router.navigateByUrl('/', { skipLocationChange: true }).then(() => {
      this.router.navigate(['profile-administration/.']);
    });
  }

  get test_email() { return this.testEmailForm?.get('email'); }

  testEmailFormSubmit() {    

    this.testEmailForm?.markAllAsTouched();

    if (!this.testEmailForm?.valid) { return }

    this.sending = true;

    const formData = this.testEmailForm?.getRawValue();

    this.sharedService.testEmail(formData).subscribe(

      {
        complete: () => {
          this.testEmailForm?.reset();
          this.sending = false;
          this.send_success = true;
          setTimeout(() => { this.sending = false; }, 3000);
          setTimeout(() => { this.send_success = false; }, 5000);
        },
        error: (err) => {
          this.sending = false;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.send_fail = true;
          setTimeout(() => { this.send_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  get message() { return this.messageForm?.get('message'); }
  get to_user() { return this.messageForm?.get('to_user'); }

  messageFormSubmit() {

    this.messageForm?.markAllAsTouched();

    if (!this.messageForm?.valid) { return }

    this.sending = true;

    this.sharedService.sendMessage(this.messageForm?.getRawValue()).subscribe(

      {
        complete: () => {
          this.send_success = true;
          setTimeout(() => { this.sending = false; this.messageForm?.reset(); }, 3000);
          setTimeout(() => { this.send_success = false; }, 5000);
        },
        error: (err) => {
          this.sending = false;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.send_fail = true;
          setTimeout(() => { this.send_fail = false; this.error = ''; }, 5000);
        },
      }

    );

  }
  
  convertDateOnly(date: string) {
    return convertAndFormatFromUTCDateOnly(date, this.locale, this.timezone)
  }
  
  get profile_name() { return this.editProfileForm?.get('name'); }
  get profile_is_active() { return this.editProfileForm?.get('is_active'); }
  get profile_is_staff() { return this.editProfileForm?.get('is_staff'); }
  get profile_is_superuser() { return this.editProfileForm?.get('is_superuser'); }
  get profile_email_verified() { return this.editProfileForm?.get('email_verified'); }
  get profile_restrict_access() { return this.editProfileForm?.get('restrict_access'); }

  toggleProperty(formControlName: string) {
    const control = this.editProfileForm?.get(formControlName);
    if (control) {
      control.setValue(!control.value);
      control.markAsTouched();
    }
  }

  toggle_profile_is_active() { this.toggleProperty('is_active'); }
  toggle_profile_is_staff() { this.toggleProperty('is_staff'); }
  toggle_profile_is_superuser() { this.toggleProperty('is_superuser'); }
  toggle_profile_email_verified() { this.toggleProperty('email_verified'); }
  toggle_profile_restrict_access() { this.toggleProperty('restrict_access'); }

  editProfile(index: number) {

    this.profile_index = index;

    // enter django stored values into forms
    this.editProfileForm?.patchValue({
      id: this.profiles[index].id,
      name: this.profiles[index].name,
      email: this.profiles[index].email,
      is_active: this.profiles[index].is_active,
      is_staff: this.profiles[index].is_staff,
      is_superuser: this.profiles[index].is_superuser,
      email_verified: this.profiles[index].email_verified,
      restrict_access: this.profiles[index].restrict_access,
      runsheet_access: this.profiles[index].runsheet_access,
    })

    let boolArray = intToBoolArray(this.profiles[index].runsheet_access).reverse();

    this.prefixIndexSelection = new Array(this.prefixes.length).fill(false)

    this.prefixIndexSelection.forEach((element: any, j: number) => {

      if (j < boolArray.length) { this.prefixIndexSelection[j] = boolArray[j] }

    });

    this.edit_mode = true;
    
  }

  setAllCheckboxes(state: boolean) {
    this.prefixIndexSelection.fill(state);
  }

  toggleHideInactive() { this.hide_inactive = !this.hide_inactive }

  get register_email() { return this.registration_form.get('email'); }
  get register_name() { return this.registration_form.get('name'); }

  adminRegister(): void {

    this.registration_form.markAllAsTouched();

    if (!this.registration_form.valid) {
      this.error = extrafields.invalid;
      this.register_fail = true;
      setTimeout(() => { this.register_fail = false; this.error = ''; }, 5000);
      return
    }

    this.registering = true;

    this.sharedService.adminRegister(this.registration_form.getRawValue()).subscribe(
      {
        complete: () => {
          this.register_success = true;
          setTimeout(() => { this.register_success = false; this.refresh(); this.registering = false; }, 5000);
        },
        error: (err) => {
          this.registering = false;
          this.error = describeApiError(err, apiresponses.noresponse);
          this.register_fail = true;
          setTimeout(() => { this.register_fail = false; this.error = ''; }, 10000);
        },
      }
    );

  }
}