import { Component, OnInit, OnDestroy, ChangeDetectionStrategy, PLATFORM_ID, inject } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { FormBuilder, Validators, ReactiveFormsModule, FormControl, FormGroup } from '@angular/forms';
import { Router } from '@angular/router';
import { RunsheetsService } from '../runsheets.service';
import { Header, CreateHeader } from '../models/header.model'
import { Subscription } from 'rxjs';
import { headerfields, notifications, apiresponses } from '../runsheets.enums'
import { tooltips, placeholders, extrafields } from './new-runsheet.enums'
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-new-runsheet',
    imports: [ReactiveFormsModule, FontAwesomeModule, TooltipDirective, PageHeaderComponent, NotificationDirective],
    templateUrl: './new-runsheet.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './new-runsheet.component.css'
})
export class NewRunsheetComponent implements OnInit, OnDestroy {
  headerModel: Header = new Header();;
  createHeaderForm: FormGroup | null = null;
  createRandomHeadersForm: FormGroup | null = null;
  createHeaderModel: CreateHeader = new CreateHeader();
  title_warning: boolean = false;
  prefix_warning: boolean = false;
  save_fail: boolean = false;
  user_id: number = -1;
  name: string = '';
  prefixes: string[] = [];
  error: string = '';
  createSubscription: Subscription = new Subscription();
  userSubscription: Subscription = new Subscription();

  private readonly platformId: Object = inject(PLATFORM_ID);

  apiresponses = apiresponses;
  headerfields = headerfields;
  extrafields = extrafields;
  placeholders = placeholders;
  tooltips = tooltips;
  notifications = notifications;

  creating: boolean = false;
  submit_started: boolean = false;

  production: boolean = false;

  page_section: string = 'experiments';
  page_component: string = 'new';
  page_privileges: number = 0;

  constructor(
    private formBuilder: FormBuilder,
    private router: Router,
    private runsheetsService: RunsheetsService,
    public library: FaIconLibrary,
  ) {
    this.production = this.runsheetsService.getDevMode();
    library.addIconPacks(fas);  
  }

  ngOnInit(): void {    
    this.prefixes = Array.from({ length: 26 }, (_, i) => String.fromCharCode(i + 65));

    this.getAccessRestrictions();

    this.createHeaderForm = this.formBuilder.group({
      title: [this.createHeaderModel.title, [Validators.required]],
      prefix: [this.createHeaderModel.prefix, [Validators.required]],
      code_copy: [this.createHeaderModel.code_copy, {
        updateOn: 'blur',
        validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
      copy_notes: new FormControl({ value: this.createHeaderModel.copy_notes, disabled: true }),      
    }, { updateOn: 'blur' });
    
    this.createRandomHeadersForm = this.formBuilder.group({
      max_headers: [0, {validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
    }, { updateOn: 'blur' });

    this.code_copy?.valueChanges.subscribe(selectedValue => { this.checkCodeInput(selectedValue); })
  }

  ngOnDestroy(): void {
    this.createSubscription?.unsubscribe();
    this.userSubscription?.unsubscribe();    
  }

  get title() { return this.createHeaderForm?.get('title'); }
  get prefix() { return this.createHeaderForm?.get('prefix'); }
  get code_copy() { return this.createHeaderForm?.get('code_copy'); }
  get copy_notes() { return this.createHeaderForm?.get('copy_notes'); }
  get max_headers() { return this.createRandomHeadersForm?.get('max_headers'); }

  submit(): void {

    this.createHeaderForm?.markAllAsTouched();

    if (!this.createHeaderForm?.valid) { return; }

    this.submit_started = true;

    this.createSubscription = this.runsheetsService.createHeader(this.createHeaderForm?.getRawValue()).subscribe(
      {
        next: (res) => {
          this.router.navigate([`/experiments/sheet/${res}/.`]);
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.submit_started = false; this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  submitRandomHeaders(): void {

    this.createRandomHeadersForm?.markAllAsTouched();

    if (!this.createRandomHeadersForm?.valid) { return; }

    this.creating = true;

    this.createSubscription?.add(
      this.runsheetsService.createRandomHeaders(this.max_headers?.value).subscribe(
        {
          next: (res) => {
            this.router.navigate(['/experiments/sheets/.']);
          },
          error: (err) => {
            this.error = describeApiError(err, apiresponses.noresponse);
            this.save_fail = true;
            setTimeout(() => { this.save_fail = false; this.error = ''; this.creating = false; }, 5000);
          },
        }
      )
    );

  }

  getAccessRestrictions() {
    // B1: skip the backend fetch during prerender/SSR — it can never succeed
    // there and its failure spam polluted the build log. Prefixes keep their
    // full default set in the prerendered markup, exactly as before.
    if (!isPlatformBrowser(this.platformId)) { return; }

    this.userSubscription = this.runsheetsService.getUserProfile().subscribe(
      (res: any) => {

        if (res.restrict_access) {
          let boolArray = this.intToBoolArray(res.runsheet_access).reverse();
          this.prefixes = this.prefixes.filter((_, index) => boolArray[index]);
        }
      },
    );
  }

  intToBoolArray(int: number): boolean[] { return int.toString(2).split('').map(x => x === '1'); }

  toggleNotes() {
    const copy_notes = this.copy_notes;
    if (copy_notes) {
      copy_notes.setValue(!copy_notes.value);
      copy_notes.markAsTouched();
    }
  }

  checkCodeInput(input: number) {
    const copy_notes = this.copy_notes;
    if (input > 0) { copy_notes?.enable(); }
    else { copy_notes?.disable(); }
  }

}

