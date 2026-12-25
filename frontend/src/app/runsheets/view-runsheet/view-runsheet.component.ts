import { inject, Component, OnInit, OnDestroy, Inject, DOCUMENT, ChangeDetectionStrategy } from '@angular/core';
import { SessionService } from '../../core/session.service';
import { convertAndFormatFromUTCDateTime } from '../../core/date-utils';
import { ActivatedRoute, Router } from '@angular/router';
import { RunsheetsService } from '../runsheets.service';
import { Subscription } from 'rxjs';
import { Header } from '../models/header.model'
import { FormBuilder, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { Title } from '@angular/platform-browser';

import { states, priorities, apiresponses, buttonfields } from '../runsheets.enums'
import { placeholders, tooltips, extrafields } from './view-runsheet.enums'
import { headerfields } from '../runsheets.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { AutofocusDirective } from '../../ui/autofocus.directive';
import { HeaderComponent } from './header/header.component';
import { GroupsComponent } from './groups/groups.component';
import { StepsComponent } from './steps/steps.component';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { NotificationService } from '../../core/notification.service';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { describeApiError } from '../../shared/api-error';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';

@Component({
    selector: 'app-view-runsheet',
    imports: [TooltipDirective, AutofocusDirective, HeaderComponent, GroupsComponent, StepsComponent, ReactiveFormsModule, FontAwesomeModule, RouterLink, PageShellComponent, SkeletonTableComponent],
    providers: [RefreshGuardService],
    templateUrl: './view-runsheet.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './view-runsheet.component.css'
})
export class ViewRunsheetComponent implements OnInit, OnDestroy {

  // CRUD feedback + refresh cooldown come from the cluster C spine (prompt 04).
  protected readonly notify = inject(NotificationService);
  public readonly refreshGuard = inject(RefreshGuardService);

  enable_delete: boolean = true;
  askDelete: boolean = false;
  askReassign: boolean = false;
  state: number = 0;

  // Session-derived display values come from SessionService (prompt 04, cluster B).
  private readonly session = inject(SessionService);

  get locale(): string { return this.session.locale(); }
  get timezone(): string { return this.session.timezone(); }
  get fileserverPath(): string { return this.session.fileserverPath(); }

  subscription: Subscription;

  // `api_response` gates the table/form render only; the CRUD feedback flags
  // and error strings moved to NotificationService (prompt 04, cluster C).
  api_response: boolean = false;

  actionsDropdown: boolean = false;

  generateStepsCSV: boolean = false;
  stepsCSV: string = '';

  headerId: number = 0;
  headerCode: number = 0;
  headerView: Header = new Header();
  groupsView: any = [];
  sampletypesView: any = [];
  stepsView: any = [];
  categoriesView: any = [];
  recipesView: any = [];

  reassignForm: FormGroup | null = null;

  apiresponses = apiresponses;
  extrafields = extrafields;
  placeholders = placeholders;
  buttonfields = buttonfields;
  tooltips = tooltips;
  headerfields = headerfields;

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private runsheetsService: RunsheetsService,
    private formBuilder: FormBuilder,
    private titleService: Title,
    @Inject(DOCUMENT) private _doc: Document,
  ) {
    this.subscription = new Subscription();
    this.headerCode = +this.route.snapshot.paramMap.get('id')!;
  }

  ngOnInit(): void {

    this.session.refresh();
    this.getRunsheetData();

    this.reassignForm = this.formBuilder.group({
      header_id: '',
      to_user: '',
    });

    // disable clicking refresh right away
    this.refreshGuard.lock();
  }

  ngOnDestroy(): void {    
    this.subscription?.unsubscribe();    
  }

  reassign() {

    if (!this.askReassign) { return }

    let formData = this.reassignForm?.getRawValue();
    formData['header_id'] = this.headerId;

    this.runsheetsService.reassignHeader(formData).subscribe(
      {
        complete: () => {      
          this.askReassign = false;  
          setTimeout(() => { this.refresh(); }, 1000);          
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );
  }

  delete() {

    if (!this.askDelete) { return }

    this.runsheetsService.deleteHeader({'header_id': this.headerId}).subscribe(
      {
        complete: () => {
          this.enable_delete = false;
          setTimeout(() => { this.enable_delete = true; }, 5000);
          this.router.navigate(['experiments/sheets/.']);
          this.askDelete = false;
        },
        error: (err) => {
          this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
          this.enable_delete = false;
          setTimeout(() => { this.enable_delete = true; this.askDelete = false; }, 5000);
        },
      }
    );
  }

  onNewState(event: number) {
    this.state = event;
  }

  getRunsheetData() {

    this.subscription = this.runsheetsService.getRunsheetData(this.headerCode).subscribe(
      {
        next: (res: any) => {

          if (!res) { this.api_response = true; return }

          const { header,groups,sampletypes,steps,categories,recipes } = res;

          this.headerId = header.id;
          this.headerView = header;
          this.groupsView = groups;
          this.sampletypesView = sampletypes;
          this.stepsView = steps;
          this.categoriesView = categories;
          this.recipesView = recipes;

          let title: string = `${this.titleService.getTitle()} ${header.prefix}${header.code}`;
          this.titleService.setTitle(title);

          this.api_response = true;
        },
        error: (err) => {
          this.api_response = true;
          this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        },
      }
    );

  }

  refresh() {
    if (!this.refreshGuard.cooledDown()) { return; }
    this.refreshGuard.lock();

    this.router.navigateByUrl('/', { skipLocationChange: true }).then(() => {
      this.router.navigate(['experiments/sheet/' + this.headerCode + '/.']);
    });
  }

  setStepsCSV(event: any) { this.stepsCSV = event; }

  generateCSV() {    
    this.actionsDropdown = false;
    this.runsheetsService.csvExport(); // tell steps component to generate csv string
    setTimeout(() => { this.generateCSV2(); }, 1000);
  }

  generateCSV2() {

    const separator: string = "\t";

    const del_list = ['prefix', 'id', 'header_id', 'previous_id']

    // create headers and delete unnecessary headers
    let groupHeaders: string[] = [];
    if (this.groupsView.length) {
      groupHeaders = Object.keys(this.groupsView[0]);
      groupHeaders = groupHeaders.filter(item => !del_list.includes(item));
    }

    // generate header and groups CSV content here
    let filenamesString: string = '';
    if(this.headerView.filenames.length) {
      filenamesString = JSON.parse(this.headerView.filenames).join('\n');
    }
    
    const fileServerPath = this.fileserverPath ? `${this.fileserverPath}${this.headerView.prefix}${this.headerView.id}` : '';

    const csvContent1 = [
      `${headerfields.code}\t${this.headerView.prefix}${this.headerView.code}`,
      `${headerfields.title}\t${this.headerView.title}`,
      `${headerfields.owner}\t${this.headerView.name}`,
      `${headerfields.state}\t${states[this.headerView.state]}`,
      `${headerfields.priority}\t${priorities[this.headerView.priority]}`,
      `${headerfields.budget}\t${this.headerView.budget_code}`,
      `${headerfields.others}\t${this.headerView.involved}`,
      `${headerfields.earliest}\t${this.convertDateTime(this.headerView.earliest_date)}`,
      `${headerfields.completion}\t${this.convertDateTime(this.headerView.completion_date)}`,
      `${headerfields.created}\t${this.convertDateTime(this.headerView.created)}`,
      `${headerfields.last}\t${this.convertDateTime(this.headerView.last_update)}`,
      `${headerfields.description}\t${this.headerView.description}`,
      `${headerfields.file_server}\t${fileServerPath}`,
      `${headerfields.files}`,
      filenamesString
    ].join('\n');

    const csvContent2 = groupHeaders.length ? [
      groupHeaders.join(separator),
      ...this.groupsView.map((group: { [x: string]: any; }) => groupHeaders.map(k => this.formatCell(group[k])).join(separator))
    ].join('\n') : ''

    // get steps CSV content from steps child component
    const csvContent3 = this.stepsCSV

    let csvContent = csvContent1;
    if (groupHeaders.length) { csvContent += `\n${csvContent2}`; }
    if (this.stepsView.length) { csvContent += `\n${csvContent3}`; }

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const link = this._doc.createElement('a');

    if (link.download !== undefined) { // Only for browsers that support HTML5 download
      const url = URL.createObjectURL(blob);
      link.setAttribute('href', url);
      link.setAttribute('download', `${this.headerView.prefix}${this.headerView.code}`);
      link.style.visibility = 'hidden';
      this._doc.body.appendChild(link);
      link.click();
      this._doc.body.removeChild(link);
    }

  }

  formatCell(cell: any): string {
    cell = cell instanceof Date ? cell.toLocaleString() : cell.toString().replace(/"/g, '""');
    return cell.search(/("|,|\n)/g) >= 0 ? `"${cell}"` : cell;
  }

  convertDateTime(date: string) {
    return convertAndFormatFromUTCDateTime(date, this.locale, this.timezone);
  }

  printSheet() {

    this.actionsDropdown = false;
    
    // allow some time for the mode to change
    setTimeout(() => { if (this._doc.defaultView) { this._doc.defaultView.print(); }  }, 1000);    
       
  }

}
