import { Component, ChangeDetectionStrategy } from '@angular/core';
import { EditScheduleComponent } from '../edit-schedule/edit-schedule.component'
import { Item, RowElement } from '../models/gantt-chart.model';
import { TooltipDirective } from '../../ui/tooltip.directive';
import { NgClass } from '@angular/common';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { DragDropModule } from '@angular/cdk/drag-drop';
import { ReactiveFormsModule,FormsModule } from '@angular/forms';
import { navfields } from '../scheduling.enums'
import { NotificationDirective } from '../../ui/notification.directive';

@Component({
    selector: 'app-edit-schedule-timeline',
    imports: [TooltipDirective, NgClass, DragDropModule, ReactiveFormsModule, FormsModule, FontAwesomeModule, NotificationDirective], // FormsModule needed for NgModel
    templateUrl: './edit-schedule-timeline.component.html',
    changeDetection: ChangeDetectionStrategy.Eager,
    styleUrls: ['../gantt-chart/gantt-chart.component.css', '../edit-schedule/edit-schedule.component.css']
})
export class EditScheduleTimelineComponent extends EditScheduleComponent {

  override findRow(item: Item): Item {
    item.resource_name = this.getResourceName(item);
    item.row_id = this.getRowId(item);
    return item;
  }

  private getResourceName(item: Item): string {
    switch (item.object_type) {
      case 0:
        return this.findResourceName(item, this.tools);
      case 1:
        return this.findResourceName(item, this.operators);
      case 2:
        return navfields.wait_s;
      default:
        return '';
    }
  }

  override getRowId(item: Item): number {
    return this.row_elements.findIndex((element) => element.code === item.code);
  } 

  private findResourceName(item: Item, resources: RowElement[]): string {
    const resource = resources.find((resource) => resource.object_id === item.object_id);
    return resource?.name || '';
  }  

}
