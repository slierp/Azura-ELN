import { inject, Component, OnInit, ChangeDetectionStrategy, Inject, DOCUMENT } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { FormBuilder, FormGroup, FormControl, ReactiveFormsModule } from '@angular/forms';
import { environment } from '../../app.environment';
import { timezones } from '../../app.timezones';
import { SharedService } from '../shared.service';
import { Utilization } from '../models/utilization.model';
import { navfields, apiresponses, buttonfields, privileges, months } from '../../app.enums';
import { tooltips, extrafields } from './data-reporting.enums';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { PageHeaderComponent } from '../page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { describeApiError } from '../api-error';

@Component({
    selector: 'app-data-reporting',
    imports: [FontAwesomeModule, RouterLink, TooltipDirective, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: './data-reporting.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['./data-reporting.component.css']
})
export class DataReportingComponent implements OnInit {

  form: FormGroup | null = null;
  public profiles: any; // for receiving django objects

  locales = environment.locales;
  globe_areas = environment.globe_areas;
  timezones = timezones.sort();
  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }

  utilModel: Utilization;

  save_success = false;
  save_fail = false;
  saving = false;
  error = '';

  disabled: boolean = false;

  current_year: number = new Date().getUTCFullYear();
  year_select: number[] = Array.from({ length: 5 }, (_, i) => this.current_year - i);

  month_select: string[] = Object.values(months);

  disable_items: boolean = true;

  apiresponses = apiresponses;
  buttonfields = buttonfields;
  extrafields = extrafields;
  privileges = privileges;
  tooltips = tooltips;
  navfields = navfields;

  page_section: string = 'global';
  page_component: string = 'reporting';
  page_privileges: number = 1;

  constructor(private formBuilder: FormBuilder,
    private sharedService: SharedService,
    @Inject(DOCUMENT) private _doc: Document,
  ) {
    this.utilModel = new Utilization();
  }

  ngOnInit(): void {
    this.session.refresh();

    if (!this.session.isAdmin()) {
      this.disabled = true;
    }

    this.form = this.formBuilder.group({
      month: new FormControl(this.utilModel.month),
      year: new FormControl(this.utilModel.year),
      include_all: new FormControl(this.utilModel.include_all),
      category: new FormControl({ value: this.utilModel.category, disabled: true }),
      recipe: new FormControl({ value: this.utilModel.recipe, disabled: true }),
      code: new FormControl({ value: this.utilModel.code, disabled: true }),
      author: new FormControl({ value: this.utilModel.author, disabled: true }),
      title: new FormControl({ value: this.utilModel.title, disabled: true }),
      amount: new FormControl({ value: this.utilModel.amount, disabled: true }),
      duration: new FormControl({ value: this.utilModel.duration, disabled: true }),
      tool: new FormControl({ value: this.utilModel.tool, disabled: true }),
      operator: new FormControl({ value: this.utilModel.operator, disabled: true })
    });
  }

  get include_all() { return this.form?.get('include_all'); }

  toggle_items() {
    const controls = [
      'category',
      'recipe',
      'code',
      'author',
      'title',
      'amount',
      'duration',
      'tool',
      'operator'
    ];
  
    const includeAll = this.include_all?.value;
  
    controls.forEach(controlName => {
      const control = this.form?.get(controlName);
      if (control) {
        includeAll ? control.disable() : control.enable();
      }
    });
  }
  

  submit() {
    this.saving = true;

    const formValues = { ...this.form?.getRawValue(), month: this.form?.getRawValue().month + 1, year: this.year_select[this.form?.getRawValue().year] };

    this.sharedService.getUtilizationReport(formValues).subscribe({
      next: (res: any) => {
        if (!res) {
          this.error = extrafields.noresults;
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
          return;
        }

        this.save_success = true;
        setTimeout(() => { this.saving = false; }, 3000);
        setTimeout(() => { this.save_success = false; }, 5000);

        const blob = new Blob([res], { type: 'text/csv;charset=utf-8;' });
        const link = this._doc.createElement('a');

        if (link.download !== undefined) {
          const url = URL.createObjectURL(blob);
          link.setAttribute('href', url);
          link.setAttribute('download', `${formValues.month}-${formValues.year}`);
          link.style.visibility = 'hidden';
          this._doc.body.appendChild(link);
          link.click();
          this._doc.body.removeChild(link);
        }
      },
      error: (err) => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.saving = false; }, 3000);
        setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      }
    });
  }
}