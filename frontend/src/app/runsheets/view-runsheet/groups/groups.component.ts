import { Component, OnInit, Input, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, Validators, ReactiveFormsModule, FormGroup } from '@angular/forms';
import { RunsheetsService } from '../../runsheets.service';
import { Group, ConfirmDelete } from '../../models/group.model'
import { apiresponses, buttonfields, notifications } from '../../runsheets.enums'
import { tooltips, extrafields } from './groups.enums'
import { TooltipDirective } from '../../../ui/tooltip.directive';
import { FontAwesomeModule, FaIconLibrary } from '@fortawesome/angular-fontawesome';
import { fas } from '@fortawesome/free-solid-svg-icons';
import { NotificationDirective } from '../../../ui/notification.directive';
import { describeApiError } from '../../../shared/api-error';

@Component({
    selector: 'app-groups',
    imports: [TooltipDirective, ReactiveFormsModule, FontAwesomeModule, NotificationDirective],
    templateUrl: './groups.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: './groups.component.css'
})
export class GroupsComponent implements OnInit {
  @Input() headerId: number = 0;
  @Input() groupsView: Group[] = [];  
  @Input() sampletypesView: any[] = [];
  @Input() api_response: boolean = false;
  @Input() state: number = 0; // draft, active etc.  

  edit_mode: boolean = false;
  groups: Group[] = []; // empty groups array in case django gives no response
  sampletypes: any = [] as any[];

  addGroupForm: FormGroup | null = null; // for adding another group
  editGroupForms: FormGroup[] = []; // for editing all groups

  labels: string[] = [];
  read_success: boolean = true;
  save_success: boolean = false;
  save_fail: boolean = false;
  saving: boolean = false;
  error: string = '';
  confirm_delete: ConfirmDelete = new ConfirmDelete();
  confirm_cancelled: boolean = false;

  apiresponses = apiresponses;
  buttonfields = buttonfields;
  tooltips = tooltips;
  extrafields = extrafields;
  notifications = notifications;

  constructor(
    private formBuilder: FormBuilder,
    private runsheetsService: RunsheetsService,
    public library: FaIconLibrary,        
  ) {
    library.addIconPacks(fas);
  }

  ngOnInit(): void {
    this.generateLabels();
    this.copyGroupsData()
  }

  generateLabels(): void {
    // generate 78 group labels (max is 53 due to binary int representation)
    const alphabet = Array.from({ length: 26 }, (_, i) => String.fromCharCode(i + 65));
    this.labels = [...alphabet, ...alphabet.map((x) => 'A' + x), ...alphabet.map((x) => 'B' + x)]
  }

  copyGroupsData(): void {

    if (!this.api_response) {
      setTimeout(() => { this.copyGroupsData(); }, 100);
      return;
    }

    this.groups = this.groupsView;
    this.sampletypes = this.sampletypesView;

    // update groups for steps component
    this.runsheetsService.groupsChange(this.groups);

    this.buildForms();
  }

  buildForms(): void {
    // build forms for editing all groups
    this.editGroupForms = this.groups.map((group: Group) =>
      this.formBuilder.group({
        id: [group.id],
        label: [group.label],
        header_id: [group.header_id],
        description: [group.description],
        sample_type: [group.sample_type],
        size: [group.size, {
          updateOn: 'blur',
          validators: [Validators.required, Validators.pattern("^[0-9]*$")],
        }],        
      })
    );
  }

  addGroupFormSubmit(): void {

    // do not allow adding groups beyond 64 in total
    // cannot be done in ngOnInit since this.groups may not yet be available    
    if (this.groups.length >= 53) {
      this.error = 'Maximum number of groups reached!';
      this.save_fail = true;
      setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      return
    };
    
    this.runsheetsService.addGroup({'header_id':this.headerId,'label':this.labels[this.groups.length]}).subscribe(

      {
        next: (res) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);

          this.groups = Object.values(res);
          this.runsheetsService.groupsChange(this.groups);
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }
    );

  }

  printEmpty(input: string): string {
    return input || '-';
  }

  editGroupFormsSubmit(): void {
    if (!this.editGroupForms.every(form => form.valid)) return;

    this.saving = true;

    // get data from forms
    const formData = this.editGroupForms.map(form => form.getRawValue());

    this.runsheetsService.editGroups(formData).subscribe(
      {
        next: (res) => {
          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; this.edit_mode = false; }, 3000);
          this.groups = Object.values(res);
          this.runsheetsService.groupsChange(this.groups);
          this.buildForms();
        },
        error: (err) => {
          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );

  }

  deleteGroup(index: number): void {
    this.saving = true;

    this.runsheetsService.deleteGroup(this.groups[index].id).subscribe(
      {
        next: (res) => {
          this.confirm_delete.id = -1;
          this.confirm_delete.confirm = false;

          this.save_success = true;
          setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);

          // remove form object
          this.editGroupForms.splice(index, 1);          
          this.groups = Object.values(res);
          this.runsheetsService.groupsChange(this.groups);
        },
        error: (err) => {
          this.confirm_delete.id = -1;
          this.confirm_delete.confirm = false;

          this.error = describeApiError(err, apiresponses.noresponse);
          this.save_fail = true;
          setTimeout(() => { this.saving = false; }, 3000);
          setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
        },
      }

    );
  }

  askConfirmDelete(index: number): void {

    this.confirm_delete.id = index;
    this.confirm_delete.confirm = true;

    setTimeout(() => {
      if (!this.confirm_cancelled) { this.confirm_delete.id = -1; this.confirm_delete.confirm = false; }
      else { this.confirm_cancelled = false; }
    }, 20000);
  }

  cancelConfirmDelete(): void { this.confirm_delete.id = -1; this.confirm_delete.confirm = false; this.confirm_cancelled = true; }

  size(index: number) { return this.editGroupForms[index].get('size'); }
}
