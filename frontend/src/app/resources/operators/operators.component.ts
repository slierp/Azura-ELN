import { Component, ChangeDetectionStrategy } from '@angular/core';
import { FormPayload } from '../../core/api-types';
import { ToolsComponent } from '../tools/tools.component'
import { tooltips, extrafields, placeholders } from './operators.enums'
import { TooltipDirective } from '../../ui/tooltip.directive';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { RouterLink } from '@angular/router';
import { NgClass } from '@angular/common';
import { ReactiveFormsModule} from '@angular/forms';
import { PageShellComponent } from '../../layout/page-shell/page-shell.component';
import { EmptyStateComponent } from '../../layout/empty-state/empty-state.component';
import { SkeletonTableComponent } from '../../layout/skeleton-table/skeleton-table.component';
import { TimeFieldComponent } from '../../ui/time-field/time-field.component';
import { RefreshGuardService } from '../../core/refresh-guard.service';
import { apiresponses } from '../../app.enums';
import { describeApiError } from '../../shared/api-error';

@Component({
    selector: 'app-operators',
    imports: [TooltipDirective, FontAwesomeModule, RouterLink, NgClass, ReactiveFormsModule, PageShellComponent, EmptyStateComponent, SkeletonTableComponent, TimeFieldComponent],
    providers: [RefreshGuardService],
    // The template is shared with ToolsComponent, and a standalone component
    // resolves a template's tags against its OWN imports - so everything the
    // tools sheet uses must be listed here as well (NG01203 otherwise).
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
        this.api_response = true;
        this.tools = res || [];
        this.buildForms();
        this.limitTimeInput();
      },
      err => {
        this.api_response = true;
        this.notify.fail(`${apiresponses.read_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      }
    );
  }

  // Handle form submission for adding a new tool
  override addToolFormSubmitExec(formData: FormPayload) {
    this.resourcesService.createOperator(formData).subscribe(
      (res) => {
        this.notify.success(apiresponses.save_success);
        this.tools = res;
        this.buildForms();
        this.addToolForm?.reset();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
      }
    );
  }

  // Handle form submission for editing a tool
  override editToolFormsSubmitExec(formData: FormPayload[]) {
    this.resourcesService.editOperators(formData).subscribe(
      (res) => {
        this.notify.success(apiresponses.save_success);
        setTimeout(() => { this.saving = false; }, 3000);
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        setTimeout(() => { this.saving = false; }, 5000);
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
        this.notify.success(apiresponses.save_success);
        setTimeout(() => { this.saving = false; }, 3000);
        this.customization = false;
        this.tools = res;
        this.buildForms();
      },
      err => {
        this.notify.fail(`${apiresponses.save_fail}: ${describeApiError(err, apiresponses.noresponse)}`);
        setTimeout(() => { this.saving = false; }, 5000);
      }
    );
  }
  
}
