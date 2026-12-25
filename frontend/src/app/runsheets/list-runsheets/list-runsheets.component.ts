import { inject, Component, OnInit, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { convertAndFormatFromUTCDateTime } from '../../core/date-utils';

import { RunsheetsService } from '../runsheets.service';
import { ActivatedRoute, Router } from '@angular/router';
import { RunsheetSearch } from '../models/runsheet_search.model'
import { FormBuilder, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Subscription } from 'rxjs';
import { states, headerfields, apiresponses } from '../runsheets.enums'
import { placeholders, extrafields } from './list-runsheets.enums'
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AutofocusDirective } from '../../ui/autofocus.directive';
import { NgClass } from '@angular/common';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { NotificationService } from '../../core/notification.service';
import { Header } from '../models/header.model';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-list-runsheets',
    imports: [FontAwesomeModule, TooltipDirective, AutofocusDirective, ReactiveFormsModule, NgClass, PageShellComponent, SkeletonTableComponent],
    templateUrl: './list-runsheets.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './list-runsheets.component.css'
})
export class ListRunsheetsComponent implements OnInit, OnDestroy {
  // CRUD feedback comes from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);

  headers: Header[] = [];
  searchModel: RunsheetSearch;
  searchForm: FormGroup | null = null;

  page_sizes: number[] = [10, 25, 50]
  dropdown_show: boolean = false;
  dropdown_filter: boolean = false;

  num_pages: number = 1;
  page_delay: boolean = false;
  search_delay: boolean = false;

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  api_response: boolean = false;
  apiresponses = apiresponses;
  headerfields = headerfields;
  extrafields = extrafields;
  placeholders = placeholders;

  OnInitSubscription: Subscription;

  request_page_number: number = 1;
  current_page_number: number = 1;
  page_nav_break: number = 5;
  page_nav_numbers: number[] = [];

  search_through_router: string = '';

  page_section: string = 'experiments';
  page_component: string = 'sheets';  
  page_privileges: number = 0;

  constructor(
    private runsheetsService: RunsheetsService,
    private router: Router,
    private route: ActivatedRoute,
    private formBuilder: FormBuilder,
    @Inject(DOCUMENT) private _doc: Document,
  ) {
    this.searchModel = new RunsheetSearch();
    this.OnInitSubscription = new Subscription();
    this.search_through_router = this.route.snapshot.paramMap.get('id')!;
  }

  ngOnInit(): void {
    this.session.refresh();

    this.buildForm();

    if (this.search_through_router && this.search_through_router.length) {
      this.searchForm?.controls['search'].setValue(this.search_through_router);
    }

    this.getHeaders();
  }

  ngOnDestroy(): void {    
    this.OnInitSubscription?.unsubscribe();    
  }

  buildForm() {
    // create search form
    this.searchForm = this.formBuilder.group({
      page_number: this.searchModel.page_number,
      page_size: this.searchModel.page_size,
      filter_state: this.searchModel.filter_state,
      filter_age: this.searchModel.filter_age,
      filter_user: this.searchModel.filter_user,
      search: this.searchModel.search,
    })

    if (this._doc.defaultView) { // retrieve filter settings set by user
      try {
        const pageSize = this._doc.defaultView.localStorage.getItem('page_size');        
        const filterState = this._doc.defaultView.localStorage.getItem('filter_state');
        const filterAge = this._doc.defaultView.localStorage.getItem('filter_age'); 
        const filterUser = this._doc.defaultView.localStorage.getItem('filter_user'); 

        if (typeof pageSize === 'string') {
          this.searchForm.controls['page_size'].setValue(+pageSize);
        }        

        if (typeof filterState === 'string') {
          this.searchForm.controls['filter_state'].setValue((/true/i).test(filterState));
        }

        if (typeof filterAge === 'string') {
          this.searchForm.controls['filter_age'].setValue((/true/i).test(filterAge));
        }

        if (typeof filterUser === 'string') {
          this.searchForm.controls['filter_user'].setValue((/true/i).test(filterUser));          
        }        
        
      }
      catch (error) { }
    }
  }

  getProperty(formControlName: string) {
    const control = this.searchForm?.get(formControlName);
    if (control) {
      return control.value;    
    }
  }

  get page_size() { return this.getProperty('page_size'); }
  get search() { return this.getProperty('search'); }  
  get filter_state() { return this.getProperty('filter_state'); } 
  get filter_age() { return this.getProperty('filter_age'); } 
  get filter_user() { return this.getProperty('filter_user'); }       

  getHeaders() {
    if (!this.searchForm?.valid || this.search_delay) { return }

    this.search_delay = true;
    setTimeout(() => { this.search_delay = false; }, 1000);

    this.dropdown_show = false;
    this.dropdown_filter = false;

    const formData = this.searchForm?.getRawValue();    

    this.OnInitSubscription?.unsubscribe();
    this.OnInitSubscription = this.runsheetsService.getHeaders(formData).subscribe(
      {
        next: (res) => {
          this.api_response = true;
          [this.headers, this.num_pages] = Object.values(res); // cannot refer to properties by name for some reason
          if(this.request_page_number > this.num_pages) this.request_page_number = 1;
          this.current_page_number = this.request_page_number;

          if (this.current_page_number <= this.page_nav_break) {            
            const limit = Math.min(...[this.num_pages, this.page_nav_break]);
            this.page_nav_numbers = Array.from({ length: limit }, (_, i) => i);
          }
          else {
            let limit = 1;

            if (this.current_page_number + limit >= this.num_pages) {
              limit = this.num_pages - this.current_page_number - 1;
            }

            this.page_nav_numbers = Array.from({ length: limit }, (_, i) => this.current_page_number + i - 2);            
          }
    
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  convertAndFormatFromUTCDateTime(date: string) {
    return convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }

  gotoHeader(index: number) {
    this.router.navigate(['/experiments/sheet/' + index + '/.']);
  }

  printState(state: number) {
    return states[state] || states[0];
  }

  prev_page() {
    if (this.page_delay || this.current_page_number <= 1) return;
    this.changePage(this.current_page_number - 1);
  }

  next_page() {
    if (this.page_delay || this.current_page_number >= this.num_pages) return;
    this.changePage(this.current_page_number + 1);
  }

  go_to_page(index: number) {
    if (this.page_delay || index === this.current_page_number || index < 1 || index > this.num_pages) return;
    this.changePage(index);
  }

  private changePage(pageNumber: number) {
    this.page_delay = true;

    setTimeout(() => {
      this.page_delay = false;
      this.searchForm?.controls['page_number'].setValue(pageNumber);
      this.request_page_number = pageNumber;
      this.getHeaders();
    }, 1000);
  }

  // function for pagination links
  counter(index: number) {
    return new Array(index);
  }

  save_filter_settings() {

    if (this._doc.defaultView) { // save filter settings set by user
      try {
        this._doc.defaultView.localStorage.setItem('page_size', this.page_size)        
        this._doc.defaultView.localStorage.setItem('filter_state', this.filter_state)
        this._doc.defaultView.localStorage.setItem('filter_age', this.filter_age)
        this._doc.defaultView.localStorage.setItem('filter_user', this.filter_user)
      }
      catch (error) {
        console.error('Error writing to localStorage:', error);
      }
    }

    this.getHeaders();
  }

}

