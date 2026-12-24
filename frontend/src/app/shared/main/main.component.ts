import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { navfields } from '../../app.enums';
import { extrafields, notifications } from './main.enums';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { schedule_shortcuts, runsheet_shortcuts, facilities_shortcuts, profiles_shortcuts, global_shortcuts, other_shortcuts } from '../../app.shortcuts';
import { sections } from '../../app.sections';
import { AppService } from '../../app.service';
import { PageHeaderComponent } from '../page-header/page-header.component';

@Component({
    selector: 'app-main',
    imports: [ReactiveFormsModule, RouterLink, FontAwesomeModule, PageHeaderComponent],
    templateUrl: './main.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './main.component.css'
})
export class MainComponent implements OnInit {

  // Form groups for search and goto functionality
  searchForm: FormGroup | null = null;
  gotoForm: FormGroup | null = null;

  // Enum and shortcut declarations
  navfields = navfields;
  extrafields = extrafields;
  notifications = notifications;

  schedule_shortcuts = Object.values(schedule_shortcuts);
  runsheet_shortcuts = Object.values(runsheet_shortcuts);
  facilities_shortcuts = Object.values(facilities_shortcuts);
  profiles_shortcuts = Object.values(profiles_shortcuts);
  global_shortcuts = Object.values(global_shortcuts);
  other_shortcuts = other_shortcuts;
  sections = sections;

  // Component state variables
  page_section: string = 'other';
  page_component: string = 'main';
  page_privileges: number = 0;

  constructor(
    private formBuilder: FormBuilder,
    private router: Router,
    public library: FaIconLibrary,
    private appService: AppService
  ) {
    this.library.addIconPacks(fas);
  }

  ngOnInit(): void {

    this.searchForm = this.formBuilder.group({
      search: ['', [Validators.required]],
    }, { updateOn: 'change' });

    this.gotoForm = this.formBuilder.group({
      code: ['', {
        validators: [Validators.required, Validators.pattern("^[0-9]*$")],
      }],
    }, { updateOn: 'change' });

   }

  // Getter methods for form controls
  get search() { return this.searchForm?.get('search'); }
  get code() { return this.gotoForm?.get('code'); }

  // Method to handle search form submission
  searchFormSubmit() {
    this.searchForm?.markAllAsTouched();
    
    if (!this.searchForm?.valid) { 
      return; 
    }

    this.router.navigate(['/experiments/sheets/' + this.search?.value + '/.']);
  }

  // Method to handle goto form submission
  gotoFormSubmit() {
    this.gotoForm?.markAllAsTouched();

    if (!this.gotoForm?.valid) { 
      return; 
    }

    this.router.navigate(['/experiments/sheet/' + this.code?.value + '/.']);
  }

  // Method to log out the user
  logout(): void {
    this.appService.logoutWrapper();
  }
}