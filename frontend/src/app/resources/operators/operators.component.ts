import { Component, ChangeDetectionStrategy } from '@angular/core';
import { FormPayload } from '../../core/api-types';
import { ToolsComponent } from '../tools/tools.component'
import { tooltips, extrafields, placeholders } from './operators.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { ReactiveFormsModule} from '@angular/forms';
import { PageHeaderComponent } from '../../shared/page-header/page-header.component';
import { NotificationDirective } from '../../ui/notification.directive';
import { apiresponses } from '../../app.enums';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-operators',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule, PageHeaderComponent, NotificationDirective],
    templateUrl: '../tools/tools.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrl: '../tools/tools.component.css'
})
export class OperatorsComponent extends ToolsComponent {

  override page_component: string = 'operators';  

  override tooltips = tooltips;
  override extrafields = extrafields;
  override placeholders = placeholders;

  // Fetch operators data and build forms
  override getAllTools() {
    this.resourcesService.getOperators(false).subscribe(
      (res) => {
        this.tools = res || [];
        this.buildForms();
        this.limitTimeInput();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.read_success = false;
        setTimeout(() => { this.read_success = true; this.error = ''; }, 10000);
      }
    );
  }

  // Handle form submission for adding a new tool
  override addToolFormSubmitExec(formData: FormPayload) {
    this.resourcesService.createOperator(formData).subscribe(
      (res) => {
        this.save_success = true;
        setTimeout(() => { this.save_success = false; }, 5000);
        this.tools = res;
        this.buildForms();
        this.addToolForm?.reset();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.save_fail = false; this.error = ''; }, 5000);
      }
    );
  }

  // Handle form submission for editing a tool
  override editToolFormsSubmitExec(formData: FormPayload[]) {
    this.resourcesService.editOperators(formData).subscribe(
      (res) => {
        this.save_success = true;
        setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
      }
    );
  }

  // Handle form submission for deleting a tool
  override deleteToolFormSubmit(index: number) {
    this.confirm_delete.confirm = false;
    this.saving = true;

    const id = this.tool_id(index);
    const form = { 'operator_id': id };

    this.resourcesService.deleteOperator(form).subscribe(
      (res) => {
        this.save_success = true;
        setTimeout(() => { this.saving = false; this.save_success = false; }, 3000);
        this.customization = false;
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.error = describeApiError(err, apiresponses.noresponse);
        this.save_fail = true;
        setTimeout(() => { this.saving = false; this.save_fail = false; this.error = ''; }, 5000);
      }
    );
  }
  
}
